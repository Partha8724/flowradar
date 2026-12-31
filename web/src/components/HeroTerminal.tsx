import { useEffect, useMemo, useRef, useState } from "react";
import type { IChartApi, ISeriesApi, UTCTimestamp } from "lightweight-charts";
import { apiGet } from "../api";
import { pct, price, usd } from "../format";
import { tok, tokA } from "../theme";
import type { Market, ScannerRow, WindowKey } from "../types";
import CoinIcon from "./CoinIcon";
import { DeltaBar } from "./SignalTag";

type Candle = { t: number; o: number; h: number; l: number; c: number; v: number; b: number };

/**
 * The home page's live trading desk: candles with bought/sold volume for one coin,
 * the order flow of the busiest coins beside it, and the coin's numbers underneath.
 * Everything comes from the same live scanner feed and the same /api/klines the coin page uses.
 * The panel sits tilted back in 3D and lies flat as the visitor scrolls (transform only).
 */
export default function HeroTerminal({ rows, market, win, locked = 0 }: { rows: ScannerRow[]; market: Market; win: WindowKey; locked?: number }) {
  const busiest = useMemo(() => [...rows].sort((a, b) => b.volume_usd - a.volume_usd), [rows]);
  const tabs = busiest.slice(0, 4).map((r) => r.symbol);
  const [picked, setPicked] = useState<string | null>(null);
  const symbol = picked && rows.some((r) => r.symbol === picked) ? picked : tabs[0] ?? "BTCUSDT";
  const row = rows.find((r) => r.symbol === symbol);
  const flow = busiest.slice(0, 7);
  const stage = useRef<HTMLDivElement>(null);

  // 3D: tilted back at the top of the page, flat once the visitor has scrolled into it; a slight turn toward the pointer.
  useEffect(() => {
    const el = stage.current;
    if (!el || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let frame = 0, px = 0, py = 0;
    const paint = () => {
      frame = 0;
      const r = el.getBoundingClientRect();
      const vh = window.innerHeight || 800;
      const p = Math.min(1, Math.max(0, (vh - r.top) / (vh * 0.9))); // 0 when the panel's top is at the bottom edge, 1 when it reaches 10% from the top
      el.style.setProperty("--tilt", (1 - p).toFixed(3));
      el.style.setProperty("--px", px.toFixed(3));
      el.style.setProperty("--py", py.toFixed(3));
    };
    const ask = () => { if (!frame) frame = requestAnimationFrame(paint); };
    const move = (e: PointerEvent) => {
      if (e.pointerType !== "mouse") return;
      const r = el.getBoundingClientRect();
      px = Math.max(-1, Math.min(1, (e.clientX - (r.left + r.width / 2)) / (r.width / 2)));
      py = Math.max(-1, Math.min(1, (e.clientY - (r.top + r.height / 2)) / (r.height / 2)));
      ask();
    };
    const leave = () => { px = 0; py = 0; ask(); };
    paint();
    window.addEventListener("scroll", ask, { passive: true });
    window.addEventListener("resize", ask);
    el.addEventListener("pointermove", move);
    el.addEventListener("pointerleave", leave);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("scroll", ask);
      window.removeEventListener("resize", ask);
      el.removeEventListener("pointermove", move);
      el.removeEventListener("pointerleave", leave);
    };
  }, []);

  const buy = row?.buy_usd ?? 0, sell = row?.sell_usd ?? 0;
  const imb = row?.book?.imbalance;
  const coin = row?.base ?? symbol.replace("USDT", "");

  return (
    <div className="stage3d" ref={stage}>
      <div className="terminal" role="region" aria-label={`Live trading desk for ${symbol.replace("USDT", "")}`}>
        <div className="termbar">
          <div className="seg termtabs" role="tablist" aria-label="Coin">
            {(tabs.length ? tabs : [symbol]).map((s) => (
              <button key={s} role="tab" aria-selected={s === symbol} className={s === symbol ? "on" : ""} onClick={() => setPicked(s)}>
                {s.replace("USDT", "")}
              </button>
            ))}
          </div>
          <span className="termmeta">{market === "futures" ? "Futures" : "Spot"}, 1m candles</span>
        </div>

        <div className="termbody">
          <div className="termchart">
            <div className="termquote">
              <span className="termsym">{row ? <CoinIcon base={row.base} size={22} /> : null}<span>{symbol.replace("USDT", "")}<span className="muted">/USDT</span></span></span>
              <span className="termprice">{row ? price(row.price) : "—"}</span>
              {row && <span className={row.chg24h >= 0 ? "up" : "down"}>{pct(row.chg24h)} 24h</span>}
            </div>
            <MiniCandles market={market} symbol={symbol} last={row?.price} />
          </div>

          <aside className="termside" aria-label={`Order flow, last ${win}`}>
            <div className="termhead"><span>Order flow, {win}</span><span>Net</span></div>
            <ol className="tflowlist">
              {flow.length === 0 && Array.from({ length: 6 }, (_, i) => <li key={i} className="tflow skel" aria-hidden />)}
              {flow.map((r) => (
                <li key={r.symbol} className={`tflow ${r.symbol === symbol ? "on" : ""}`}>
                  <button onClick={() => setPicked(r.symbol)}>
                    <span className="flowcoin"><CoinIcon base={r.base} size={18} />{r.base}</span>
                    <span className={r.delta_usd >= 0 ? "up" : "down"}>{usd(r.delta_usd, true)}</span>
                    <DeltaBar buyPct={r.buy_pct} />
                  </button>
                </li>
              ))}
            </ol>
            {locked > 0 && flow.length > 0 && flow.length < 7 && (
              <p className="termmore"><a href="#/pricing">Unlock {locked} more coins with Lite or Pro</a></p>
            )}
          </aside>
        </div>

        <dl className="termfoot">
          <div><dt>{coin} bought, {win}</dt><dd className="up">{row ? usd(buy) : "—"}</dd></div>
          <div><dt>{coin} sold, {win}</dt><dd className="down">{row ? usd(sell) : "—"}</dd></div>
          <div><dt>{coin} net flow</dt><dd className={buy >= sell ? "up" : "down"}>{row ? usd(buy - sell, true) : "—"}</dd></div>
          <div><dt>{coin} order book</dt><dd>{imb === undefined ? "—" : `${Math.round(Math.abs(imb) * 100)}% to ${imb >= 0 ? "buyers" : "sellers"}`}</dd></div>
        </dl>
      </div>
    </div>
  );
}

/** Candles with bought (green) and sold (red) volume, lazily loading the chart library so the first paint stays light. */
function MiniCandles({ market, symbol, last }: { market: Market; symbol: string; last?: number }) {
  const box = useRef<HTMLDivElement>(null);
  const series = useRef<{ c: ISeriesApi<"Candlestick">; tail: Candle | null } | null>(null);
  const [state, setState] = useState<"loading" | "ok" | "error">("loading");

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    let chart: IChartApi | null = null, cancelled = false, timer = 0;
    const stop: (() => void)[] = [];
    setState("loading");
    // wait until the desk is about to be seen, then until the browser is idle, before fetching the chart library
    const near = new Promise<void>((ok) => {
      const io = new IntersectionObserver((es) => { if (es.some((e) => e.isIntersecting)) { io.disconnect(); ok(); } }, { rootMargin: "120px" });
      io.observe(el);
      stop.push(() => io.disconnect());
    });
    const idle = () => new Promise<void>((ok) => (typeof window.requestIdleCallback === "function" ? window.requestIdleCallback(() => ok(), { timeout: 1500 }) : setTimeout(ok, 300)));
    (async () => {
      await near;
      await idle();
      if (cancelled) return;
      const lc = await import("lightweight-charts");
      if (cancelled) return;
      chart = lc.createChart(el, {
        autoSize: true,
        layout: { background: { type: lc.ColorType.Solid, color: "transparent" }, textColor: tok("text-3"), fontSize: 11, fontFamily: "Inter Variable, -apple-system, system-ui, sans-serif", attributionLogo: false },
        localization: { priceFormatter: (p: number) => price(p) },
        grid: { vertLines: { color: tokA("text", 0.035) }, horzLines: { color: tokA("text", 0.035) } },
        crosshair: { mode: lc.CrosshairMode.Normal, vertLine: { color: tokA("text", 0.25), width: 1, style: 3, labelBackgroundColor: tok("hair-2") }, horzLine: { color: tokA("text", 0.25), width: 1, style: 3, labelBackgroundColor: tok("hair-2") } },
        rightPriceScale: { borderColor: tok("hair"), scaleMargins: { top: 0.08, bottom: 0.28 } },
        timeScale: { borderColor: tok("hair"), timeVisible: true, secondsVisible: false, rightOffset: 3 },
        handleScroll: false, handleScale: false,
      });
      const c = chart.addCandlestickSeries({ upColor: tok("up"), downColor: tok("down"), borderVisible: false, wickUpColor: tok("up"), wickDownColor: tok("down") });
      const total = chart.addHistogramSeries({ priceScaleId: "vol", priceFormat: { type: "volume" }, color: tokA("down", 0.42), lastValueVisible: false, priceLineVisible: false });
      const bought = chart.addHistogramSeries({ priceScaleId: "vol", priceFormat: { type: "volume" }, color: tokA("up", 0.65), lastValueVisible: false, priceLineVisible: false });
      chart.priceScale("vol").applyOptions({ scaleMargins: { top: 0.78, bottom: 0 } });
      series.current = { c, tail: null };
      const load = async () => {
        try {
          const j = await apiGet<{ candles: number[][] }>(`/api/klines/${market}/${symbol}?interval=1m&limit=150`);
          if (cancelled) return;
          const d: Candle[] = j.candles.map(([t, o, h, l, cl, v, b]) => ({ t, o, h, l, c: cl, v, b }));
          c.setData(d.map((x) => ({ time: x.t as UTCTimestamp, open: x.o, high: x.h, low: x.l, close: x.c })));
          total.setData(d.map((x) => ({ time: x.t as UTCTimestamp, value: x.v })));
          bought.setData(d.map((x) => ({ time: x.t as UTCTimestamp, value: Math.max(x.b, 0) }))); // -1 = split unknown (backup history)
          total.applyOptions({ color: d.some((x) => x.b < 0) ? tokA("text", 0.22) : tokA("down", 0.42) });
          if (series.current) series.current.tail = d[d.length - 1] ?? null;
          chart?.timeScale().fitContent();
          setState(d.length ? "ok" : "error");
        } catch {
          if (!cancelled) setState("error");
        }
      };
      await load();
      timer = window.setInterval(load, 60_000);
    })().catch(() => !cancelled && setState("error"));
    return () => {
      cancelled = true;
      stop.forEach((f) => f());
      window.clearInterval(timer);
      series.current = null;
      chart?.remove();
    };
  }, [market, symbol]);

  // move the newest candle with the live price between minute refreshes; redraw at most once a second
  // (prices arrive several times a second, and each chart redraw costs the phone's main thread)
  const lastDraw = useRef(0);
  const pending = useRef<number | null>(null);
  useEffect(() => {
    const s = series.current;
    if (!s?.tail || !last) return;
    const t = s.tail;
    t.c = last; t.h = Math.max(t.h, last); t.l = Math.min(t.l, last);
    const draw = () => {
      pending.current = null;
      lastDraw.current = performance.now();
      s.c.update({ time: t.t as UTCTimestamp, open: t.o, high: t.h, low: t.l, close: t.c });
    };
    const wait = 1000 - (performance.now() - lastDraw.current);
    if (wait <= 0) draw();
    else if (pending.current === null) pending.current = window.setTimeout(draw, wait);
  }, [last]);
  useEffect(() => () => { if (pending.current !== null) window.clearTimeout(pending.current); }, []);

  return (
    <div className="termcanvas">
      <div ref={box} className="termplot" />
      {state !== "ok" && <div className="termwait">{state === "loading" ? "Loading candles" : "Candles will appear in a minute"}</div>}
    </div>
  );
}
