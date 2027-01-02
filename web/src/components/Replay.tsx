import { useCallback, useEffect, useId, useRef, useState } from "react";
import { ColorType, CrosshairMode, createChart, type IChartApi, type IPriceLine, type ISeriesApi, type SeriesMarker, type Time, type UTCTimestamp } from "lightweight-charts";
import { apiGet, ApiError } from "../api";
import { price } from "../format";
import { tok, tokA } from "../theme";
import type { Market } from "../types";
import {
  appendBars, closeAll, endFor, equity, indexAt, MAX_LEVERAGE, newPaper, openPnl, orderProblem, REPLAY_INTERVALS, SPEEDS,
  START_CASH, stats, stepSecs, toBars, trade, FEE, type Bar, type Paper,
} from "../replay";

const LIMIT = 1000; // candles per request (the server's most)
const BEFORE = 300; // candles shown before the start, to read the chart

/** Dollars with cents, with a sign when asked: +$12.34 / −$5.00 */
export function money(v: number, sign = false): string {
  const s = sign && v > 0.004 ? "+" : v < -0.004 ? "−" : "";
  return `${s}$${Math.abs(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function when(t: number, secs: number): string {
  const d = new Date(t * 1000);
  return secs >= 86400
    ? d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })
    : d.toLocaleString("en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", hour12: false });
}

function loadError(e: unknown): string {
  if (e instanceof ApiError && e.status === 402) return "This coin is in Lite and Pro.";
  if (e instanceof ApiError && (e.status === 400 || e.status === 404)) return "Candles aren't available for this coin on this server.";
  if (e instanceof ApiError && (e.status === 502 || e.status === 503)) return "Older candles aren't available on this server right now. Try a more recent start.";
  return "Could not load candles right now. Try again in a moment.";
}

/**
 * Bar replay, like TradingView's: pick a moment in the past, then play the candles after it one at a time
 * (the future stays hidden) and practise buying and selling with a pretend $10,000 account.
 */
export default function Replay({ market, symbol, interval: firstInterval, onExit, onTimeframe, snapshot, compact = false }: {
  market: Market; symbol: string; interval: string; onExit: () => void; compact?: boolean; snapshot?: number[][]; onTimeframe?: (tf:string)=>void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const wrap = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candlesRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const volRef = useRef<ISeriesApi<"Histogram"> | null>(null);
  const entryLine = useRef<IPriceLine | null>(null);
  const drawn = useRef({ n: -1, first: 0 }); // what the chart already shows, so one step adds one candle
  const amtId = useId();

  const [interval, setIntervalKey] = useState(REPLAY_INTERVALS.some(([k]) => k === firstInterval) ? firstInterval : "15m");
  const secs = stepSecs(interval);
  const [bars, setBars] = useState<Bar[]>([]);
  const [cursor, setCursor] = useState(-1); // last bar shown; -1 = still picking a start
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(2);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [atEnd, setAtEnd] = useState(false);
  const [paper, setPaper] = useState<Paper>(newPaper);
  const [amount, setAmount] = useState("1000");
  const [date, setDate] = useState("");

  const picking = cursor < 0;
  const cur = cursor >= 0 ? bars[cursor] : undefined;
  const last = cur?.c ?? 0;

  // the newest candle is still forming: a replay only plays finished candles
  const finished = useCallback((rows: number[][], step: number) => toBars(rows).filter((b) => b.t + step <= Date.now() / 1000), []);

  const fetchBars = useCallback(async (end: number, step: number, iv: string): Promise<Bar[]> => {
    if (snapshot) return finished(snapshot,step);
    const j = await apiGet<{ candles: number[][] }>(`/api/klines/${market}/${symbol}?interval=${iv}&limit=${LIMIT}${end ? `&end=${end}` : ""}`);
    return finished(j.candles ?? [], step);
  }, [market, symbol, finished, snapshot]);

  // ---------------------------------------------------------------- the chart (one per timeframe)
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const chart = createChart(el, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: tok("text-3"), fontSize: 11, fontFamily: "Inter Variable, -apple-system, system-ui, sans-serif", attributionLogo: false },
      localization: { priceFormatter: (p: number) => price(p) },
      grid: { vertLines: { color: tokA("text", 0.03) }, horzLines: { color: tokA("text", 0.03) } },
      crosshair: { mode: CrosshairMode.Normal },
      rightPriceScale: { borderColor: tok("hair"), scaleMargins: { top: 0.06, bottom: 0.24 } },
      timeScale: { borderColor: tok("hair"), timeVisible: true, secondsVisible: false, rightOffset: 8 },
    });
    candlesRef.current = chart.addCandlestickSeries({ upColor: tok("up"), downColor: tok("down"), borderVisible: false, wickUpColor: tok("up"), wickDownColor: tok("down") });
    volRef.current = chart.addHistogramSeries({ priceScaleId: "vol", priceFormat: { type: "volume" }, lastValueVisible: false, priceLineVisible: false });
    chart.priceScale("vol").applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } });
    chartRef.current = chart;
    drawn.current = { n: -1, first: 0 };
    return () => {
      chart.remove();
      chartRef.current = null;
      candlesRef.current = null;
      volRef.current = null;
      entryLine.current = null;
    };
  }, [interval]);

  // ---------------------------------------------------------------- what the chart shows
  useEffect(() => {
    const c = candlesRef.current, v = volRef.current, chart = chartRef.current;
    if (!c || !v || !chart) return;
    const upto = picking ? bars.length - 1 : cursor;
    const shown = bars.slice(0, upto + 1);
    const volColor = (b: Bar) => (b.c >= b.o ? tokA("up", 0.35) : tokA("down", 0.35));
    const first = bars[0]?.t ?? 0;
    if (!picking && drawn.current.first === first && upto === drawn.current.n + 1 && upto > 0) {
      const b = bars[upto]; // one step: add the next candle only
      c.update({ time: b.t as UTCTimestamp, open: b.o, high: b.h, low: b.l, close: b.c });
      v.update({ time: b.t as UTCTimestamp, value: b.v, color: volColor(b) });
    } else {
      c.setData(shown.map((b) => ({ time: b.t as UTCTimestamp, open: b.o, high: b.h, low: b.l, close: b.c })));
      v.setData(shown.map((b) => ({ time: b.t as UTCTimestamp, value: b.v, color: volColor(b) })));
      if (shown.length) chart.timeScale().setVisibleLogicalRange({ from: Math.max(0, shown.length - (compact ? 80 : 140)), to: shown.length + 8 });
    }
    drawn.current = { n: upto, first };
  }, [bars, cursor, picking, compact, interval]);

  // practice trades: arrows on the candles they were made on, and a line at the open position's price
  useEffect(() => {
    const c = candlesRef.current;
    if (!c) return;
    const until = picking ? -Infinity : bars[cursor]?.t ?? -Infinity;
    const first = bars[0]?.t ?? Infinity;
    const marks: SeriesMarker<Time>[] = paper.fills
      .filter((f) => f.t >= first && f.t <= until)
      .map((f) => {
        const t = bars[indexAt(bars, f.t)]?.t ?? f.t; // a fill made on another timeframe sits on the candle that holds it
        return f.dir === "buy"
          ? { time: t as UTCTimestamp, position: "belowBar" as const, color: tok("up"), shape: "arrowUp" as const, text: "Buy" }
          : { time: t as UTCTimestamp, position: "aboveBar" as const, color: tok("down"), shape: "arrowDown" as const, text: "Sell" };
      })
      .sort((a, b) => (a.time as number) - (b.time as number));
    c.setMarkers(marks);
    if (entryLine.current) {
      c.removePriceLine(entryLine.current);
      entryLine.current = null;
    }
    if (paper.pos && !picking) {
      entryLine.current = c.createPriceLine({ price: paper.pos.entry, color: paper.pos.side === "long" ? tok("up") : tok("down"), lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: paper.pos.side === "long" ? "Long" : "Short" });
    }
  }, [paper, bars, cursor, picking, interval]);

  // ---------------------------------------------------------------- loading
  const seq = useRef(0); // only the newest request counts
  const loadLatest = useCallback(async (iv: string) => {
    const my = ++seq.current;
    setBusy(true);
    try {
      const b = await fetchBars(0, stepSecs(iv), iv);
      if (my !== seq.current) return;
      setBars(b);
      setCursor(-1);
      setErr(null);
    } catch (e) {
      if (my === seq.current) setErr(loadError(e));
    } finally {
      if (my === seq.current) setBusy(false);
    }
  }, [fetchBars]);

  /** Load candles around time `t` and show them up to there (`t` = the replay's "now"). */
  const startAt = useCallback(async (t: number, iv: string, keepNote = false) => {
    const step = stepSecs(iv);
    const my = ++seq.current;
    setPlaying(false);
    setBusy(true);
    try {
      const b = await fetchBars(endFor(t, step, LIMIT, BEFORE, Date.now() / 1000), step, iv);
      if (my !== seq.current) return;
      const i = indexAt(b, t);
      if (i < 0) {
        setErr("There are no candles that far back for this coin. Pick a later start.");
        return;
      }
      setBars(b);
      setCursor(i);
      setAtEnd(i >= b.length - 1 && b[b.length - 1].t + 2 * step > Date.now() / 1000);
      setErr(null);
      if (!keepNote) setNote(null);
      wrap.current?.focus({ preventScroll: true });
    } catch (e) {
      if (my === seq.current) setErr(loadError(e));
    } finally {
      if (my === seq.current) setBusy(false);
    }
  }, [fetchBars]);

  useEffect(() => {
    setCursor(-1);
    setBars([]);
    setPaper(newPaper());
    setNote(null);
    loadLatest(interval);
    // a new coin or market starts a new replay; a new timeframe is handled by changeInterval
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [market, symbol]);

  /** A new start: an open position can't travel to another moment, so it is closed at the last replay price first. */
  const chooseStart = (t: number) => {
    if (paper.pos && cur) {
      setPaper(closeAll(paper, cur.c, cur.t));
      setNote("Your open practice position was closed at the last replay price.");
      startAt(t, interval, true);
      return;
    }
    startAt(t, interval);
  };

  const newStart = () => {
    setPlaying(false);
    if (paper.pos && cur) {
      setPaper(closeAll(paper, cur.c, cur.t));
      setNote("Your open practice position was closed at the last replay price.");
    }
    setCursor(-1);
    loadLatest(interval);
  };

  const changeInterval = (iv: string) => {
    onTimeframe?.(iv);
    setPlaying(false);
    if (picking) {
      setIntervalKey(iv);
      loadLatest(iv);
      return;
    }
    // keep the replay at the same moment: show the new timeframe's candles that had finished by then
    const now = (cur?.t ?? 0) + secs;
    setIntervalKey(iv);
    startAt(now - stepSecs(iv), iv, true);
  };

  // pick a start by clicking a candle
  const pickRef = useRef({ picking, choose: chooseStart });
  pickRef.current = { picking, choose: chooseStart };
  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;
    const onClick = (p: { time?: Time }) => {
      if (pickRef.current.picking && typeof p.time === "number") pickRef.current.choose(p.time);
    };
    chart.subscribeClick(onClick);
    return () => chart.unsubscribeClick(onClick);
  }, [interval]);

  // ---------------------------------------------------------------- playing
  const more = useRef(false);
  const step = useCallback(() => {
    if (cursor < 0) return;
    if (cursor < bars.length - 1) {
      setCursor(cursor + 1);
      return;
    }
    // out of loaded candles: fetch the next page, or stop at the newest finished candle
    const lastT = bars[bars.length - 1]?.t ?? 0;
    if (more.current) return;
    if (snapshot || lastT + 2 * secs > Date.now() / 1000) {
      setPlaying(false);
      setAtEnd(true);
      return;
    }
    more.current = true;
    const my = seq.current;
    fetchBars(endFor(lastT, secs, LIMIT, 1, Date.now() / 1000), secs, interval)
      .then((b) => {
        if (my !== seq.current) return;
        const next = appendBars(bars, b);
        if (next.length === bars.length) {
          setPlaying(false);
          setAtEnd(true);
          return;
        }
        setBars(next);
        setCursor(cursor + 1);
      })
      .catch((e) => {
        if (my !== seq.current) return;
        setPlaying(false);
        setErr(loadError(e));
      })
      .finally(() => {
        more.current = false;
      });
  }, [cursor, bars, secs, interval, fetchBars, snapshot]);

  const stepRef = useRef(step);
  stepRef.current = step;
  useEffect(() => {
    if (!playing) return;
    const id = window.setInterval(() => stepRef.current(), 1000 / speed);
    return () => window.clearInterval(id);
  }, [playing, speed]);

  // ---------------------------------------------------------------- practice orders
  const usdAmt = Number(amount);
  const order = (dir: "buy" | "sell") => {
    if (!cur) return;
    const why = orderProblem(paper, dir, usdAmt, cur.c);
    if (why) {
      setNote(why);
      return;
    }
    setNote(null);
    setPaper(trade(paper, dir, usdAmt, cur.c, cur.t));
  };
  const close = () => cur && setPaper(closeAll(paper, cur.c, cur.t));

  // keys (when the replay box has focus): space = play/pause, right arrow = next candle, B / S = buy / sell, C = close
  const onKey = (e: React.KeyboardEvent) => {
    const tag = (e.target as HTMLElement).tagName;
    if (picking || tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA") return;
    if (tag === "BUTTON" && (e.key === " " || e.key === "Enter")) return; // the button itself handles these
    if (e.key === " ") {
      e.preventDefault();
      if (!atEnd) setPlaying((p) => !p);
    } else if (e.key === "ArrowRight") {
      e.preventDefault();
      setPlaying(false);
      step();
    } else if (e.key === "b" || e.key === "B") order("buy");
    else if (e.key === "s" || e.key === "S") order("sell");
    else if (e.key === "c" || e.key === "C") close();
  };

  const random = () => {
    if (snapshot && bars.length > 1) {
      chooseStart(bars[Math.floor(Math.random() * (bars.length-1))].t);
      return;
    }
    // anywhere from a few days to about two years back (fewer for 1-minute candles, which are many)
    const now = Date.now() / 1000;
    const span = Math.min(secs * 20_000, 2 * 365 * 86400);
    const t = Math.floor(now - 200 * secs - Math.random() * Math.max(span - 200 * secs, secs));
    chooseStart(Math.floor(t / secs) * secs);
  };

  const goDate = () => {
    const t = Math.floor(new Date(date).getTime() / 1000);
    if (!Number.isFinite(t)) return setNote("Pick a date and time first.");
    if (t > Date.now() / 1000 - 10 * secs) return setNote("Pick a time in the past (at least 10 candles ago).");
    chooseStart(Math.floor(t / secs) * secs);
  };

  const st = stats(paper);
  const eq = equity(paper, last || paper.pos?.entry || 0);
  const open = openPnl(paper, last);

  return (
    <div className={`replay${compact ? " compact" : ""}`} ref={wrap} tabIndex={-1} onKeyDown={onKey} aria-label="Bar replay">
      <div className="replaybar">
        <span className="replaytag">Replay</span>
        <div className="seg small">
          {REPLAY_INTERVALS.filter(([k])=>!snapshot || k==="1m").map(([k]) => <button key={k} className={interval === k ? "on" : ""} onClick={() => changeInterval(k)} disabled={busy}>{k}</button>)}
        </div>
        {!picking && (
          <>
            <button className="small" onClick={() => setPlaying((p) => !p)} disabled={busy || atEnd} aria-label={playing ? "Pause" : "Play"}>{playing ? "❚❚ Pause" : "▶ Play"}</button>
            <button className="small" onClick={() => { setPlaying(false); step(); }} disabled={busy || atEnd} title="Next candle (→)">Next ›</button>
            <select className="small" value={speed} onChange={(e) => setSpeed(Number(e.target.value))} aria-label="Speed">
              {SPEEDS.map((s) => <option key={s} value={s}>{s}x</option>)}
            </select>
            <button className="small" onClick={newStart} disabled={busy}>New start</button>
          </>
        )}
        <button className="small" onClick={onExit}>Exit replay</button>
      </div>

      {picking ? (
        <div className="replaypick small">
          <span><b>Click a candle</b> to start the replay there, or</span>
          <button className="small" onClick={random} disabled={busy}>Random start</button>
          {!snapshot && <><span className="muted">or from</span><input type="datetime-local" className="small" value={date} onChange={(e) => setDate(e.target.value)} aria-label="Start date and time" />
          <button className="small" onClick={goDate} disabled={busy || !date}>Go</button></>}
        </div>
      ) : (
        <div className="clegend small">
          <span><b>{cur ? when(cur.t, secs) : "…"}</b></span>
          {cur && (
            <>
              <span>O {price(cur.o)}</span><span>H {price(cur.h)}</span><span>L {price(cur.l)}</span>
              <span className={cur.c >= cur.o ? "up" : "down"}>C {price(cur.c)}</span>
            </>
          )}
          {atEnd && <span className="muted">You reached the newest finished candle.</span>}
        </div>
      )}
      {err && <div className="warnline small">{err}</div>}
      {note && <div className="warnline small">{note}</div>}
      {busy && <div className="muted small">Loading candles…</div>}

      <div ref={box} className="replaychart" style={{ height: compact ? 280 : 380 }} />

      {!picking && (
        <div className="replaytrade">
          <div className="row gap wrap">
            <label className="small muted" htmlFor={amtId}>Amount $</label>
            <input id={amtId} className="replayamt" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value.replace(/[^0-9.]/g, ""))} aria-label="Practice amount in dollars" />
            <button className="replaybuy" onClick={() => order("buy")} disabled={!cur || !(usdAmt > 0)} title="Buy (B)">Buy</button>
            <button className="replaysell" onClick={() => order("sell")} disabled={!cur || !(usdAmt > 0)} title="Sell (S)">Sell</button>
            <button className="small" onClick={close} disabled={!paper.pos} title="Close (C)">Close position</button>
            <button className="small" onClick={() => { setPaper(newPaper()); setNote(null); }}>Reset account</button>
          </div>
          <div className="replaystats small">
            <span>Account <b>{money(eq)}</b> <span className={eq - START_CASH >= 0 ? "up" : "down"}>({money(eq - START_CASH, true)})</span></span>
            {paper.pos ? (
              <span>{paper.pos.side === "long" ? "Long" : "Short"} {money(paper.pos.qty * paper.pos.entry)} at {price(paper.pos.entry)}: <b className={open >= 0 ? "up" : "down"}>{money(open, true)}</b></span>
            ) : <span className="muted">No open position</span>}
            <span>{st.trades} closed {st.trades === 1 ? "trade" : "trades"}{st.winRate !== null && `, ${st.winRate.toFixed(0)}% won`}{st.trades > 0 && <>, net <b className={st.net >= 0 ? "up" : "down"}>{money(st.net, true)}</b></>}</span>
          </div>
          {!compact && (
            <p className="muted small replayhelp">
              Pretend money only: nothing is sent to any exchange. Orders fill at the close of the last candle you can see, with a {(FEE * 100).toFixed(2)}% fee each way, up to {MAX_LEVERAGE}x your account.
              Keys: space plays or pauses, → shows the next candle, B buys, S sells, C closes.
            </p>
          )}
        </div>
      )}
    </div>
  );
}
