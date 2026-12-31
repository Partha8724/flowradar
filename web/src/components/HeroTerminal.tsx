import { useEffect, useMemo, useRef, useState } from "react";
import type { IChartApi, UTCTimestamp } from "lightweight-charts";
import { cleanBars, gaps, spacing } from "../marketBars";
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
 */
export default function HeroTerminal({ rows, market, win, locked = 0 }: { rows: ScannerRow[]; market: Market; win: WindowKey; locked?: number }) {
  const busiest = useMemo(() => [...rows].sort((a, b) => b.volume_usd - a.volume_usd), [rows]);
  const [picked, setPicked] = useState("BTCUSDT");
  const [tf,setTf] = useState("1m");
  const symbol = rows.some(r=>r.symbol===picked) ? picked : busiest[0]?.symbol ?? "BTCUSDT";
  const tabs = [...new Set(["BTCUSDT","ETHUSDT",symbol,...busiest.map(r=>r.symbol)])].filter(s=>rows.some(r=>r.symbol===s)).slice(0,4);
  const row = rows.find((r) => r.symbol === symbol);
  const flow = busiest.slice(0, 7);
  const buy = row?.buy_usd ?? 0, sell = row?.sell_usd ?? 0;
  const imb = row?.book?.imbalance;
  const coin = row?.base ?? symbol.replace("USDT", "");

  return (
    <div className="stage3d">
      <div className="terminal" role="region" aria-label={`Live trading desk for ${symbol.replace("USDT", "")}`}>
        <div className="termbar">
          <div className="seg termtabs" role="tablist" aria-label="Coin">
            {(tabs.length ? tabs : [symbol]).map((s) => (
              <button key={s} role="tab" aria-selected={s === symbol} className={s === symbol ? "on" : ""} onClick={() => setPicked(s)}>
                {s.replace("USDT", "")}
              </button>
            ))}
          </div>
          <span className="termmeta">{market === "futures" ? "Futures" : "Spot"}</span>
          <div className="seg miniFrames" role="group" aria-label="Candle duration">
            {["1m","5m","15m","1h"].map(v=><button key={v} aria-pressed={tf===v} className={tf===v?"on":""} onClick={()=>setTf(v)}>{v}</button>)}
          </div>
          <a className="chartOpen" href={"#/coin/"+market+"/"+symbol}>Inspect {coin} ↗</a>
        </div>

        <div className="termbody">
          <div className="termchart">
            <div className="termquote">
              <span className="termsym">{row ? <CoinIcon base={row.base} size={22} /> : null}<span>{symbol.replace("USDT", "")}<span className="muted">/USDT</span></span></span>
              <span className="termprice">{row ? price(row.price) : "—"}</span>
              {row && <span className={row.chg24h >= 0 ? "up" : "down"}>{pct(row.chg24h)} 24h</span>}
            </div>
            <MiniCandles key={market+symbol+tf} market={market} symbol={symbol} tf={tf} />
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
function MiniCandles({ market, symbol, tf }: { market: Market; symbol: string; tf: string }) {
  const [info,caption]=useState("");
  const [hover,inspect]=useState("");
  const box = useRef<HTMLDivElement>(null);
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
        handleScroll: { mouseWheel:false, pressedMouseMove:true, horzTouchDrag:true, vertTouchDrag:false }, handleScale: { mouseWheel:false, pinch:true },
      });
      const c = chart.addCandlestickSeries({ upColor: tok("up"), downColor: tok("down"), borderVisible: false, wickUpColor: tok("up"), wickDownColor: tok("down") });
      const total = chart.addHistogramSeries({ priceScaleId: "vol", priceFormat: { type: "volume" }, color: tokA("down", 0.42), lastValueVisible: false, priceLineVisible: false });
      const bought = chart.addHistogramSeries({ priceScaleId: "vol", priceFormat: { type: "volume" }, color: tokA("up", 0.65), lastValueVisible: false, priceLineVisible: false });
      chart.priceScale("vol").applyOptions({ scaleMargins: { top: 0.78, bottom: 0 } });
      let busy=false, first=true, source="";
      chart.subscribeCrosshairMove(ev=>{
        const bar=ev.seriesData.get(c);
        inspect(bar && "open" in bar ? [new Date(Number(bar.time)*1000).toISOString().slice(11,16)+" UTC","O "+price(bar.open),"H "+price(bar.high),"L "+price(bar.low),"C "+price(bar.close)].join("   ") : "");
      });
      const load = async () => {
        if (busy || cancelled) return;
        busy=true;
        try {
          const j = await apiGet<{ candles: number[][]; source?:string }>(`/api/klines/${market}/${symbol}?interval=${tf}&limit=150`);
          if (cancelled) return;
          const bars=cleanBars(j.candles);
          if(!bars.length) throw new Error("No bars");
          const seconds=spacing[tf];
          const delayed=Date.now()/1000-bars[bars.length-1][0]>seconds+30;
          if(source!==j.source) inspect("");
          source=j.source||"unknown";
          caption(source.toUpperCase()+" · "+tf+" · "+(delayed?"Delayed":gaps(bars,seconds)?"Gaps in history":"Updated "+new Date().toISOString().slice(11,19)+" UTC"));
          const d: Candle[] = bars.map(([t, o, h, l, cl, v, b]) => ({ t, o, h, l, c: cl, v, b }));
          c.setData(d.map((x) => ({ time: x.t as UTCTimestamp, open: x.o, high: x.h, low: x.l, close: x.c })));
          total.setData(d.map((x) => ({ time: x.t as UTCTimestamp, value: x.v })));
          bought.setData(d.map((x) => ({ time: x.t as UTCTimestamp, value: Math.max(x.b, 0) }))); // -1 = split unknown (backup history)
          total.applyOptions({ color: d.some((x) => x.b < 0) ? tokA("text", 0.22) : tokA("down", 0.42) });
          if(first) chart?.timeScale().setVisibleLogicalRange({from:Math.max(0,d.length-Math.max(24,Math.floor(el.clientWidth/9))),to:d.length+3});
          first=false;
          setState(d.length ? "ok" : "error");
        } catch {
          if (!cancelled) setState("error");
        } finally {busy=false;}
      };
      await load();
      if (!cancelled) timer = window.setInterval(load, tf==="1m"?5000:15000);
    })().catch(() => !cancelled && setState("error"));
    return () => {
      cancelled = true;
      stop.forEach((f) => f());
      window.clearInterval(timer);
      chart?.remove();
    };
  }, [market, symbol, tf]);

  return (
    <div className="termcanvas">
      <div className="chartReadout">{hover || info}</div>
      <div ref={box} className="termplot" />
      {state !== "ok" && <div className="termwait">{state === "loading" ? "Loading candles" : "Chart unavailable · retrying"}</div>}
    </div>
  );
}
