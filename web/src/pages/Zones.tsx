import { candleInk, axisType, chartGrid } from "../chartStyle";
import { useEffect, useMemo, useRef, useState } from "react";
import type { IChartApi, ISeriesApi, UTCTimestamp } from "lightweight-charts";
import { ApiError, apiGet } from "../api";
import { Paywall } from "../components/Billing";
import CoinIcon from "../components/CoinIcon";
import Footprint from "../components/Footprint";
import LevelMap from "../components/LevelMap";
import {zoneId,follow} from "../levelMap";
import ZoneTape from "../components/ZoneTape";
import ZonePositions from "../components/ZonePositions";
import ZoneLive, { zoneSays } from "../components/ZoneLive";
import { price, usd } from "../format";
import { tok, tokA } from "../theme";
import { ZoneLayer } from "../zoneLayer";
import { IndicatorMenu, Oscillators, useHistory, useIndicators } from "../components/Indicators";
import { bollinger, ema, ichimoku, sma, supertrend, vwap, type Bar, type Id, type Line } from "../indicators";
import { PaLayer } from "../paLayer";
import { heikin, loadDrawings, saveDrawings, timeAt, type Drawing, type Point, type Tool } from "../drawings";
import { picked, PICKS, useZoneFlow, zonesOf, type Levels, type Pick, type Win } from "../zones";

type Data = Levels & { symbol: string; candles: number[][]; live: number[] | null };
const COINS = ["BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "ADA", "SUI", "LINK", "AVAX"];
const TFS = ["5m", "15m", "1h", "4h", "1d"];
const WINS: [Win, string][] = [["1m", "Last minute"], ["5m", "5 minutes"], ["1h", "1 hour"]];
const KEY = "fr.zonePage";
type Kind = "candles" | "heikin" | "line" | "area";
const KINDS: [Kind, string][] = [["candles", "Candles"], ["heikin", "Heikin Ashi"], ["line", "Line"], ["area", "Area"]];
const stepOf = (tf: string) => (tf.endsWith("m") ? 60 : tf.endsWith("h") ? 3600 : 86400) * parseInt(tf, 10);

/** #/zones/BTC/15m: one big chart that shows the real buys and sells inside every zone, live. */
export default function Zones({ parts, base = "#/zones", head }: { parts: string[]; base?: string; head?: React.ReactNode }) {
  const coin = (parts[0] || "BTC").toUpperCase().replace(/USDT$/, "").replace(/[^A-Z0-9]/g, "") || "BTC";
  const tf = TFS.includes(parts[1]) ? parts[1] : "15m";
  const sym = `${coin}USDT`;
  const [saved] = useState(() => { try { return JSON.parse(localStorage.getItem(KEY) || "{}") as { pick?: Pick; win?: Win }; } catch { return {}; } });
  const [pick, setPick] = useState<Pick>(PICKS.some(([k]) => k === saved.pick) ? saved.pick! : "all");
  const [win, setWin] = useState<Win>(WINS.some(([k]) => k === saved.win) ? saved.win! : "5m");
  const [q, setQ] = useState("");
  const [r, setR] = useState<{ k: string; d: Data } | null>(null);
  const [err, setErr] = useState("");
  const [locked, setLocked] = useState(false);
  const key = `${sym}|${tf}`;
  useEffect(() => { try { localStorage.setItem(KEY, JSON.stringify({ pick, win })); } catch { /* ignore */ } }, [pick, win]);
  useEffect(() => {
    let gone = false;
    setErr(""); setLocked(false);
    const load = () => { if (document.visibilityState === "hidden") return; apiGet<Data>(`/api/learn/${sym}?tf=${tf}`).then((d) => { if (!gone) { setR({ k: key, d }); setErr(""); } })
      .catch((e: unknown) => { if (gone) return; if (e instanceof ApiError && e.status === 402) setLocked(true); else setErr(e instanceof ApiError && e.status === 404 ? `${coin} was not found on Binance.` : "The chart can't load right now. Trying again."); }); };
    load();
    const iv = window.setInterval(load, 8000);
    document.addEventListener("visibilitychange", load); // fresh candles as soon as the tab is seen again
    return () => { gone = true; window.clearInterval(iv); document.removeEventListener("visibilitychange", load); };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  const d = r?.k === key ? r.d : null;
  const last = d ? d.live ?? d.candles[d.candles.length - 1] : null;
  const sig = d ? JSON.stringify([d.support, d.resistance, d.zones, d.gaps, d.blocks, d.candles[d.candles.length-1]?.[0],d.atr,d.limited]) : "";
  const zones = useMemo(() => (d && last ? zonesOf(d, last[4], picked(pick)) : []), [sig, pick, key]); // eslint-disable-line react-hooks/exhaustive-deps
  const flow = useZoneFlow(sym, zones, 1000);
  const px = flow.d?.price ?? last?.[4] ?? 0;
  const go = (c: string, t = tf) => { location.hash = `${base}/${c}/${t}`; };
  const needs = !!d?.limited && pick !== "all" && pick !== "levels";
  const paid = !!d && !d.limited;
  const ind = useIndicators(paid);
  const history = useHistory(sym, tf);

  return (
    <div className="page zonespage">
      {head ?? <div className="pagehead"><div><h1>Live Zones</h1><p>Real buys and sells inside every zone, right now. Pick the zones you trade.</p></div></div>}
      <div className="toolbar wrap">
        <div className="seg">{COINS.map((c) => <button key={c} className={c === coin ? "on" : ""} onClick={() => go(c)}>{c}</button>)}</div>
        <form onSubmit={(e) => { e.preventDefault(); const c = q.trim().toUpperCase().replace(/USDT$/, ""); if (/^[A-Z0-9]{1,15}$/.test(c)) { go(c); setQ(""); } }}>
          <input className="search" placeholder="Any coin, e.g. PEPE" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Coin" /></form>
      </div>
      {locked ? <div style={{ maxWidth: 640 }}><Paywall feature="learn" title={`Live Zones on ${coin} and every coin`} /></div> : (
        <>
          <ChartCard coin={coin} tf={tf} onTf={(t) => go(coin, t)} px={px} day={d && last ? last : null} ind={ind} paid={paid}>
            {(view) => (d ? <BigChart key={key} id={key} sym={sym} d={d} px={flow.d ? px : 0} flow={flow} win={win} setWin={setWin} on={ind.on} history={history} tf={tf} {...view} /> : !err && <div className="skel" style={{ height: "60vh" }} />)}
          </ChartCard>
          {err && <p className="small warnline">{err}</p>}
          <section className="card zbig">
            <div className="zpicks" role="group" aria-label="Which zones">
              {PICKS.map(([k, l]) => <button key={k} className={pick === k ? "on" : ""} aria-pressed={pick === k} onClick={() => setPick(k)}>{l}</button>)}
            </div>
            <div className="seg" role="group" aria-label="Count trades from" style={{ justifySelf: "start" }}>{WINS.map(([k, l]) => <button key={k} className={win === k ? "on" : ""} aria-pressed={win === k} onClick={() => setWin(k)}>{l}</button>)}</div>
            <Now flow={flow} win={win} />
            {flow.err === "none" && <p className="small warnline">{coin} is not among the busiest coins this server follows live, so there are no live trades to count. The chart and its zones still work.</p>}
            {needs && <p className="small">These zones come with the free trial, Lite and Pro. <a href="#/pricing">See plans</a></p>}
            {flow.d?.positions === "locked" && <p className="small">Longs and shorts in each zone come with Pro and the free trial. <a href="#/pricing">See plans</a></p>}
            {flow.d?.positions === "none" && <p className="small muted">Longs and shorts are not available for this coin right now.</p>}
            {d && !needs && zones.length === 0 && <p className="small muted">No open {PICKS.find(([k]) => k === pick)?.[1].toLowerCase()} on this time frame right now. Try another time frame.</p>}
            {d?.limited && <p className="small muted" style={{ margin: 0 }}>Free: support and resistance on BTC and ETH. Demand, supply, order blocks, gaps and every coin: free trial, Lite and Pro. <a href="#/pricing">See plans</a></p>}
          </section>
          <Footprint symbol={sym} flow={flow} win={win} />
          <ZoneLive d={flow.d} zones={flow.zones} title="Every zone in detail" />
        </>
      )}
      <p className="small muted disclaimer">Live trades from Binance spot and futures. A buy is a trade where the buyer took the price, a sell is one where the seller did. Every trade has both sides, and one person can make many trades. Longs and shorts are estimated from how the number of open futures contracts changes. Not financial advice.</p>
    </div>
  );
}

type View = { kind: Kind; tool: Tool; drawings: Drawing[]; addDrawing: (d: Drawing) => void; reset: number };

/** The chart and its top bar: time frame, chart type, indicators, drawing and full screen. */
function ChartCard({ coin, tf, onTf, px, day, ind, paid, children }: { coin: string; tf: string; onTf: (t: string) => void; px: number; day: number[] | null; ind: ReturnType<typeof useIndicators>; paid: boolean; children: (v: View) => React.ReactNode }) {
  const sym = `${coin}USDT`;
  const [kind, setKind] = useState<Kind>(() => { try { const k = localStorage.getItem("fr.chartKind") as Kind; return KINDS.some(([x]) => x === k) ? k : "candles"; } catch { return "candles"; } });
  const [tool, setTool] = useState<Tool>("");
  const [floating,floatTools]=useState(false);
  const [full, setFull] = useState(false);
  const [reset, setReset] = useState(0);
  const [mine, setMine] = useState<{ sym: string; list: Drawing[] }>(() => ({ sym, list: loadDrawings(sym) }));
  const drawings = mine.sym === sym ? mine.list : loadDrawings(sym);
  const keep = (list: Drawing[]) => { setMine({ sym, list }); saveDrawings(sym, list); };
  useEffect(() => { try { localStorage.setItem("fr.chartKind", kind); } catch { /* ignore */ } }, [kind]);
  useEffect(() => {
    if (!full) return;
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setFull(false); };
    document.addEventListener("keydown", esc);
    document.body.classList.add("chartfull-open");
    return () => { document.removeEventListener("keydown", esc); document.body.classList.remove("chartfull-open"); };
  }, [full]);
  return (
    <section className={`card zbig chartcard ${full ? "full" : ""}`}>
      <div className="row wrap" style={{ gap: 10 }}><CoinIcon base={coin} size={28} /><b className="zsym">{coin}/USDT</b><b className="num zpx">{px ? price(px) : ""}</b>{day && <span className="small muted">{tf} chart</span>}</div>
      <div className="chartbar">
        <div className="seg" role="group" aria-label="Time frame">{TFS.map((t) => <button key={t} className={t === tf ? "on" : ""} aria-pressed={t === tf} onClick={() => onTf(t)}>{t}</button>)}</div>
        <a className="small" href={`#/practice/replay/futures/${coin}USDT/${tf}`}>Replay & practice ↗</a>
        <select value={kind} onChange={(e) => setKind(e.target.value as Kind)} aria-label="Chart type">{KINDS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
        <IndicatorMenu on={ind.on} toggle={ind.toggle} paid={paid} />
        <button aria-pressed={floating} onClick={()=>floatTools(!floating)}>{floating?"Dock tools":"Float tools"}</button>
        <div className="drawDock" role="group" aria-label="Drawing tools" style={{...(floating?{position:"fixed" as const,left:"50%",transform:"translateX(-50%)",bottom:"calc(86px + env(safe-area-inset-bottom))",width:"max-content",maxWidth:"92vw",zIndex:96}:{}),display:"flex",gap:4,flexWrap:"wrap",padding:4,background:"var(--surface)",border:"1px solid var(--hair)",borderRadius:10,boxShadow:"0 6px 18px #0003"}}>
        {floating&&<button aria-label="Return tools to chart header" onClick={()=>floatTools(false)}>Dock</button>}
        <button className={tool === "level" ? "on" : ""} aria-pressed={tool === "level"} onClick={() => setTool(tool === "level" ? "" : "level")}>Price line</button>
        <button className={tool === "line" ? "on" : ""} aria-pressed={tool === "line"} onClick={() => setTool(tool === "line" ? "" : "line")}>Trend line</button>
        {drawings.length > 0 && <><button onClick={() => keep(drawings.slice(0, -1))}>Undo line</button><button onClick={() => keep([])}>Clear lines</button></>}
        </div>
        <button onClick={() => setReset((n) => n + 1)}>Latest</button>
        <button aria-pressed={full} onClick={() => setFull(!full)}>{full ? "Close full screen" : "Full screen"}</button>
      </div>
      {tool && <p className="small" style={{ margin: 0 }} role="status">{tool === "level" ? "Tap the chart to put a price line there." : "Tap the chart where the line starts, then where it ends."}</p>}
      {children({ kind, tool, drawings, reset, addDrawing: (d) => { keep([...drawings, d]); setTool(""); } })}
    </section>
  );
}

/** The headline: the zone the price is in, or the next one above and below. */
function Now({ flow, win }: { flow: ReturnType<typeof useZoneFlow>; win: Win }) {
  const { d, zones } = flow;
  if (!d) return <div className="znow"><p className="muted">Waiting for live trades.</p></div>;
  const at = zones.map((z, i) => ({ z, f: d.zones[i] })).filter((x) => x.f), inn = at.find((x) => x.f.inside);
  if (inn) {
    const s = inn.f.win[win], all = s.buy + s.sell;
    return (
      <div className={`znow in ${inn.z.kind}`}>
        <p><b>Price is inside: {inn.z.label}</b> <span className="muted num">{price(inn.z.lo)} to {price(inn.z.hi)}</span></p>
        <div className="znowgrid">
          <span className="up"><b className="num">{s.buys === null ? usd(s.buy) : s.buys.toLocaleString("en-US")}</b><small>{s.buys === null ? "bought" : `buys, ${usd(s.buy)}`}</small></span>
          <span className="down"><b className="num">{s.sells === null ? usd(s.sell) : s.sells.toLocaleString("en-US")}</b><small>{s.sells === null ? "sold" : `sells, ${usd(s.sell)}`}</small></span>
          <span><b>{zoneSays(inn.f, win)}</b><small>{usd(all)} in total</small></span>
        </div>
        <ZonePositions p={inn.f.pos?.[win]} big />
        {all > 0 && <div className="zbar big" aria-hidden="true"><i style={{ flexGrow: (s.buy / all) * 100 }} /><i style={{ flexGrow: (s.sell / all) * 100 }} /></div>}
      </div>
    );
  }
  const up = at.filter((x) => x.z.lo > d.price).sort((a, b) => a.z.lo - b.z.lo)[0], dn = at.filter((x) => x.z.hi < d.price).sort((a, b) => b.z.hi - a.z.hi)[0];
  return (
    <div className="znow">
      <p><b>The price is between zones.</b></p>
      <p className="muted">{up && <>Next above: <b className="plain">{up.z.label}</b> at {price(up.z.lo)} (+{((up.z.lo / d.price - 1) * 100).toFixed(2)}%). </>}{dn && <>Next below: <b className="plain">{dn.z.label}</b> at {price(dn.z.hi)} ({((dn.z.hi / d.price - 1) * 100).toFixed(2)}%).</>}</p>
    </div>
  );
}

function BigChart({ id, sym, d, px, flow, win, setWin, on, history, tf, kind, tool, drawings, addDrawing, reset }: { id: string; sym: string; d: Data; px: number; flow: ReturnType<typeof useZoneFlow>; win: Win; setWin:(w:Win)=>void; on: Set<Id>; history: Bar[]; tf: string } & View) {
  const [pa] = useState(() => new PaLayer());
  const [chart, setChart] = useState<IChartApi | null>(null);
  const lines = useRef<ISeriesApi<"Line">[]>([]);
  // the chart's candles (seconds), and a longer history ending with the same newest candle for slow averages
  const shownRows = d.live ? [...d.candles, d.live] : d.candles;
  const own: Bar[] = shownRows.map((r) => ({ t: r[0] / 1000, o: r[1], h: r[2], l: r[3], c: r[4], v: r[6] ?? 0, b: r.length > 7 && r[7] >= 0 ? r[7] : undefined }));
  const older = history.filter((x) => own.length && x.t < own[0].t);
  const long = [...older, ...own];
  const step = stepOf(tf);
  const stamp = `${id}|${long.length}|${own[own.length - 1]?.t}|${own[own.length - 1]?.c}`;
  const onKey = [...on].sort().join();
  const oscBars = useMemo(() => long, [stamp]); // eslint-disable-line react-hooks/exhaustive-deps
  const box = useRef<HTMLDivElement>(null);
  const [pin,select]=useState("");
  const [layer] = useState(() => new ZoneLayer(true));
  const api = useRef<{ ch: IChartApi; s: ISeriesApi<"Candlestick">; all: ISeriesApi<"Histogram">; bought: ISeriesApi<"Histogram">; flat: ISeriesApi<"Area"> | null } | null>(null);
  const [hover, setHover] = useState<number | null>(null); // time of the candle under the pointer
  const newest = useRef<{ raw: Bar; before: Bar | null } | null>(null);
  const click = useRef<(x: number, y: number) => void>(() => {});
  const pending = useRef<Point | null>(null);
  const down = useRef<{ x: number; y: number } | null>(null); // our own taps: the chart library loses a second tap made quickly
  const shown = useRef("");
  const [ready, setReady] = useState(false);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    let gone = false;
    import("lightweight-charts").then((lc) => {
      if (gone) return;
      const ch = lc.createChart(el, { autoSize: true, layout: { background: { type: lc.ColorType.Solid, color: "transparent" }, ...axisType, attributionLogo: false },
        grid: chartGrid, crosshair: { mode: 0, vertLine:{color:tok("text-3"),labelBackgroundColor:"#435063"}, horzLine:{color:tok("text-3"),labelBackgroundColor:"#435063"} }, // the crosshair follows the pointer freely
         rightPriceScale: { borderColor: tok("hair"), scaleMargins: { top: 0.06, bottom: 0.18 }, minimumWidth: el.clientWidth < 560 ? 58 : 84 },
        timeScale: { borderColor: tok("hair"), timeVisible: true, rightOffset: el.clientWidth < 560 ? 3 : 12, minBarSpacing: 2 }, localization: { priceFormatter: (p: number) => price(p) } });
      const s = ch.addCandlestickSeries({ ...candleInk() });
      const hist = () => ch.addHistogramSeries({ priceScaleId: "vol", priceFormat: { type: "volume" }, lastValueVisible: false, priceLineVisible: false });
      const all = hist(), bought = hist();
      ch.priceScale("vol").applyOptions({ scaleMargins: { top: 0.87, bottom: 0 } });
      s.attachPrimitive(layer as unknown as Parameters<typeof s.attachPrimitive>[0]);
      s.attachPrimitive(pa as unknown as Parameters<typeof s.attachPrimitive>[0]);
      api.current = { ch, s, all, bought, flat: null };
      ch.subscribeCrosshairMove?.((e) => setHover(typeof e.time === "number" ? e.time : null));
      setChart(ch);
      shown.current = "";
      setReady(true);
    });
    return () => { gone = true; lines.current = []; setChart(null); api.current?.ch.remove(); api.current = null; };
  }, [layer, pa]);
  // the candles: a long history first, then the newest ones
  useEffect(() => {
    const a = api.current;
    if (!a || !long.length) return;
    const T = (x: Bar) => x.t as UTCTimestamp, shape = kind === "heikin" ? heikin(long) : long, flat = kind === "line" || kind === "area";
    const hidden = "rgba(0,0,0,0)";
    a.s.applyOptions({ upColor: flat ? hidden : tok("candle-up"), downColor: flat ? hidden : tok("candle-down"), wickUpColor: flat ? hidden : tok("wick-up"), wickDownColor: flat ? hidden : tok("wick-down") });
    a.s.setData(shape.map((x) => ({ time: T(x), open: x.o, high: x.h, low: x.l, close: x.c })));
    if (flat && !a.flat) a.flat = a.ch.addAreaSeries({ lineColor: tok("accent"), lineWidth: 2, bottomColor: hidden, priceLineVisible: false, lastValueVisible: false });
    if (a.flat) {
      a.flat.applyOptions({ topColor: kind === "area" ? tokA("accent", 0.28) : hidden });
      a.flat.setData(flat ? long.map((x) => ({ time: T(x), value: x.c })) : []);
    }
    a.all.setData(long.map((x) => ({ time: T(x), value: x.v, color: x.b !== undefined ? tokA("down", 0.45) : tokA("text", 0.25) })));
    a.bought.setData(long.filter((x) => x.b !== undefined).map((x) => ({ time: T(x), value: x.b!, color: tokA("up", 0.7) })));
    newest.current = { raw: { ...long[long.length - 1] }, before: shape.length > 1 ? shape[shape.length - 2] : null };
  }, [stamp, kind, ready]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { // a new coin or time frame, or "Latest": the newest candles, big enough to read
    const a = api.current;
    if (!a || !long.length) return;
    const view = `${id}|${reset}`;
    if (shown.current === view) return;
    shown.current = view;
    const wide = (box.current?.clientWidth ?? 900) >= 560, boxes = on.has("labels");
    a.s.priceScale().applyOptions({ autoScale: true });
    a.ch.timeScale().setVisibleLogicalRange({ from: long.length - (wide ? 120 : 55), to: long.length + (wide ? (boxes ? 52 : 12) : 3) });
  }, [id, reset, long.length, ready]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { // the last candle moves with every price
    const a = api.current, n = newest.current;
    if (!a || !n || !px) return;
    const r = n.raw;
    r.c = px; r.h = Math.max(r.h, px); r.l = Math.min(r.l, px);
    const x = kind === "heikin" && n.before ? heikin([n.before, r])[1] : r;
    const o = kind === "heikin" && n.before ? (n.before.o + n.before.c) / 2 : x.o;
    a.s.update({ time: r.t as UTCTimestamp, open: o, high: Math.max(x.h, o), low: Math.min(x.l, o), close: x.c });
    if (kind === "line" || kind === "area") a.flat?.update({ time: r.t as UTCTimestamp, value: px });
  }, [px, ready, d, kind]);
  click.current = (x, y) => {
    const a = api.current;
    if (!a || !tool) return;
    const p = a.s.coordinateToPrice(y), i = a.ch.timeScale().coordinateToLogical(x);
    if (p === null || i === null) return;
    if (tool === "level") { addDrawing({ kind: "level", p }); return; }
    const point = { t: timeAt(long.map((c) => c.t), i, step), p };
    if (!pending.current) { pending.current = point; pa.draws(drawings, point, step); return; }
    const from = pending.current;
    pending.current = null;
    addDrawing({ kind: "line", a: from, b: point });
  };
  useEffect(() => { pending.current = null; }, [tool, sym]);
  useEffect(() => { pa.draws(drawings, pending.current, step); }, [pa, drawings, step, ready, tool]);
  useEffect(() => { // indicators drawn on the price chart
    const a = api.current;
    if (!a) return;
    lines.current.forEach((s) => a.ch.removeSeries(s));
    lines.current = [];
    const at = 0;
    const add = (v: Line, color: string, width: 1 | 2 = 2) => {
      const data = v.slice(at).flatMap((value, i) => {
        const time = (long[at + i]?.t ?? long[long.length - 1].t + step * (at + i - long.length + 1)) as UTCTimestamp; // the cloud goes ahead of the price
        return [value === null ? { time } : { time, value }];
      });
      const s = a.ch.addLineSeries({ color, lineWidth: width, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false, autoscaleInfoProvider: () => null });
      s.setData(data);
      lines.current.push(s);
    };
    const c = long.map((x) => x.c);
    let cloud: { a: Line; b: Line } | null = null;
    if (long.length) {
      if (on.has("ema")) { add(ema(c, 20), tok("accent")); add(ema(c, 50), tok("warn")); add(ema(c, 200), tok("liq")); }
      if (on.has("sma")) { add(sma(c, 50), tokA("accent", 0.6), 1); add(sma(c, 200), tokA("liq", 0.6), 1); }
      if (on.has("vwap") && tf !== "1d" && tf !== "4h") add(vwap(long), tok("text"), 1);
      if (on.has("bollinger")) { const b = bollinger(c); add(b.up, tokA("accent", 0.7), 1); add(b.mid, tokA("text", 0.4), 1); add(b.low, tokA("accent", 0.7), 1); }
      if (on.has("supertrend")) { const s = supertrend(long); add(s.up, tok("up")); add(s.down, tok("down")); }
      if (on.has("ichimoku")) { const i = ichimoku(long); add(i.tenkan, tok("accent"), 1); add(i.kijun, tok("down"), 1); add(i.spanA, tokA("up", 0.7), 1); add(i.spanB, tokA("down", 0.7), 1); cloud = { a: i.spanA.slice(at), b: i.spanB.slice(at) }; }
    }
    a.all.applyOptions({ visible: on.has("volume") });
    a.bought.applyOptions({ visible: on.has("volume") });
    layer.labels = on.has("labels");
    pa.set(long, on, cloud);
  }, [stamp, onKey, ready]); // eslint-disable-line react-hooks/exhaustive-deps
  const pinned=flow.zones.findIndex(z=>zoneId(z)===pin);
  const focus=pinned>=0?pinned:flow.d&&flow.zones.length?follow(flow.zones,flow.d):-1;
  useEffect(() => { layer.set(flow.zones, flow.d, win,focus); }, [layer, flow.zones, flow.d, win, ready,focus]);
  return (
    <div className="zstack">
      <ZoneTape pin={pin} select={select} key={id} data={flow.d} zones={flow.zones} win={win} change={setWin}/>
      <div className="zwrap">
        <Legend bars={long} at={hover} />
        <div ref={box} className={`zchart ${tool ? "drawing" : ""}`} role="img"
          onPointerDown={(e) => { down.current = { x: e.clientX, y: e.clientY }; }}
          onPointerUp={(e) => {
            const at = down.current, r = e.currentTarget.getBoundingClientRect();
            if (at && Math.abs(e.clientX - at.x) + Math.abs(e.clientY - at.y) < 10) click.current(e.clientX - r.left, e.clientY - r.top); // a drag moves the chart
          }} aria-label="Candle chart with zones, price action and indicators" />
      </div>
      <Oscillators chart={chart} bars={oscBars} from={long[0]?.t ?? 0} on={on} />
      <LevelMap key={id} data={flow.d} zones={flow.zones} win={win} pin={pin} select={select}/>
    </div>
  );
}

/** Open, high, low and close of the candle under the pointer (or the newest one), like a trading terminal. */
function Legend({ bars, at }: { bars: Bar[]; at: number | null }) {
  const x = (at === null ? undefined : bars.find((b) => b.t === at)) ?? bars[bars.length - 1];
  if (!x) return null;
  const change = x.o ? (x.c / x.o - 1) * 100 : 0, cls = x.c >= x.o ? "up" : "down";
  return (
    <div className="zlegend num" aria-hidden="true">
      <span>Open <b className={cls}>{price(x.o)}</b></span><span>High <b className={cls}>{price(x.h)}</b></span>
      <span>Low <b className={cls}>{price(x.l)}</b></span><span>Close <b className={cls}>{price(x.c)}</b></span>
      <span className={cls}>{change >= 0 ? "+" : ""}{change.toFixed(2)}%</span>
      {x.v > 0 && <span className="vol">Volume <b>{usd(x.v)}</b></span>}
    </div>
  );
}
