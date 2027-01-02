import { candleInk, axisType, chartGrid } from "../chartStyle";
import { useEffect, useRef, useState } from "react";
import { ColorType, CrosshairMode, createChart, type IChartApi, type ISeriesApi, type UTCTimestamp } from "lightweight-charts";
import { apiGet } from "../api";
import type { FocusModel } from "../focusModel";
import type { Market } from "../types";
import { price, usd } from "../format";
import { tok, tokA } from "../theme";
import { ZoneLayer } from "../zoneLayer";
import Replay from "./Replay";
import ZonePick from "./ZonePick";

const INTERVALS: [string, number][] = [["1m", 60], ["5m", 300], ["15m", 900], ["1h", 3600], ["4h", 14400], ["1d", 86400]];

type Candle = { t: number; o: number; h: number; l: number; c: number; v: number; b: number }; // v = total $, b = bought $

/** Candles with real buy vs sell volume underneath. Green part of each volume bar = bought, red = sold. */
export default function Candles({ market, symbol, model, practice }: { market: Market; symbol: string; model: FocusModel; practice?: {interval:string; change:(tf:string)=>void} }) {
  const box = useRef<HTMLDivElement>(null);
  const [interval, setIntervalKey] = useState(practice?.interval ?? "1m");
  const [legend, setLegend] = useState<Candle | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [source, setSource] = useState<string>("binance");
  const [replay, setReplay] = useState(false);
  const [layer] = useState(() => new ZoneLayer());

  useEffect(() => {
    const el = box.current;
    if (!el || replay) return;
    const secs = INTERVALS.find(([k]) => k === interval)![1];
    const chart: IChartApi = createChart(el, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "transparent" }, ...axisType,
        attributionLogo: false }, // credited in the page footer instead (Apache-2.0 NOTICE)
      localization: { priceFormatter: (p: number) => price(p) },
      grid: chartGrid,
      crosshair: { mode: CrosshairMode.Normal, vertLine: { color: tokA("text", 0.25), width: 1, style: 3, labelBackgroundColor: "#435063" }, horzLine: { color: tokA("text", 0.25), width: 1, style: 3, labelBackgroundColor: "#435063" } },
      rightPriceScale: { borderColor: tok("hair"), scaleMargins: { top: 0.06, bottom: 0.3 } },
      timeScale: { borderColor: tok("hair"), timeVisible: true, secondsVisible: false, rightOffset: 4 },
    });
    const candles: ISeriesApi<"Candlestick"> = chart.addCandlestickSeries({
      ...candleInk(),
    });
    candles.attachPrimitive(layer as unknown as Parameters<typeof candles.attachPrimitive>[0]);
    const total = chart.addHistogramSeries({ priceScaleId: "vol", priceFormat: { type: "volume" }, color: tokA("down", 0.42), lastValueVisible: false, priceLineVisible: false });
    const bought = chart.addHistogramSeries({ priceScaleId: "vol", priceFormat: { type: "volume" }, color: tokA("up", 0.65), lastValueVisible: false, priceLineVisible: false });
    chart.priceScale("vol").applyOptions({ scaleMargins: { top: 0.75, bottom: 0 } });

    let data: Candle[] = [];
    let lastTrade = 0;
    let cancelled = false;
    let hovering = false;
    const byTime = new Map<number, Candle>();

    const draw = (c: Candle) => {
      const t = c.t as UTCTimestamp;
      candles.update({ time: t, open: c.o, high: c.h, low: c.l, close: c.c });
      total.update({ time: t, value: c.v });
      bought.update({ time: t, value: Math.max(c.b, 0) });
    };

    const load = async () => {
      try {
        const j = await apiGet<{ candles: number[][]; source?: string }>(`/api/klines/${market}/${symbol}?interval=${interval}&limit=500`);
        if (cancelled) return;
        setSource(j.source ?? "binance");
        data = (j.candles as number[][]).map(([t, o, h, l, c, v, b]) => ({ t, o, h, l, c, v, b }));
        byTime.clear();
        data.forEach((c) => byTime.set(c.t, c));
        candles.setData(data.map((c) => ({ time: c.t as UTCTimestamp, open: c.o, high: c.h, low: c.l, close: c.c })));
        const backup = j.source === "okx" || j.source === "gate" || j.source === "coinbase";
        total.applyOptions({ color: backup ? tokA("text", 0.22) : tokA("down", 0.42) }); // grey: the split is unknown
        total.setData(data.map((c) => ({ time: c.t as UTCTimestamp, value: c.v })));
        // backup exchanges (OKX, Gate.io) don't say how much was bought: b = -1, then no green bar is drawn
        bought.setData(data.map((c) => ({ time: c.t as UTCTimestamp, value: Math.max(c.b, 0) })));
        // only add live trades that happened after the newest candle we got from Binance
        const tr = model.trades;
        lastTrade = tr.length ? tr[tr.length - 1][0] : Date.now();
        setLegend(data[data.length - 1] ?? null);
        setError(null);
      } catch (e) {
        const msg = String(e);
        setError(/\((400|404)\)/.test(msg) ? "Candles aren't available for this coin on this server."
          : /\((502|503)\)/.test(msg) ? "Binance candle history is blocked here - live candles will appear after a few minutes."
          : "Could not load candles right now - retrying every minute.");
      }
    };
    load();
    const reload = window.setInterval(load, 60_000); // re-sync with Binance every minute

    // live: fold new trades into the current candle
    const live = window.setInterval(() => {
      if (!data.length) return;
      const tr = model.trades;
      const fresh = tr.filter((t) => t[0] > lastTrade);
      if (!fresh.length) return;
      lastTrade = fresh[fresh.length - 1][0];
      for (const [ms, p, , isBuy, u] of fresh) {
        const bt = Math.floor(ms / 1000 / secs) * secs;
        let c = byTime.get(bt);
        if (!c) {
          const prev = data[data.length - 1];
          if (prev && bt < prev.t) continue;
          c = { t: bt, o: prev ? prev.c : p, h: p, l: p, c: p, v: 0, b: 0 };
          byTime.set(bt, c);
          data.push(c);
        }
        c.h = Math.max(c.h, p);
        c.l = Math.min(c.l, p);
        c.c = p;
        c.v += u;
        if (isBuy && c.b >= 0) c.b += u; // -1 = split unknown (backup history): stays unknown
        draw(c);
      }
      if (!hovering) setLegend({ ...data[data.length - 1] });
    }, 500);

    chart.subscribeCrosshairMove((param) => {
      hovering = !!param.time;
      if (!param.time) {
        setLegend(data[data.length - 1] ?? null);
        return;
      }
      const c = byTime.get(param.time as number);
      if (c) setLegend({ ...c });
    });

    return () => {
      cancelled = true;
      window.clearInterval(reload);
      window.clearInterval(live);
      chart.remove();
    };
  }, [market, symbol, interval, model, replay, layer]);

  if (replay) {
    return (
      <section className="card candlecard">
        <div className="row between">
          <div>
            <h3 style={{ marginBottom: 2 }}>Bar replay</h3>
            <div className="muted small">Play past candles one at a time and practise trading without seeing what comes next.</div>
          </div>
        </div>
        <Replay market={market} symbol={symbol} interval={interval} onExit={() => setReplay(false)} />
      </section>
    );
  }

  const sold = legend ? legend.v - legend.b : 0;
  const buyPct = legend && legend.v ? (legend.b / legend.v) * 100 : 50;
  return (
    <section className="card candlecard">
      <div className="row between">
        <div>
          <h3 style={{ marginBottom: 2, whiteSpace: "nowrap" }}>Candles</h3>
          <div className="muted small">{source === "okx" || source === "gate" || source === "coinbase"
            ? `History from ${{ okx: "OKX", gate: "Gate.io", coinbase: "Coinbase (USD)" }[source]} (Binance is not reachable from this server right now): grey bars = volume, bought/sold split not available`
            : `Volume bars: green = bought, red = sold${source === "live" ? ", built live since the server started" : ""}`}</div>
        </div>
        <div className="row gap wrap">
          <ZonePick layer={layer} symbol={symbol} tf={interval} />
          <div className="seg small">
            {INTERVALS.map(([k]) => (
              <button key={k} className={interval === k ? "on" : ""} onClick={() => { setIntervalKey(k); practice?.change(k); }}>{k}</button>
            ))}
          </div>
          {!practice && <><button className="small replaybtn" onClick={() => setReplay(true)} title="Bar replay: play past candles one by one and practise">⏪ Replay</button>
            {symbol.endsWith("USDT") && <a className="small" href={`#/practice/live/${market}/${symbol}/${interval}`}>Practice ↗</a>}
          </>}
        </div>
      </div>
      <div className="clegend small">
        {legend ? (
          <>
            <span className="muted">{new Date(legend.t * 1000).toLocaleString("en-GB", { hour12: false })}</span>
            <span>O {price(legend.o)}</span><span>H {price(legend.h)}</span><span>L {price(legend.l)}</span>
            <span className={legend.c >= legend.o ? "up" : "down"}>C {price(legend.c)}</span>
            {legend.b < 0 ? <span>Volume {usd(legend.v)}</span> : (
              <>
                <span className="up">Bought {usd(legend.b)}</span>
                <span className="down">Sold {usd(sold)}</span>
                <span className={buyPct >= 50 ? "up" : "down"}>{buyPct.toFixed(0)}% buys</span>
              </>
            )}
          </>
        ) : error ? <span className="down">{error}</span> : <span className="muted">Loading candles…</span>}
      </div>
      <div ref={box} className="candles" />
    </section>
  );
}
