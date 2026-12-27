import { useEffect, useRef, useState } from "react";
import type { IChartApi, UTCTimestamp } from "lightweight-charts";
import { apiGet } from "../api";
import { price } from "../format";
import { atr, DEFAULT_ON, FREE, GROUPS, macd, rsi, stochastic, type Bar, type Id, type Line } from "../indicators";
import { tok, tokA } from "../theme";

const KEY = "fr.indicators2"; // 2: big boxes on zones are now off unless chosen

/** Which indicators are on, saved in this browser. A free visitor keeps only the free ones. */
export function useIndicators(paid: boolean): { on: Set<Id>; toggle: (id: Id) => void } {
  const [list, setList] = useState<Id[]>(() => { try { const v = JSON.parse(localStorage.getItem(KEY) || "null"); return Array.isArray(v) ? v : DEFAULT_ON; } catch { return DEFAULT_ON; } });
  const on = new Set(list.filter((id) => paid || FREE.includes(id)));
  const toggle = (id: Id) => setList((l) => {
    const next = l.includes(id) ? l.filter((x) => x !== id) : [...l, id];
    try { localStorage.setItem(KEY, JSON.stringify(next)); } catch { /* ignore */ }
    return next;
  });
  return { on, toggle };
}

export function IndicatorMenu({ on, toggle, paid }: { on: Set<Id>; toggle: (id: Id) => void; paid: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="indmenu">
      <button aria-expanded={open} onClick={() => setOpen(!open)}>Indicators ({[...on].filter((x) => x !== "volume" && x !== "labels").length} on)</button>
      {open && (
        <div className="indpanel">
          {GROUPS.map(([name, items]) => (
            <fieldset key={name}>
              <legend>{name}</legend>
              {items.map(([id, label]) => {
                const locked = !paid && !FREE.includes(id);
                return <label key={id} className={`chk ${locked ? "locked" : ""}`}><input type="checkbox" checked={on.has(id)} disabled={locked} onChange={() => toggle(id)} /> {label}</label>;
              })}
            </fieldset>
          ))}
          {!paid && <p className="small">Greyed items come with the free trial, Lite and Pro. <a href="#/pricing">See plans</a></p>}
        </div>
      )}
    </div>
  );
}

/** A longer history than the chart shows, so slow averages (200) have enough candles. Empty when the server has none. */
export function useHistory(symbol: string, tf: string): Bar[] {
  const [r, setR] = useState<{ k: string; bars: Bar[] }>({ k: "", bars: [] });
  const k = `${symbol}|${tf}`;
  useEffect(() => {
    let gone = false;
    const load = () => apiGet<{ candles: number[][] }>(`/api/klines/spot/${symbol}?interval=${tf}&limit=1000`)
      .then((j) => { if (!gone) setR({ k, bars: (j.candles ?? []).map(([t, o, h, l, c, v, b]) => ({ t, o, h, l, c, v, b: b >= 0 ? b : undefined })) }); }).catch(() => { /* the chart's own candles are used */ });
    void load();
    const iv = window.setInterval(load, 30_000);
    return () => { gone = true; window.clearInterval(iv); };
  }, [k]); // eslint-disable-line react-hooks/exhaustive-deps
  return r.k === k ? r.bars : [];
}

/** RSI, MACD, Stochastic and ATR in their own small charts, scrolling together with the big one. */
export function Oscillators({ chart, bars, from, on }: { chart: IChartApi | null; bars: Bar[]; from: number; on: Set<Id> }) {
  return <>{(["rsi", "macd", "stoch", "atr"] as const).filter((id) => on.has(id)).map((id) => <Pane key={id} id={id} chart={chart} bars={bars} from={from} />)}</>;
}

const TITLE = { rsi: "RSI 14", macd: "MACD 12, 26, 9", stoch: "Stochastic 14, 3, 3", atr: "ATR 14" };

/** `bars` is the long history; only candles from time `from` (the chart's first) are drawn, so both charts line up. */
function Pane({ id, chart, bars, from }: { id: keyof typeof TITLE; chart: IChartApi | null; bars: Bar[]; from: number }) {
  const box = useRef<HTMLDivElement>(null);
  const [now, setNow] = useState("");
  useEffect(() => {
    const el = box.current;
    if (!el || !chart || !bars.length) return;
    let gone = false, sub: IChartApi | null = null;
    let follow: ((r: unknown) => void) | null = null;
    import("lightweight-charts").then((lc) => {
      if (gone) return;
      sub = lc.createChart(el, { autoSize: true, handleScroll: false, handleScale: false, layout: { background: { type: lc.ColorType.Solid, color: "transparent" }, textColor: tok("text-3"), fontSize: 11, attributionLogo: false },
        grid: { vertLines: { visible: false }, horzLines: { color: tokA("text", 0.04) } }, rightPriceScale: { borderColor: tok("hair"), minimumWidth: el.clientWidth < 560 ? 58 : 84 }, timeScale: { visible: false } });
      const first = bars.findIndex((x) => x.t >= from), at = first < 0 ? bars.length : first;
      const data = (l: Line, color?: (v: number) => string) => bars.slice(at).map((x, i) => { const v = l[at + i]; return v === null ? { time: x.t as UTCTimestamp } : { time: x.t as UTCTimestamp, value: v, ...(color ? { color: color(v) } : {}) }; });
      const add = (l: Line, color: string) => { const s = sub!.addLineSeries({ color, lineWidth: 2, priceLineVisible: false, lastValueVisible: true }); s.setData(data(l)); return s; };
      const last = (l: Line) => l[l.length - 1], c = bars.map((x) => x.c);
      if (id === "rsi") {
        const v = rsi(c), s = add(v, tok("accent"));
        for (const p of [30, 70]) s.createPriceLine({ price: p, color: tokA("text", 0.3), lineStyle: 2, lineWidth: 1, axisLabelVisible: false, title: "" });
        setNow(last(v)?.toFixed(1) ?? "");
      } else if (id === "stoch") {
        const v = stochastic(bars), s = add(v.k, tok("accent"));
        add(v.d, tok("warn"));
        for (const p of [20, 80]) s.createPriceLine({ price: p, color: tokA("text", 0.3), lineStyle: 2, lineWidth: 1, axisLabelVisible: false, title: "" });
        setNow(last(v.k)?.toFixed(1) ?? "");
      } else if (id === "macd") {
        const v = macd(c);
        sub.addHistogramSeries({ priceLineVisible: false, lastValueVisible: false }).setData(data(v.hist, (x) => tokA(x >= 0 ? "up" : "down", 0.55)));
        add(v.macd, tok("accent")); add(v.signal, tok("warn"));
        setNow("");
      } else { const v = atr(bars); add(v, tok("accent")); setNow(last(v) === null ? "" : price(last(v)!)); }
      follow = () => { const r = chart.timeScale().getVisibleLogicalRange(); if (r) sub?.timeScale().setVisibleLogicalRange(r); };
      chart.timeScale().subscribeVisibleLogicalRangeChange(follow);
      follow(null);
    });
    return () => { gone = true; try { if (follow) chart.timeScale().unsubscribeVisibleLogicalRangeChange(follow); } catch { /* the big chart is already gone */ } sub?.remove(); };
  }, [chart, bars, from, id]);
  return <div className="oscpane"><span className="small muted">{TITLE[id]} <b className="num">{now}</b></span><div ref={box} /></div>;
}
