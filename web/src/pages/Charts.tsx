import { candleInk, axisType, chartGrid } from "../chartStyle";
import {DeskControls,type Layout,type Link} from "../components/DeskControls";
import DeskPanel from "../components/DeskPanel";
import { useEffect, useRef, useState } from "react";
import { ColorType, createChart, type IChartApi, type ISeriesApi, type UTCTimestamp } from "lightweight-charts";
import { apiGet, ApiError } from "../api";
import { normSymbol } from "../alertRules";
import { TrialOrPro, useAccess, useBilling } from "../components/Billing";
import Replay from "../components/Replay";
import { cleanBars, spacing, gaps, chartTime } from "../marketBars";
import { price } from "../format";
import ZonePick from "../components/ZonePick";
import { ZoneLayer } from "../zoneLayer";
import Zones from "./Zones";
import type { Market } from "../types";
import { tok, tokA } from "../theme";

/**
 * Several charts on one screen: 1, 2 or 4 panes, each its own coin, market and timeframe, saved in this browser.
 * Free: 2 panes on the free coins (BTC, ETH). Lite and Pro: 4 panes, any coin.
 */

export interface Pane { coin: string; market: Market; interval: string }
const INTERVALS = ["1m", "5m", "15m", "1h", "4h", "1d"];
const KEY = "fr.charts.v1";
const DEFAULT: Pane[] = [
  { coin: "BTC", market: "futures", interval: "15m" },
  { coin: "ETH", market: "futures", interval: "15m" },
  { coin: "SOL", market: "futures", interval: "15m" },
  { coin: "XRP", market: "futures", interval: "15m" },
];

export function paneLimit(tier: string): number {
  return tier === "free" ? 2 : 4;
}

export function loadLayout(): { n: number; panes: Pane[] } {
  try {
    const j = JSON.parse(localStorage.getItem(KEY) || "null");
    if (j && Array.isArray(j.panes) && [1, 2, 4].includes(j.n)) {
      const panes = DEFAULT.map((d, i) => ({ ...d, ...(j.panes[i] ?? {}) }));
      return { n: j.n, panes };
    }
  } catch {
    /* ignore */
  }
  return { n: 2, panes: DEFAULT };
}

function saveLayout(n: number, panes: Pane[]) {
  try {
    localStorage.setItem(KEY, JSON.stringify({ n, panes }));
  } catch {
    /* ignore */
  }
}

const VIEW = "fr.chartsView";

/** #/charts is the big live chart with every zone; #/charts/multi is several small charts side by side. */
export default function Charts({ parts = [] }: { parts?: string[] }) {
  const multi = parts[0] === "multi" || (!parts[0] && (() => { try { return localStorage.getItem(VIEW) === "multi"; } catch { return false; } })());
  const choose = (v: "big" | "multi") => { try { localStorage.setItem(VIEW, v); } catch { /* ignore */ } location.hash = `#/charts/${v}`; };
  const tabs = (
    <div className="seg chartviews" role="group" aria-label="Chart view">
      <button className={multi ? "" : "on"} aria-pressed={!multi} onClick={() => choose("big")}>Big live chart</button>
      <button className={multi ? "on" : ""} aria-pressed={multi} onClick={() => choose("multi")}>Several charts</button>
    </div>
  );
  if (multi) return <MultiCharts tabs={tabs} />;
  return <Zones parts={parts.slice(1)} base="#/charts/big" head={<div className="pagehead"><div><h1>Charts</h1><p>Every zone on one big chart, with live buys, sells, longs and shorts.</p></div>{tabs}</div>} />;
}

function MultiCharts({ tabs }: { tabs: React.ReactNode }) {
  const billing = useBilling();
  const access = useAccess();
  const tier = billing && !billing.enabled ? "owner" : access?.tier ?? "free";
  const paid = tier !== "free";
  const freeCoins = billing?.free_coins?.length ? billing.free_coins : ["BTCUSDT", "ETHUSDT"];
  const max = paneLimit(tier);
  const [{ n, panes }, setLayout] = useState(loadLayout);
  const [active,select]=useState(0);
  const [tab,open]=useState("Charts");
  const [split,resize]=useState(50);
  const [sync,link]=useState(["cursor"]);
  const [bus]=useState<Link>(()=>({sync:[],listeners:new Set()}));
  bus.sync=sync;
  const shown = Math.min(n, max);

  const chosen=Math.min(active,shown-1);
  const apply=(l:Layout)=>{
    setLayout({n:l.n,panes:l.panes});saveLayout(l.n,l.panes);resize(l.split);link(l.sync);
  };
  useEffect(()=>{
    const key=(e:KeyboardEvent)=>{
      if(!e.altKey||e.ctrlKey||e.metaKey||e.target instanceof HTMLInputElement)return;
      const i=Number(e.key)-1;
      if(i>=0&&i<shown){e.preventDefault();select(i)}
    };
    window.addEventListener("keydown",key);
    return ()=>window.removeEventListener("keydown",key);
  },[shown]);
  const setN = (k: number) => {
    setLayout((l) => ({ ...l, n: k }));
    saveLayout(k, panes);
  };
  const setPane = (i: number, p: Partial<Pane>) => {
    const next = panes.map((x, j) => (j === i || (j<shown && Object.keys(p).every(k=>sync.includes(k))) ? { ...x, ...p } : x));
    setLayout({ n, panes: next });
    saveLayout(n, next);
  };

  return (
    <div className="page chartspage">
      <div className="pagehead">
        <div>
          <h1>Charts</h1>
          <p>Up to {max} charts on one screen, each with its own coin and timeframe. <a href="#/liquidations">Liquidation map</a> · <a href="#/alerts">Alerts</a> · <a href="#/">Every coin in the scanner</a></p>
        </div>
        {tabs}
      </div>
      <div className="toolbar wrap">
        <div className="seg">
          {[1, 2, 4].map((k) => (
            <button key={k} className={shown === k ? "on" : ""} onClick={() => (k > max ? setN(max) : setN(k))} disabled={k > max} title={k > max ? "4 charts are in Lite and Pro" : undefined}>
              {k === 1 ? "1 chart" : `${k} charts`}
            </button>
          ))}
        </div>
        {!paid && <span className="small muted">Free: 2 charts with {freeCoins.map((c) => c.replace(/USDT$/, "")).join(" and ")}. Lite and Pro: 4 charts, every coin.</span>}
        {!paid && <TrialOrPro small />}
      </div>
      <DeskControls layout={{n,panes,split,sync}} apply={apply} active={chosen} pick={coin=>setPane(chosen,{coin})}/>
      <div className="deskRow deskTabs" role="group" aria-label="Trading workspace">
        {["Charts","Liquidity","Strategy builder","Discovery","Performance"].map(t=><button key={t} aria-pressed={tab===t} onClick={()=>open(t)}>{t}</button>)}
        <a href={"#/alerts/"+panes[chosen].coin}>Create alert ↗</a>
        <a href={["#/practice/replay",panes[chosen].market,panes[chosen].coin+"USDT",panes[chosen].interval].join("/")}>Practice ↗</a>
        <a href={"#/charts/big/"+panes[chosen].coin}>Drawing tools ↗</a>
      </div>
      {tab!=="Charts"&&<DeskPanel key={[tab,chosen,panes[chosen].coin,panes[chosen].market,panes[chosen].interval].join("/")} tab={tab} pane={panes[chosen]} pick={coin=>{setPane(chosen,{coin});open("Charts")}}/>}
      <div className={`chartgrid n${shown} deskGrid`} style={{"--desk-split":split+"%"} as React.CSSProperties}>
        {panes.slice(0, shown).map((p, i) => (
          <ChartPane key={i} bus={bus} index={i} active={i===chosen} select={()=>select(i)} pane={p} onChange={(x) => setPane(i, x)} allowed={(s) => paid || freeCoins.includes(s)} tall={shown === 1} />
        ))}
      </div>
    </div>
  );
}

function ChartPane({ pane, onChange, allowed, tall,bus,index,active,select }: {bus:Link;index:number;active:boolean;select:()=>void; pane: Pane; onChange: (p: Partial<Pane>) => void; allowed: (sym: string) => boolean; tall: boolean }) {
  const [text, setText] = useState(pane.coin);
  const [replay, setReplay] = useState(false);
  useEffect(() => setText(pane.coin), [pane.coin]);
  const sym = normSymbol(pane.coin);
  const ok = !!sym && allowed(sym);
  const commit = () => {
    const s = normSymbol(text);
    if (s) onChange({ coin: s.replace(/USDT$/, "") });
    else setText(pane.coin);
  };
  return (
    <section className="card chartpane" data-selected={active} onPointerDown={select} onFocus={select}>
      <div className="panehead">
        <input className="coininput" value={text} onChange={(e) => setText(e.target.value)} onBlur={commit} onKeyDown={(e) => e.key === "Enter" && commit()} aria-label="Coin" />
        <select value={pane.market} onChange={(e) => onChange({ market: e.target.value as Market })} aria-label="Market">
          <option value="futures">Futures</option>
          <option value="spot">Spot</option>
        </select>
        {!replay && (
          <div className="seg small">
            {INTERVALS.map((k) => <button key={k} className={pane.interval === k ? "on" : ""} onClick={() => onChange({ interval: k })}>{k}</button>)}
          </div>
        )}
        {sym && <a className="small" href={`#/coin/${pane.market}/${sym}`}>Open</a>}
        {ok && !replay && <button className="small replaybtn" onClick={() => setReplay(true)} title="Bar replay: play past candles one by one and practise">⏪ Replay</button>}
      </div>
      {!sym ? <p className="muted pad">Type a coin, for example BTC.</p>
        : !ok ? <div className="panelock"><p className="muted">{sym.replace(/USDT$/, "")} charts are in Lite and Pro.</p><TrialOrPro small /></div>
        : replay ? <Replay market={pane.market} symbol={sym} interval={pane.interval} onExit={() => setReplay(false)} compact={!tall} />
        : <MiniChart index={index} bus={bus} key={pane.market+sym+pane.interval} market={pane.market} symbol={sym} interval={pane.interval} tall={tall} />}
    </section>
  );
}

type Row = number[]; // [t, o, h, l, c, v, b]

function MiniChart({ market, symbol, interval, tall,bus,index }: {bus:Link;index:number; market: Market; symbol: string; interval: string; tall: boolean }) {
  const box = useRef<HTMLDivElement>(null);
  const [layer] = useState(() => new ZoneLayer());
  const [err, setErr] = useState<string | null>(null);
  const [last, setLast] = useState<number | null>(null);
  const [chg, setChg] = useState<number | null>(null);
  const [venueName,changeVenue]=useState("");
  const [info,setInfo] = useState("Loading candles…");
  const [hover,inspect] = useState("");
  const current = useRef<IChartApi | null>(null);

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const chart: IChartApi = createChart(el, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "transparent" }, ...axisType, attributionLogo: false },
      localization: { priceFormatter: (p: number) => price(p) },
      grid: chartGrid,
      crosshair: { mode: 0, vertLine:{color:tok("text-3"),labelBackgroundColor:"#435063"}, horzLine:{color:tok("text-3"),labelBackgroundColor:"#435063"} },
      rightPriceScale: { borderColor: tok("hair"), scaleMargins: { top: 0.08, bottom: 0.22 } },
      timeScale: { borderColor: tok("hair"), timeVisible: true, secondsVisible: false, rightOffset: 3 },
    });
    const candles: ISeriesApi<"Candlestick"> = chart.addCandlestickSeries({ ...candleInk() });
    candles.attachPrimitive(layer as unknown as Parameters<typeof candles.attachPrimitive>[0]);
    const vol = chart.addHistogramSeries({ priceScaleId: "vol", priceFormat: { type: "volume" }, color: tokA("text", 0.18), lastValueVisible: false, priceLineVisible: false });
    chart.priceScale("vol").applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
    let stop = false;
    current.current = chart;
    let busy=false, source="", history:Row[]=[];
    let receiving=false;
    const send=(kind:string,t:number,end?:number)=>{
      if(!receiving&&bus.sync.includes(kind))bus.listeners.forEach(fn=>fn(index,kind,t,end));
    };
    const receive=(sender:number,kind:string,t:number,end?:number)=>{
      if(stop||sender===index||!history.length)return;
      receiving=true;
      try{
        if(kind==="cursor"){
          const row=history.find(b=>b[0]<=t&&t<b[0]+spacing[interval]);
          if(row){
            chart.setCrosshairPosition(row[4],row[0] as UTCTimestamp,candles);
            inspect(chartTime(row[0])+"   O "+price(row[1])+"   H "+price(row[2])+"   L "+price(row[3])+"   C "+price(row[4]));
          }else{chart.clearCrosshairPosition();inspect("")}
        }else if(end && end>t){
          const from=Math.max(t,history[0][0]),to=Math.min(end,history[history.length-1][0]);
          if(to-from>=spacing[interval])chart.timeScale().setVisibleRange({from:from as UTCTimestamp,to:to as UTCTimestamp});
        }
      }finally{receiving=false}
    };
    bus.listeners.add(receive);
    chart.timeScale().subscribeVisibleTimeRangeChange(range=>{
      if(range && el.matches(":hover"))send("time",Number(range.from),Number(range.to));
    });
    chart.subscribeCrosshairMove(ev=>{
      if(receiving)return;
      if(ev.sourceEvent)send("cursor",Number(ev.time)||0);
      const bar=ev.seriesData.get(candles);
      inspect(bar && "open" in bar ? [chartTime(Number(bar.time)), "O "+price(bar.open), "H "+price(bar.high), "L "+price(bar.low), "C "+price(bar.close)].join("   ") : "");
    });
    const load = async () => {
      if (busy || stop) return;
      busy=true;
      try {
        const step=spacing[interval] || 60;
        const prev=history[history.length-1];
        const full=!prev || Date.now()/1000-prev[0] >= step*9;
        const j = await apiGet<{ candles: Row[]; source?:string }>(`/api/klines/${market}/${symbol}?interval=${interval}&limit=${full ? 300 : 10}`);
        if (stop) return;
        const latest = cleanBars(j.candles ?? []);
        if (!latest.length) throw new Error("Empty candles");
        const venue=j.source || "unknown";
        const tail=latest[latest.length-1];
        if (prev && venue===source && tail[0]<prev[0]) throw new Error("Older snapshot");
        const reset=!prev || source!==venue;
        const combined=cleanBars([...(reset ? [] : history),...latest]);
        const rows=combined.slice(-300);
        const amended=!reset && latest.some(next=>{
          if(next[0]>=prev[0]) return false;
          const old=history.find(b=>b[0]===next[0]);
          return !old || next.some((v,i)=>v!==old[i]);
        });
        if (reset) inspect("");
        history=rows; source=venue;
        if(!reset && !amended && combined.length<=300) {
          for(const [t,o,h,l,c,v] of latest) {
            if(t<prev[0])continue;
            candles.update({time:t as UTCTimestamp,open:o,high:h,low:l,close:c});
            vol.update({time:t as UTCTimestamp,value:v,color:c>=o?tokA("up",0.36):tokA("down",0.36)});
          }
        } else {
        candles.setData(rows.map(([t,o,h,l,c])=>({time:t as UTCTimestamp,open:o,high:h,low:l,close:c})));
        vol.setData(rows.map(([t,o,,,c,v])=>({time:t as UTCTimestamp,value:v,color:c>=o?tokA("up",0.36):tokA("down",0.36)})));
        }
        if (reset) chart.timeScale().setVisibleLogicalRange({from:Math.max(0,rows.length-Math.max(26,Math.floor(el.clientWidth/9))),to:rows.length+3});
        setChg((tail[4]/rows[0][1]-1)*100);
        setLast(tail[4]);
        changeVenue(venue);
        setInfo(venue.toUpperCase()+" · "+rows.length+" bars · last open "+chartTime(tail[0]));
        setErr(Date.now()/1000-tail[0]>step+30?"Delayed candles":gaps(rows,step)?"History contains gaps":null);
      } catch (e) {
        if (stop) return;
        setErr(e instanceof ApiError && e.status === 402 ? "This coin is in Lite and Pro."
          : e instanceof ApiError && (e.status === 400 || e.status === 404) ? `No ${market} chart for ${symbol.replace(/USDT$/, "")} on this server.`
          : "Updates paused · retrying");
      } finally {busy=false;}
    };
    load();
    const iv = window.setInterval(load, interval === "1m" ? 5_000 : 15_000);
    return () => {
      stop = true;
      window.clearInterval(iv);
      bus.listeners.delete(receive);
      current.current=null;
      chart.remove();
    };
  }, [market, symbol, interval, layer,bus,index]);

  return (
    <div className="minichart">
      <div className="paneprice small row wrap" style={{ gap: 8 }}>
        <b>{symbol.replace(/USDT$/, "")}</b> {price(last)}
        {chg !== null && <span className={chg >= 0 ? "up" : "down"}> {chg >= 0 ? "+" : ""}{chg.toFixed(2)}% across loaded bars</span>}
        {err && <span className="warnline"> {err}</span>}
        <span className="grow" />
        <button className="small" onClick={()=>current.current?.timeScale().scrollToRealTime()}>Latest</button>
        <button className="small" onClick={()=>current.current?.timeScale().fitContent()}>Fit</button>

      </div>
      <div className="chartReadout">{hover || info}</div>
      <div ref={box} role="img" aria-label={symbol+" "+interval+" candle chart, "+info} style={{ height: tall ? 520 : 300, width: "100%" }} />
      <ZonePick layer={layer} symbol={symbol} tf={interval} market={market} paused={!!err||!["binance","live"].includes(venueName)}/>
    </div>
  );
}
