import { candleInk, axisType, chartGrid } from "../chartStyle";
import { useEffect, useMemo, useRef, useState } from "react";
import type { IChartApi, ISeriesApi, SeriesMarker, Time } from "lightweight-charts";
import { ApiError, apiGet } from "../api";
import { Paywall, trialAdj, trialLength, useBilling } from "../components/Billing";
import CoinIcon from "../components/CoinIcon";
import { tok, tokA } from "../theme";
import { price as fmtPrice, usd } from "../format";
import ZoneLive from "../components/ZoneLive";
import { useZoneFlow, zonesOf, type ZoneAnswer, type ZoneDef } from "../zones";
import { LessonPath, LessonPlayer } from "../learn/Lessons";
import Practice from "../learn/Practice";

type Row = number[]; // [t ms, o, h, l, c, vol, quote vol]
interface Pat { t: number; key: string; name: string; side: "bull" | "bear" | "neutral"; price: number }
interface Zone { kind: string; lo: number; hi: number; t: number }
interface Band { lo: number; hi: number; score: number; stops: number; liq_long: number; liq_short: number; volume: number; vol_usd?: number }
interface Top { lo: number; hi: number; score: number; where: "above" | "below"; why: string; vol_usd?: number }
interface Rec { cases: number; right: number; avg_move: number }
interface Data {
  symbol: string; tf: string; candles: Row[]; live: Row | null; patterns: Pat[]; record: Record<string, Rec>;
  support: number[]; resistance: number[]; zones: Zone[]; gaps: Zone[]; blocks: Zone[]; atr: number;
  liquidity: { bands: Band[]; top: Top[]; price?: number };
  info: { patterns: Record<string, { name: string; side: string; meaning: string }>; structs: Record<string, { name: string; meaning: string }> };
  limited?: boolean; // no plan: candle patterns and support / resistance only
  ind?: Ind | null;
}
interface Cross { dir: "up" | "down"; ago: number }
interface Ind {
  ema20: (number | null)[]; ema50: (number | null)[]; sma200: (number | null)[]; rsi: (number | null)[];
  now: { rsi: number | null; price: number; ema20: number | null; ema50: number | null; sma200: number | null; ema_cross: Cross | null; big_cross: Cross | null };
}
const PAID: Layer[] = ["zones", "blocks", "gaps", "liquidity", "averages", "rsi"];

const TFS: [string, string][] = [["5m", "5 min"], ["15m", "15 min"], ["1h", "1 hour"], ["4h", "4 hours"], ["1d", "1 day"]];
const COINS = ["BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "ADA", "SUI"];
type Layer = "patterns" | "levels" | "volume" | "zones" | "blocks" | "gaps" | "liquidity" | "averages" | "rsi";
const LAYERS: [Layer, string][] = [["patterns", "Candle patterns"], ["levels", "Support & resistance"], ["volume", "Volume"], ["zones", "Demand & supply"], ["blocks", "Order blocks"], ["gaps", "Gaps"], ["liquidity", "Liquidity"], ["averages", "EMA & SMA"], ["rsi", "RSI"]];

const TF_WORD: Record<string, string> = { "5m": "5-minute", "15m": "15-minute", "1h": "1-hour", "4h": "4-hour", "1d": "daily" };
const price = (p: number) => fmtPrice(p);
const pct = (x: number) => `${x >= 0 ? "+" : ""}${(x * 100).toFixed(2)}%`;

type Tab = "lessons" | "practice" | "chart" | "words";
/** #/learn = lessons, /practice, /words, /lesson/<id>, and /BTC/1h/<layer> = the live chart (old links keep working). */
export function learnTab(parts: string[]): Tab {
  const a = (parts[0] || "").toLowerCase();
  return a === "" || a === "lesson" ? "lessons" : a === "practice" ? "practice" : a === "words" ? "words" : "chart";
}

export default function Learn({ parts }: { parts: string[] }) {
  const tab = learnTab(parts);
  const TABS: [Tab, string, string][] = [["lessons", "#/learn", "Lessons"], ["practice", "#/learn/practice", "Practice"],
    ["chart", "#/learn/BTC/1h", "Live chart"], ["words", "#/learn/words", "Dictionary"]];
  return (
    <div className={`page learn ${parts[0] === "lesson" ? "learn-play" : ""}`}>
      <div className="pagehead">
        <div>
          <h1>{"Chart school"}</h1>
          <p>{"Learn to read a chart, one easy step at a time. Then practice on real charts."}</p>
        </div>
      </div>
      <nav className="seg learntabs" aria-label={"Chart school"}>
        {TABS.map(([k, href, label]) => <a key={k} href={href} className={k === tab ? "on" : ""} aria-current={k === tab ? "page" : undefined}>{label}</a>)}
      </nav>
      {tab === "lessons" && ((parts[0] || "").toLowerCase() === "lesson" ? <LessonPlayer id={parts[1] || ""} /> : <LessonPath />)}
      {tab === "practice" && <><a href="#/practice">Open replay, strategy tests and live practice ↗</a><Practice /></>}
      {tab === "chart" && <ChartView parts={parts} />}
      {tab === "words" && <Words />}
      <p className="small muted disclaimer">{"For learning. A pattern or level is a hint, never a sure thing. Not financial advice."}</p>
    </div>
  );
}

/** Which layers to switch on: one named in the link (from a lesson), everything, or the two a beginner needs first. */
export function startLayers(focus: string | undefined): Record<Layer, boolean> {
  const all = focus === "all";
  const on = (k: Layer) => all || (LAYERS.some(([x]) => x === focus) ? k === focus : k === "patterns" || k === "levels") || k === "volume";
  return Object.fromEntries(LAYERS.map(([k]) => [k, on(k)])) as Record<Layer, boolean>;
}

/** The pattern library and the glossary, with each pattern's real record on Bitcoin. */
function Words() {
  const [d, setD] = useState<Data | null>(null);
  useEffect(() => {
    let gone = false;
    apiGet<Data>("/api/learn/BTCUSDT?tf=1h").then((x) => { if (!gone) setD(x); }).catch(() => undefined);
    return () => { gone = true; };
  }, []);
  return <><Concepts />{d ? <Library d={d} coin="BTC" /> : <div className="skel" style={{ height: 300, marginTop: 28 }} />}</>;
}

/** A live chart that names and explains everything on it, for people learning to read charts. */
function ChartView({ parts }: { parts: string[] }) {
  const billing = useBilling();
  const trial = billing?.trial_days ?? 0;
  const coin = (parts[0] || "BTC").toUpperCase().replace(/USDT$/, "");
  const tf = TFS.some(([k]) => k === parts[1]) ? parts[1] : "1h";
  const [d, setD] = useState<Data | null>(null);
  const [err, setErr] = useState<"" | "locked" | string>("");
  const [layers, setLayers] = useState<Record<Layer, boolean>>(() => startLayers(parts[2]));
  useEffect(() => { if (parts[2]) setLayers(startLayers(parts[2])); }, [parts[2]]); // eslint-disable-line react-hooks/exhaustive-deps
  const [sel, setSel] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [upsell, setUpsell] = useState(false);
  const limited = !!d?.limited;
  const go = (c: string, t: string) => { location.hash = `#/learn/${c}/${t}`; };

  useEffect(() => {
    let gone = false;
    setD(null); setErr(""); setSel(null);
    const load = () => apiGet<Data>(`/api/learn/${coin}USDT?tf=${tf}`)
      .then((x) => { if (!gone) { setD(x); setErr(""); } })
      .catch((e: unknown) => { if (!gone) setErr(e instanceof ApiError && e.status === 402 ? "locked" : e instanceof Error ? e.message : "Could not load"); });
    load();
    const iv = window.setInterval(load, tf === "5m" || tf === "15m" ? 5000 : 10000);
    return () => { gone = true; window.clearInterval(iv); };
  }, [coin, tf]);

  const last = d ? (d.live ?? d.candles[d.candles.length - 1]) : null;
  const px = last ? last[4] : 0;
  const zdefs = useMemo(() => (d && px ? zonesOf(d, px, layers) : []), [d?.support.join(), d?.resistance.join(), d?.zones.length, d?.gaps.length, d?.blocks?.map((b) => b.lo).join(), d?.symbol, d?.tf, layers.levels, layers.zones, layers.gaps, layers.blocks]); // eslint-disable-line react-hooks/exhaustive-deps
  const flow = useZoneFlow(`${coin}USDT`, zdefs);
  const latest = d?.patterns.slice(-6).reverse() ?? [];
  const selPat = sel?.startsWith("p:") ? d?.patterns.find((p) => `p:${p.t}` === sel) : undefined;

  return (
    <>
      <div className="toolbar learnbar">
        <div className="seg">
          {COINS.map((c) => <button key={c} className={c === coin ? "on" : ""} onClick={() => go(c, tf)}>{c}</button>)}
        </div>
        <form onSubmit={(e) => { e.preventDefault(); const c = q.trim().toUpperCase().replace(/USDT$/, ""); if (/^[A-Z0-9]{2,15}$/.test(c)) go(c, tf); }}>
          <input className="search" placeholder="Any coin, e.g. PEPE" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Coin" />
        </form>
        <div className="seg">
          <a className="small" href={`#/practice/replay/futures/${coin}USDT/${tf}`}>Replay & practice ↗</a>
          {TFS.map(([k, label]) => <button key={k} className={k === tf ? "on" : ""} onClick={() => go(coin, k)} title={label}>{k}</button>)}
        </div>
      </div>
      <div className="learnlayers">
        {LAYERS.map(([k, label]) => {
          const locked = limited && PAID.includes(k);
          return (
            <button key={k} className={`chip lay-${k} ${layers[k] && !locked ? "on" : ""} ${locked ? "locked" : ""}`} aria-pressed={layers[k] && !locked}
              onClick={() => (locked ? setUpsell(true) : setLayers({ ...layers, [k]: !layers[k] }))} title={locked ? "Included in the free trial, Lite and Pro" : undefined}>
              {locked ? <Lock /> : <i />}{label}
            </button>
          );
        })}
      </div>
      {limited && (upsell ? (
        <div style={{ maxWidth: 640, margin: "0 0 16px" }}><Paywall feature="learn" title="Demand & supply, gaps, liquidity finder, EMA, SMA and RSI" compact /></div>
      ) : (
        <p className="small muted learnfree">{<>Free: candle patterns and support / resistance on BTC and ETH. <button className="linkish" onClick={() => setUpsell(true)}>Unlock the rest and every coin</button> with {trial > 0 ? `the ${trialAdj(trial)} free trial or Lite` : "Lite"}.</>}</p>
      ))}

      {err === "locked" ? (
        <div style={{ maxWidth: 640, margin: "24px auto" }}><Paywall feature="learn" title={`Chart school on ${coin} and every coin`} /></div>
      ) : (
        <div className="learngrid">
          <section className="card learnchart">
            <div className="row between learnhead">
              <div className="row" style={{ gap: 10 }}>
                <CoinIcon base={coin} size={26} />
                <b className="learnsym">{coin}/USDT</b>
                <span className="muted small">{TF_WORD[tf]} candles</span>
              </div>
              {last && <b className="num learnpx">{price(px)}</b>}
            </div>
            {err && !d && <p className="small warnline">{err}</p>}
            {!d && !err && <div className="skel" style={{ height: 520 }} />}
            {d && <LearnChart d={d} layers={layers} sel={sel} onPick={setSel} flow={flow} />}
            <p className="small muted learnfoot">Patterns are found on finished candles only; the last candle is still forming. Liquidity is an estimate from public candles (stop orders beyond untouched highs and lows, liquidation levels at 10x to 100x, and traded volume), not a list of real orders.</p>
          </section>

          <aside className="learnside">
            <a className="card stcta" href={`#/zones/${coin}/${tf}`}><span><b>Open the big live chart</b><small className="muted">Buys and sells inside each zone, large and clear.</small></span></a>
            <ZoneLive d={flow.d} zones={flow.zones} />
            {selPat && d && <PatternCard p={selPat} d={d} highlight />}
            <section className="card">
              <h2 className="learnh">Latest candle patterns</h2>
              {latest.length === 0 && <p className="small muted">No clear pattern in view. That is normal: most candles are ordinary.</p>}
              {latest.map((p) => (
                <button key={p.t} className={`learnitem ${sel === `p:${p.t}` ? "on" : ""}`} onClick={() => setSel(`p:${p.t}`)}>
                  <span className={`dot ${p.side}`} />
                  <span className="grow"><b>{p.name}</b><span className="muted small"> {ago(p.t)}</span></span>
                  <span className={`small ${p.side === "bull" ? "up" : p.side === "bear" ? "down" : "muted"}`}>{p.side === "bull" ? "Up hint" : p.side === "bear" ? "Down hint" : "Pause"}</span>
                </button>
              ))}
            </section>
            {d?.ind && <IndicatorsNow ind={d.ind} />}
            {d && (
              <section className="card">
                <h2 className="learnh">Price levels now</h2>
                <ul className="learnlevels small">
                  {d.resistance.map((r) => <li key={`r${r}`}><span className="tagr">Resistance</span><b className="num">{price(r)}</b><span className="muted">{pct(r / px - 1)}</span></li>)}
                  {d.support.map((s) => <li key={`s${s}`}><span className="tags">Support</span><b className="num">{price(s)}</b><span className="muted">{pct(s / px - 1)}</span></li>)}
                  {d.zones.map((z) => <li key={`z${z.t}`}><span className={z.kind === "DZ" ? "tags" : "tagr"}>{z.kind === "DZ" ? "Demand" : "Supply"}</span><b className="num">{price(z.lo)}–{price(z.hi)}</b><span className="muted">{pct((z.lo + z.hi) / 2 / px - 1)}</span></li>)}
                  {d.gaps.map((g) => <li key={`g${g.t}`}><span className="tagg">Gap</span><b className="num">{price(g.lo)}–{price(g.hi)}</b><span className="muted">{pct((g.lo + g.hi) / 2 / px - 1)}</span></li>)}
                </ul>
              </section>
            )}
            {d && limited && (
              <section className="card learnlocked">
                <h2 className="learnh"><Lock /> Liquidity finder</h2>
                <p className="small muted">See where stop orders and liquidations probably wait, above and below the price, as a live heatmap. Plus demand & supply zones, gaps, EMA, SMA and RSI with live explanations.</p>
                <button className="btn-white small" onClick={() => { setUpsell(true); window.scrollTo({ top: 0, behavior: "smooth" }); }}>{trial > 0 ? `Try it free for ${trialLength(trial)}` : "See plans"}</button>
              </section>
            )}
            {d && d.liquidity.top.length > 0 && (
              <section className="card">
                <h2 className="learnh">Liquidity finder</h2>
                <p className="small muted">The brightest bands: places where many stop orders and liquidations probably wait. Price is often pulled toward them.</p>
                <ul className="learnlevels liqlist small">
                  {d.liquidity.top.map((t) => (
                    <li key={t.lo}><span className="tagl" style={{ opacity: 0.45 + t.score * 0.55 }}>{t.where === "above" ? "Above" : "Below"}</span>
                      <b className="num">{price(t.lo)}–{price(t.hi)}</b>
                      <span className="muted">{t.vol_usd ? <><b className="liqamt">{usd(t.vol_usd)} traded here</b> · </> : null}{t.why}</span></li>
                  ))}
                </ul>
              </section>
            )}
          </aside>
        </div>
      )}

    </>
  );
}

function IndicatorsNow({ ind }: { ind: Ind }) {
  const n = ind.now, px = n.price;
  const rows: [string, string, string][] = []; // [name, value, what it means now]
  if (n.rsi !== null) {
    const r = n.rsi;
    rows.push(["RSI 14", r.toFixed(0), r >= 70 ? "Overbought: the price rose fast. Rises often slow down or pull back from here, but strong trends can stay above 70."
      : r <= 30 ? "Oversold: the price fell fast. Falls often slow down or bounce from here, but strong falls can stay below 30."
      : r >= 55 ? "Buyers have the upper hand, without being stretched." : r <= 45 ? "Sellers have the upper hand, without being stretched." : "Balanced: neither side is in control."]);
  }
  const side = (v: number | null, name: string, long: string) => {
    if (v === null) return;
    const above = px > v;
    rows.push([name, price(v), `Price is ${above ? "above" : "below"} it (${pct(px / v - 1)}): ${long} ${above ? "trend is up" : "trend is down"}.`]);
  };
  side(n.ema20, "EMA 20", "the short-term");
  side(n.ema50, "EMA 50", "the medium-term");
  side(n.sma200, "SMA 200", "the long-term");
  const ago = (c: Cross) => (c.ago === 0 ? "on the last candle" : `${c.ago} candle${c.ago === 1 ? "" : "s"} ago`);
  if (n.ema_cross) rows.push(["EMA cross", n.ema_cross.dir === "up" ? "Up" : "Down", `EMA 20 crossed ${n.ema_cross.dir === "up" ? "above" : "below"} EMA 50 ${ago(n.ema_cross)}: momentum turned ${n.ema_cross.dir === "up" ? "up" : "down"}.`]);
  if (n.big_cross) rows.push([n.big_cross.dir === "up" ? "Golden cross" : "Death cross", n.big_cross.dir === "up" ? "Up" : "Down", `SMA 50 crossed ${n.big_cross.dir === "up" ? "above" : "below"} SMA 200 ${ago(n.big_cross)}: a slow, big-picture ${n.big_cross.dir === "up" ? "turn up" : "turn down"} signal.`]);
  return (
    <section className="card">
      <h2 className="learnh">Indicators now</h2>
      <ul className="indlist small">
        {rows.map(([name, val, text]) => (
          <li key={name}><div className="row between"><b>{name}</b><b className="num">{val}</b></div><span className="muted">{text}</span></li>
        ))}
      </ul>
      <p className="small muted" style={{ margin: "10px 0 0" }}>Read on finished candles. Indicators follow the price, so they confirm a move more than they predict one.</p>
    </section>
  );
}

function Lock() {
  return (
    <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" aria-hidden="true">
      <rect x="4" y="11" width="16" height="10" rx="2" /><path d="M8 11V7a4 4 0 0 1 8 0v4" />
    </svg>
  );
}

function ago(t: number): string {
  const m = Math.max(0, Math.round((Date.now() - t) / 60000));
  return m < 60 ? `${m} min ago` : m < 1440 * 2 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} days ago`;
}

function recordText(r: Rec | undefined, side: string, coin: string, tf: string): string {
  if (!r || r.cases === 0) return `Not seen on ${coin} ${tf} in the last 1,000 candles.`;
  const times = (n: number) => (n === 0 ? "never" : n === 1 ? "once" : n === 2 ? "twice" : `${n} times`);
  const seen = r.cases === 1 ? "Seen once" : `Seen ${r.cases} times`;
  if (side === "neutral") return `${seen} on ${coin} ${tf} in the last 1,000 candles. 5 candles later the price had moved ${pct(r.avg_move)} on average.`;
  const word = side === "bull" ? "higher" : "lower";
  const few = r.cases < 10 ? " Too few cases to judge." : "";
  return `${seen} on ${coin} ${tf}: 5 candles later the price was ${word} ${times(r.right)} (${Math.round((r.right / r.cases) * 100)}%).${few}`;
}


function PatternCard({ p, d, highlight = false }: { p: Pat; d: Data; highlight?: boolean }) {
  const info = d.info.patterns[p.key];
  const coin = d.symbol.replace(/USDT$/, "");
  return (
    <section className={`card patcard ${highlight ? "hl" : ""}`}>
      <div className="row" style={{ gap: 14, alignItems: "flex-start" }}>
        <Mini k={p.key} />
        <div className="grow">
          <h2 className="learnh" style={{ margin: 0 }}>{info?.name ?? p.name}</h2>
          <span className={`small ${p.side === "bull" ? "up" : p.side === "bear" ? "down" : "muted"}`}>{p.side === "bull" ? "Hints the price may go up" : p.side === "bear" ? "Hints the price may go down" : "A pause, no direction"}</span>
        </div>
      </div>
      <p className="small" style={{ margin: "12px 0 8px" }}>{info?.meaning}</p>
      <p className="small muted" style={{ margin: 0 }}>{recordText(d.record[p.key], p.side, coin, d.tf)}</p>
    </section>
  );
}

// ---------------------------------------------------------------- the chart
function LearnChart({ d, layers, sel, onPick, flow }: { d: Data; layers: Record<Layer, boolean>; sel: string | null; onPick: (s: string | null) => void; flow: { d: ZoneAnswer | null; zones: ZoneDef[] } }) {
  const box = useRef<HTMLDivElement>(null);
  const cv = useRef<HTMLCanvasElement>(null);
  const chart = useRef<IChartApi | null>(null);
  const series = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const lines = useRef<ReturnType<ISeriesApi<"Candlestick">["createPriceLine"]>[]>([]);
  const ma = useRef<{ e20: ISeriesApi<"Line">; e50: ISeriesApi<"Line">; s200: ISeriesApi<"Line">; rsi: ISeriesApi<"Line"> } | null>(null);
  const vol = useRef<{ all: ISeriesApi<"Histogram">; bought: ISeriesApi<"Histogram"> } | null>(null);
  const state = useRef({ d, layers, sel, flow });
  state.current = { d, layers, sel, flow };
  /** " · 1,204 trades · $8.2M" for a zone, from the last hour. */
  const live = (key: string) => {
    const { flow: fl } = state.current, i = fl.zones.findIndex((z) => z.key === key), s = i < 0 ? undefined : fl.d?.zones[i]?.win["1h"];
    return s && s.trades ? ` · ${s.trades.toLocaleString("en-US")} trades · ${usd(s.buy + s.sell)}` : "";
  };
  const key = `${d.symbol}|${d.tf}`;
  const loadedKey = useRef("");
  const lastT = useRef(0);

  // draw zones, gaps and the liquidity heat on a canvas over the chart
  const draw = () => {
    const c = cv.current, ch = chart.current, s = series.current, el = box.current;
    if (!c || !ch || !s || !el) return;
    const { d, layers, sel } = state.current;
    const dpr = window.devicePixelRatio || 1;
    const W = el.clientWidth, H = el.clientHeight;
    if (c.width !== Math.round(W * dpr) || c.height !== Math.round(H * dpr)) { c.width = Math.round(W * dpr); c.height = Math.round(H * dpr); }
    const g = c.getContext("2d");
    if (!g) return;
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, W, H);
    const plotW = ch.timeScale().width();
    const y = (p: number) => s.priceToCoordinate(p);
    const x = (t: number) => ch.timeScale().timeToCoordinate((t / 1000) as Time);
    g.font = "600 11px Inter, sans-serif";
    // with RSI on, the bottom of the chart belongs to RSI: keep the price drawings above it
    const plotH = H - ch.timeScale().height();
    const priceBottom = layers.rsi && d.ind ? plotH * 0.76 : plotH;
    g.save();
    g.beginPath(); g.rect(0, 0, W, priceBottom); g.clip();
    if (layers.liquidity) {
      // a heat strip on the right edge for every band, and a soft glow across the chart only for the strong ones
      const heatCol = 10;
      for (const b of d.liquidity.bands) {
        const y1 = y(b.hi), y2 = y(b.lo);
        if (y1 === null || y2 === null || b.score < 0.08) continue;
        const hgt = Math.max(1, y2 - y1);
        if (b.score >= 0.45) {
          const grad = g.createLinearGradient(0, 0, plotW, 0);
          grad.addColorStop(0, tokA("liq", 0));
          grad.addColorStop(1, tokA("liq", 0.05 + 0.13 * b.score * b.score));
          g.fillStyle = grad;
          g.fillRect(0, y1, plotW, hgt);
        }
        g.fillStyle = tokA("liq", 0.15 + 0.85 * b.score);
        g.fillRect(plotW - heatCol, y1, heatCol, hgt);
      }
    }
    const used: [number, number][] = []; // label rows already taken: never print a label on top of another
    if (layers.liquidity) {
      // mark the strongest zones with the money really traded at those prices (stops and liquidations cannot be counted)
      g.font = "700 11px Inter, sans-serif";
      for (const t of d.liquidity.top) {
        const ym = y((t.lo + t.hi) / 2);
        if (ym === null || ym < 40 || ym > priceBottom - 14 || used.some(([a, b]) => ym > a - 12 && ym < b + 12)) continue;
        const text = `Liquidity${t.vol_usd ? ` · ${usd(t.vol_usd)} traded` : ""}`;
        const w = g.measureText(text).width;
        const xx = 14; // left side: the right edge holds the support / resistance labels
        used.push([ym - 8, ym + 8]);
        g.fillStyle = tokA("bg", 0.8);
        g.beginPath(); g.roundRect(xx - 7, ym - 10, w + 14, 20, 10); g.fill();
        g.fillStyle = tokA("liq", 0.95);
        g.fillText(text, xx, ym + 4);
      }
      g.font = "600 11px Inter, sans-serif";
    }
    const label = (text: string, xx: number, yy: number, color: string) => {
      if (used.some(([a, b]) => yy > a - 14 && yy < b + 14)) return;
      used.push([yy - 12, yy]);
      g.fillStyle = color;
      g.fillText(text, xx, yy);
    };
    const box2 = (z: Zone, fill: string, edge: string, text: string, on: boolean) => {
      const y1 = y(z.hi), y2 = y(z.lo);
      if (y1 === null || y2 === null) return;
      const x1 = Math.max(0, x(z.t) ?? 0);
      g.fillStyle = fill;
      g.fillRect(x1, y1, plotW - x1, Math.max(2, y2 - y1));
      g.strokeStyle = edge;
      g.lineWidth = on ? 2 : 1;
      g.strokeRect(x1 + 0.5, y1 + 0.5, plotW - x1 - 1, Math.max(2, y2 - y1) - 1);
      label(text, Math.max(6, Math.min(x1 + 6, plotW - g.measureText(text).width - 16)), y1 + 13, edge);
    };
    if (layers.zones) for (const z of d.zones) box2(z, tokA(z.kind === "DZ" ? "up" : "down", 0.1), tokA(z.kind === "DZ" ? "up" : "down", 0.7), (z.kind === "DZ" ? "Demand zone" : "Supply zone") + live(`z${z.lo}`), sel === `z:${z.t}`);
    if (layers.blocks) for (const z of d.blocks ?? []) box2(z, tokA(z.kind === "BOB" ? "up" : "down", 0.16), tokA(z.kind === "BOB" ? "up" : "down", 0.95), (z.kind === "BOB" ? "Order block (buy)" : "Order block (sell)") + live(`b${z.lo}`), false);
    if (layers.gaps) for (const z of d.gaps) box2(z, tokA("warn", 0.1), tokA("warn", 0.75), (z.kind === "BFVG" ? "Gap (up move)" : "Gap (down move)") + live(`g${z.lo}`), sel === `g:${z.t}`);
    g.restore();
  };

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    let gone = false;
    import("lightweight-charts").then((lc) => {
      if (gone) return;
      const ch = lc.createChart(el, {
        autoSize: true,
        layout: { background: { type: lc.ColorType.Solid, color: "transparent" }, ...axisType, attributionLogo: false },
        grid: chartGrid,
        rightPriceScale: { borderColor: tok("hair"), scaleMargins: { top: 0.08, bottom: 0.08 } },
        timeScale: { borderColor: tok("hair"), timeVisible: true, rightOffset: 6 },
        crosshair: { mode: lc.CrosshairMode.Normal },
      });
      const s = ch.addCandlestickSeries({ ...candleInk(),
        priceFormat: { type: "custom", formatter: (p: number) => price(p), minMove: 0.00000001 } });
      const line = (color: string, width: 1 | 2, extra: object = {}) =>
        ch.addLineSeries({ color, lineWidth: width, priceFormat: { type: "custom", formatter: (p: number) => price(p), minMove: 0.00000001 }, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false, ...extra });
      const hist = () => ch.addHistogramSeries({ priceScaleId: "vol", priceFormat: { type: "volume" }, lastValueVisible: false, priceLineVisible: false });
      vol.current = { all: hist(), bought: hist() };
      const rsiS = line(tok("ema-rsi"), 1, { priceScaleId: "rsi", lastValueVisible: true, priceFormat: { type: "custom", formatter: (v: number) => v.toFixed(0), minMove: 1 }, autoscaleInfoProvider: () => ({ priceRange: { minValue: 0, maxValue: 100 } }) });
      ch.priceScale("rsi").applyOptions({ scaleMargins: { top: 0.8, bottom: 0.02 } });
      rsiS.createPriceLine({ price: 70, color: tokA("down", 0.5), lineWidth: 1, lineStyle: 2, axisLabelVisible: false, title: "70" });
      rsiS.createPriceLine({ price: 30, color: tokA("up", 0.5), lineWidth: 1, lineStyle: 2, axisLabelVisible: false, title: "30" });
      ma.current = { e20: line(tok("ema-fast"), 2), e50: line(tok("ema-mid"), 2), s200: line(tok("sma-slow"), 2), rsi: rsiS };
      chart.current = ch; series.current = s;
      ch.timeScale().subscribeVisibleLogicalRangeChange(() => requestAnimationFrame(draw));
      ch.subscribeCrosshairMove(() => requestAnimationFrame(draw));
      ch.subscribeClick((p) => {
        const t = typeof p.time === "number" ? p.time * 1000 : null;
        const hit = t !== null ? state.current.d.patterns.find((x) => x.t === t) : undefined;
        onPick(hit ? `p:${hit.t}` : null);
      });
      const ro = new ResizeObserver(() => requestAnimationFrame(draw));
      ro.observe(el);
      (ch as unknown as { _ro: ResizeObserver })._ro = ro;
      loadedKey.current = "";
      apply();
    });
    return () => {
      gone = true;
      const ch = chart.current as unknown as { _ro?: ResizeObserver; remove: () => void } | null;
      ch?._ro?.disconnect();
      ch?.remove();
      vol.current = null; chart.current = null; series.current = null; lines.current = []; ma.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const apply = () => {
    const s = series.current, ch = chart.current;
    if (!s || !ch) return;
    const { d, layers } = state.current;
    const rows = d.live ? [...d.candles, d.live] : d.candles;
    const bars = rows.map((r) => ({ time: (r[0] / 1000) as Time, open: r[1], high: r[2], low: r[3], close: r[4] }));
    const lt = rows.length ? rows[rows.length - 1][0] : 0;
    if (loadedKey.current !== key || lt < lastT.current || bars.length < 2) {
      s.setData(bars);
      if (loadedKey.current !== key) ch.timeScale().fitContent();
      loadedKey.current = key;
    } else {
      // new finished candles: reset the data; otherwise just move the forming candle
      if (d.candles.length && d.candles[d.candles.length - 1][0] >= lastT.current) s.setData(bars);
      else s.update(bars[bars.length - 1]);
    }
    lastT.current = lt;
    // moving averages and RSI (finished candles only)
    const m = ma.current, ind = d.ind;
    if (m) {
      const pts = (xs: (number | null)[] | undefined) => (xs ?? []).flatMap((v, i) => (v === null || !d.candles[i] ? [] : [{ time: (d.candles[i][0] / 1000) as Time, value: v }]));
      const onMa = !!ind && layers.averages, onRsi = !!ind && layers.rsi;
      m.e20.setData(onMa ? pts(ind?.ema20) : []); m.e50.setData(onMa ? pts(ind?.ema50) : []); m.s200.setData(onMa ? pts(ind?.sma200) : []);
      m.rsi.setData(onRsi ? pts(ind?.rsi) : []);
      m.rsi.applyOptions({ visible: onRsi });
      const onVol = layers.volume;
      s.priceScale().applyOptions({ scaleMargins: { top: 0.08, bottom: (onRsi ? 0.24 : 0.08) + (onVol ? 0.12 : 0) } });
      const v = vol.current;
      if (v) { // green = bought, red = the rest; grey when the split is not known (the forming candle, backup exchanges)
        const known = (r: Row) => r.length > 7 && r[7] >= 0;
        v.all.setData(onVol ? rows.map((r) => ({ time: (r[0] / 1000) as Time, value: r[6] ?? 0, color: known(r) ? tokA("down", 0.45) : tokA("text", 0.25) })) : []);
        v.bought.setData(onVol ? rows.filter(known).map((r) => ({ time: (r[0] / 1000) as Time, value: r[7], color: tokA("up", 0.7) })) : []);
        v.all.priceScale().applyOptions({ scaleMargins: { top: onRsi ? 0.62 : 0.84, bottom: onRsi ? 0.25 : 0 } });
      }
    }
    // markers: newest patterns named, older ones as small marks
    const pats = layers.patterns ? d.patterns.slice(-30) : [];
    const named = new Set(pats.filter((p) => p.side !== "neutral").slice(-2).map((p) => p.t));
    const marks: SeriesMarker<Time>[] = pats.map((p) => ({
      time: (p.t / 1000) as Time,
      position: p.side === "bear" ? "aboveBar" : p.side === "bull" ? "belowBar" : "aboveBar",
      shape: p.side === "bear" ? "arrowDown" : p.side === "bull" ? "arrowUp" : "circle",
      color: p.side === "bear" ? tok("down") : p.side === "bull" ? tok("up") : tok("text-3"),
      text: named.has(p.t) || state.current.sel === `p:${p.t}` ? p.name : "",
      size: state.current.sel === `p:${p.t}` ? 2 : p.side === "neutral" ? 0.5 : 1,
    }));
    s.setMarkers(marks);
    for (const l of lines.current) s.removePriceLine(l);
    lines.current = [];
    if (layers.levels) {
      for (const r of d.resistance) lines.current.push(s.createPriceLine({ price: r, color: tokA("down", 0.7), lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: `Resistance${live(`r${r}`)}` }));
      for (const v of d.support) lines.current.push(s.createPriceLine({ price: v, color: tokA("up", 0.7), lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: `Support${live(`s${v}`)}` }));
    }
    requestAnimationFrame(draw);
  };

  useEffect(() => { apply(); }, [d, layers, sel, flow.d]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="learnplot">
      <div ref={box} className="learnbox" />
      <canvas ref={cv} className="learnoverlay" aria-hidden="true" />
      {d.ind && (layers.averages || layers.rsi) && (
        <div className="indlegend small">
          {layers.averages && <><span><i className="l-fast" />EMA 20</span><span><i className="l-mid" />EMA 50</span><span><i className="l-slow" />SMA 200</span></>}
          {layers.rsi && d.ind.now.rsi !== null && <span><i className="l-rsi" />RSI {d.ind.now.rsi.toFixed(0)}</span>}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- pattern library
// tiny example drawings: [open, high, low, close] on a 0..10 scale
const SHAPES: Record<string, number[][]> = {
  hammer: [[7, 7.5, 5.5, 6], [6, 6.3, 4.5, 4.8], [4.6, 4.8, 1, 4.4]],
  hanging_man: [[3, 4.5, 2.8, 4.4], [4.4, 6, 4.2, 5.8], [6, 6.2, 2.6, 5.8]],
  inverted_hammer: [[7, 7.3, 5.4, 5.6], [5.6, 5.8, 4, 4.2], [4, 7.6, 3.8, 4.3]],
  shooting_star: [[3, 4.6, 2.8, 4.4], [4.4, 6, 4.2, 5.8], [5.9, 9.4, 5.7, 5.7]],
  doji: [[4, 6, 3.6, 5.6], [5.6, 7.6, 3.4, 5.6]],
  bull_engulfing: [[7, 7.2, 5.4, 5.6], [5.6, 5.8, 4.2, 4.4], [4.2, 7.4, 4, 7.2]],
  bear_engulfing: [[3, 4.8, 2.8, 4.6], [4.6, 6, 4.4, 5.8], [6, 6.2, 2.8, 3]],
  morning_star: [[7.6, 7.8, 4.6, 4.8], [4.4, 4.9, 3.6, 4.2], [4.4, 7.2, 4.2, 7]],
  evening_star: [[2.4, 5.4, 2.2, 5.2], [5.6, 6.4, 5.1, 5.8], [5.6, 5.8, 2.8, 3]],
  three_soldiers: [[2, 4.2, 1.8, 4], [3.8, 6.2, 3.6, 6], [5.8, 8.2, 5.6, 8]],
  three_crows: [[8, 8.2, 5.8, 6], [6.2, 6.4, 3.8, 4], [4.2, 4.4, 1.8, 2]],
  bull_marubozu: [[2, 8.1, 1.9, 8]],
  bear_marubozu: [[8, 8.1, 1.9, 2]],
  inside_bar: [[2, 8.5, 1.5, 8], [6.5, 7, 4.5, 5]],
  tweezer_bottom: [[6.5, 6.8, 2, 3], [3, 6.2, 2, 6]],
  tweezer_top: [[3.5, 8, 3.2, 7], [7, 8, 3.8, 4]],
};

function Mini({ k }: { k: string }) {
  const sh = SHAPES[k] ?? [];
  const W = 74, H = 64, cw = 12, gap = 8;
  const x0 = (W - (sh.length * cw + (sh.length - 1) * gap)) / 2;
  const Y = (v: number) => H - 4 - (v / 10) * (H - 8);
  return (
    <svg className="mini" width={W} height={H} viewBox={`0 0 ${W} ${H}`} aria-hidden="true">
      {sh.map(([o, h, l, c], i) => {
        const x = x0 + i * (cw + gap), up = c >= o, last = i === sh.length - 1;
        const col = up ? "var(--up)" : "var(--down)";
        return (
          <g key={i} opacity={last || sh.length === 1 ? 1 : 0.55}>
            <line x1={x + cw / 2} x2={x + cw / 2} y1={Y(h)} y2={Y(l)} stroke={col} strokeWidth={1.5} />
            <rect x={x} y={Y(Math.max(o, c))} width={cw} height={Math.max(1.5, Math.abs(Y(o) - Y(c)))} rx={1.5} fill={col} />
          </g>
        );
      })}
    </svg>
  );
}

function Library({ d, coin }: { d: Data; coin: string }) {

  const keys = useMemo(() => Object.keys(d.info.patterns), [d.info.patterns]);
  return (
    <section className="learnlib">
      <h2 className="sectionh">{"Candle patterns"}</h2>
      <p className="muted small" style={{ marginTop: -6 }}>{`Every pattern the chart looks for, with how it really did on ${coin} ${d.tf} candles before. Many are close to a coin flip on their own.`}</p>
      <div className="libgrid">
        {keys.map((k) => {
          const p = d.info.patterns[k];
          const r = d.record[k];
          return (
            <article key={k} className="card libcard">
              <div className="row" style={{ gap: 12 }}>
                <Mini k={k} />
                <div><b>{p.name}</b><div className={`small ${p.side === "bull" ? "up" : p.side === "bear" ? "down" : "muted"}`}>{p.side === "bull" ? ("Up hint") : p.side === "bear" ? ("Down hint") : ("Pause")}</div></div>
              </div>
              <p className="small">{p.meaning}</p>
              <p className="small muted librec">{recordText(r, p.side, coin, d.tf)}</p>
            </article>
          );
        })}
      </div>
    </section>
  );
}

const CONCEPTS: [string, string, string][] = [
  ["Support", "tags", "A price where buyers stepped in before and the coin bounced. The more times it held, the more traders watch it. When it breaks, it often turns into resistance."],
  ["Resistance", "tagr", "A price where sellers stepped in before and the coin turned down. A clean close above it often starts a new move up."],
  ["Demand zone", "tags", "A quiet area just before a strong move up. Big buyers may have left orders there that were not filled yet, so the price often reacts when it comes back."],
  ["Supply zone", "tagr", "A quiet area just before a strong move down, where big sellers may still have orders waiting."],
  ["Order block", "tags", "The last candle of the other colour before a strong move that breaks the old high or low. Big players may have placed orders there, so many traders watch it when the price comes back."],
  ["Fair value gap", "tagg", "A fast move leaves a range of prices where almost nothing traded. Markets often come back to fill these gaps before going on."],
  ["Liquidity", "tagl", "Places where many orders wait: stop losses beyond obvious highs and lows, and the prices where leveraged traders get liquidated. Big players need these orders to fill big trades, so price is often pulled toward them."],
  ["Volume", "tagp", "How much money was traded. A move with high volume has a lot of money behind it. A move with low volume is often weaker."],
  ["Stop hunt", "tagl", "A quick move through an obvious high or low that triggers the stops waiting there, then turns back. A reason to put a stop a little beyond the obvious level."],
  ["Liquidation", "tagl", "When a leveraged trade loses its margin, the exchange closes it by force. At 10x that is about a 10% move against the trade, at 100x only about 1%. Many liquidations at once can speed up a move."],
  ["SMA (simple moving average)", "tagi", "The average closing price of the last N candles, all counted equally. SMA 200 is the classic long-term trend line: above it, many traders call the market bullish."],
  ["EMA (exponential moving average)", "tagi", "Like an SMA, but newer candles count more, so it turns faster. EMA 20 shows the short-term trend, EMA 50 the medium-term one. Price often bounces off them in a trend."],
  ["Moving-average cross", "tagi", "When a faster average crosses a slower one, momentum is changing. EMA 20 crossing above EMA 50 is a bullish cross. SMA 50 above SMA 200 is the famous golden cross; below is the death cross. Crosses come late, after the move started."],
  ["RSI (relative strength index)", "tagi", "A 0 to 100 gauge of how strong recent rises are compared with recent falls, over 14 candles. Above 70 is overbought, below 30 oversold. In strong trends RSI can stay high or low for a long time."],
  ["Divergence", "tagi", "When price makes a new high but RSI makes a lower high (or a new low with a higher RSI low), the move is losing strength. A warning sign, not a signal on its own."],
];


function Concepts() {

  return (
    <section className="learnlib">
      <h2 className="sectionh">{"The words on the chart"}</h2>
      <div className="libgrid">
        {CONCEPTS.map(([name, cls, text]) => (
          <article key={name} className="card libcard"><span className={cls} style={{ alignSelf: "flex-start" }}>{name}</span><p className="small">{text}</p></article>
        ))}
      </div>
    </section>
  );
}
