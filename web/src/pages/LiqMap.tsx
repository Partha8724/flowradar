import { useEffect, useMemo, useRef, useState } from "react";
import { apiGet, ApiError } from "../api";
import { Paywall, useAccess } from "../components/Billing";
import { normSymbol } from "../alertRules";
import { price, time, usd } from "../format";
import { tok, tokA } from "../theme";

export interface LiqMapData {
  symbol: string; range: string; time: number; estimate: boolean; source?: string; interval?: string; price?: number;
  lo?: number; hi?: number; bins?: number; max?: number; times?: number[]; candles?: [number, number, number, number][];
  matrix?: number[][]; error?: string;
  leverage_mix: { leverage: number; share: number }[]; mmr: number;
  levels?: { above: { price: number; usd: number }[]; below: { price: number; usd: number }[]; near: Record<string, { longs: number; shorts: number }> };
  real?: { time: number; side: "LONG" | "SHORT"; price: number; usd: number; venue: string }[];
}

const RANGES: [string, string][] = [["1d", "24 hours"], ["3d", "3 days"], ["7d", "7 days"]];
const QUICK = ["BTC", "ETH", "SOL", "XRP", "BNB", "DOGE"];

/** Heat colour for a share (0..1) of the biggest cell: dark violet -> teal -> yellow, like other liquidation maps. */
export function heat(x: number): string {
  const v = Math.max(0, Math.min(1, Math.sqrt(x)));
  const stops: [number, [number, number, number]][] = [[0, [40, 16, 70]], [0.45, [30, 140, 150]], [0.75, [120, 210, 90]], [1, [255, 230, 60]]];
  let i = 0;
  while (i < stops.length - 2 && v > stops[i + 1][0]) i++;
  const [a, ca] = stops[i], [b, cb] = stops[i + 1];
  const t = (v - a) / (b - a || 1);
  const c = ca.map((x0, k) => Math.round(x0 + (cb[k] - x0) * t));
  return `rgba(${c[0]},${c[1]},${c[2]},${(0.15 + 0.85 * v).toFixed(3)})`;
}

/** Liquidation map: estimated liquidation levels as a heatmap over time, real liquidations as dots. */
export default function LiqMap({ symbol: initial }: { symbol?: string }) {
  const access = useAccess();
  const [coin, setCoin] = useState(initial ? initial.replace(/USDT$/, "") : "BTC");
  const sym = normSymbol(coin) ?? "BTCUSDT";
  const [rng, setRng] = useState("1d");
  const [d, setD] = useState<LiqMapData | null>(null);
  const [locked, setLocked] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    let off = false;
    setD(null); setLocked(false); setErr(null);
    const load = () => apiGet<LiqMapData>(`/api/liqmap/${sym}?range=${rng}`)
      .then((j) => { if (!off) { setD(j); setErr(j.error ?? null); } })
      .catch((e) => { if (off) return; if (e instanceof ApiError && e.status === 402) setLocked(true); else setErr(String(e.message || e)); });
    const t = window.setTimeout(load, 250); // typing a coin name: wait for the last letter
    const iv = window.setInterval(load, 120_000);
    return () => { off = true; window.clearTimeout(t); window.clearInterval(iv); };
  }, [sym, rng]);

  useEffect(() => {
    const want = `#/liquidations/${sym}`;
    if (location.hash !== want) history.replaceState(null, "", want);
  }, [sym]);

  return (
    <div className="page liqpage">
      <div className="pagehead">
        <div>
          <h1>Liquidation map</h1>
          <p>Where leveraged traders would probably be force-closed, and where real liquidations just happened.</p>
        </div>
      </div>
      <div className="toolbar wrap">
        <input className="coininput" value={coin} onChange={(e) => setCoin(e.target.value)} aria-label="Coin" placeholder="Coin, e.g. BTC" />
        <div className="seg small">
          {QUICK.map((q) => <button key={q} className={sym === `${q}USDT` ? "on" : ""} onClick={() => setCoin(q)}>{q}</button>)}
        </div>
        <div className="seg small">
          {RANGES.map(([k, l]) => <button key={k} className={rng === k ? "on" : ""} onClick={() => setRng(k)}>{l}</button>)}
        </div>
      </div>

      {locked ? <Paywall feature="data" title={`Liquidation map for ${sym.replace(/USDT$/, "")}`} />
        : err && !d?.matrix ? <div className="card"><p className="muted">{err}</p></div>
        : !d ? <div className="skel" style={{ height: 420, borderRadius: 20 }} />
        : <MapView d={d} />}

      {access?.features.includes("data") && d?.real && !locked && !err && (
        <section className="card">
          <h2>Reported liquidations by exchange</h2>
          <p className="small muted">Counts and amounts cover only the samples on this map. Coverage can differ between exchanges.</p>
          {["Binance", "OKX"].map(venue => {
            const trades = (d.real ?? []).filter(r => r.venue === venue);
            const total = (side: string) => trades.reduce((sum, r) => sum + (r.side === side ? r.usd : 0), 0);
            return <p key={venue}><b>{venue}</b> · {trades.length
              ? <>{trades.length} samples · Longs {usd(total("LONG"))} · Shorts {usd(total("SHORT"))} · Largest {usd(trades.reduce((v,r)=>Math.max(v,r.usd),0))}</>
              : "No samples available"}</p>;
          })}
        </section>
      )}
      <section className="card explain">
        <h3>What you are looking at</h3>
        <p className="small"><b>The colours are an estimate, not exchange data.</b> No exchange publishes where open positions would be
          liquidated. FlowRadar watches open interest on {d?.source ?? "Binance"}: whenever it rises, new positions were opened near that
          price. Their leverage is unknown, so FlowRadar assumes a mix ({(d?.leverage_mix ?? [{ leverage: 10, share: 0.3 }, { leverage: 25, share: 0.3 }, { leverage: 50, share: 0.25 }, { leverage: 100, share: 0.15 }])
            .map((x) => `${Math.round(x.share * 100)}% at ${x.leverage}x`).join(", ")}) and works out where each would be liquidated. When price
          trades through a level, it is removed. Brighter = more money estimated to be liquidated there. The map starts empty at
          its left edge (positions opened before that are not counted) and fills in as time passes.</p>
        <p className="small"><b>The dots are real liquidations</b> from Binance's and OKX's public feeds (red = longs force-sold, green = shorts
          force-bought). Both exchanges send only a sample, and Binance's are kept only since the FlowRadar server last started.</p>
        <p className="small muted">Price often moves toward big clusters, but not always. This shows where forced orders could add fuel, not where price will go. Not financial advice.</p>
      </section>
    </div>
  );
}

function MapView({ d }: { d: LiqMapData }) {
  const box = useRef<HTMLDivElement>(null);
  const cv = useRef<HTMLCanvasElement>(null);
  const [hover, setHover] = useState<string | null>(null);
  const [w, setW] = useState(800);

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    setW(el.clientWidth || 800);
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => setW(el.clientWidth || 800));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const h = w < 560 ? 340 : 440;
  const layout = useMemo(() => ({ padR: 70, padB: 22 }), []);

  useEffect(() => {
    const c = cv.current;
    if (!c || !d.matrix || !d.times || !d.candles || d.lo === undefined || d.hi === undefined) return;
    const dpr = window.devicePixelRatio || 1;
    c.width = Math.round(w * dpr);
    c.height = Math.round(h * dpr);
    const g = c.getContext("2d");
    if (!g) return;
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, w, h);
    const pw = w - layout.padR, ph = h - layout.padB;
    const n = d.matrix.length, bins = d.bins ?? d.matrix[0]?.length ?? 1;
    const max = d.max || 1;
    const cw = pw / n, ch = ph / bins;
    const y = (p: number) => ph - ((p - d.lo!) / (d.hi! - d.lo!)) * ph;
    g.fillStyle = "rgba(20,10,35,0.55)";
    g.fillRect(0, 0, pw, ph);
    for (let i = 0; i < n; i++) {
      const col = d.matrix[i];
      for (let k = 0; k < bins; k++) {
        const v = col[k];
        if (!v) continue;
        g.fillStyle = heat(v / max);
        g.fillRect(i * cw, ph - (k + 1) * ch, Math.ceil(cw) + 0.5, Math.ceil(ch) + 0.5);
      }
    }
    // price: high-low wicks + close line
    g.strokeStyle = tokA("text", 0.35);
    g.lineWidth = 1;
    d.candles.forEach(([, hi, lo], i) => {
      g.beginPath();
      g.moveTo(i * cw + cw / 2, y(hi));
      g.lineTo(i * cw + cw / 2, y(lo));
      g.stroke();
    });
    g.strokeStyle = tok("text");
    g.lineWidth = 1.5;
    g.beginPath();
    d.candles.forEach(([, , , cl], i) => (i ? g.lineTo(i * cw + cw / 2, y(cl)) : g.moveTo(i * cw + cw / 2, y(cl))));
    g.stroke();
    // real liquidations
    const t0 = d.times[0], t1 = d.times[n - 1] + (n > 1 ? d.times[1] - d.times[0] : 300_000);
    const big = Math.max(1, ...(d.real ?? []).map((r) => r.usd));
    for (const r of d.real ?? []) {
      if (r.time < t0 || r.time > t1 || r.price < d.lo || r.price > d.hi) continue;
      const x = ((r.time - t0) / (t1 - t0)) * pw;
      g.beginPath();
      g.arc(x, y(r.price), 2 + 7 * Math.sqrt(r.usd / big), 0, Math.PI * 2);
      g.fillStyle = r.side === "LONG" ? tokA("down", 0.8) : tokA("up", 0.8);
      g.fill();
    }
    // price axis
    g.fillStyle = tok("text-3");
    g.font = "11px Inter Variable, system-ui, sans-serif";
    for (let k = 0; k <= 6; k++) {
      const p = d.lo + ((d.hi - d.lo) * k) / 6;
      g.fillText(price(p), pw + 6, y(p) + 4);
    }
    if (d.price) {
      g.fillStyle = tok("accent");
      g.fillRect(pw, y(d.price) - 8, layout.padR, 16);
      g.fillStyle = tok("bg");
      g.fillText(price(d.price), pw + 6, y(d.price) + 4);
    }
    g.fillStyle = tok("text-3");
    for (let k = 0; k < 4; k++) {
      const i = Math.floor((n - 1) * (k / 3));
      const t = new Date(d.times[i]);
      const label = d.range === "1d" ? t.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : t.toLocaleDateString([], { day: "numeric", month: "short" });
      g.fillText(label, Math.min(pw - 50, i * cw), h - 6);
    }
  }, [d, w, h, layout]);

  const onMove = (e: React.MouseEvent<HTMLCanvasElement>) => {
    if (!d.matrix || !d.times || d.lo === undefined || d.hi === undefined) return;
    const r = e.currentTarget.getBoundingClientRect();
    const x = e.clientX - r.left, yy = e.clientY - r.top;
    const pw = w - layout.padR, ph = h - layout.padB;
    if (x > pw || yy > ph) return setHover(null);
    const i = Math.min(d.matrix.length - 1, Math.floor((x / pw) * d.matrix.length));
    const bins = d.bins ?? d.matrix[0].length;
    const k = Math.min(bins - 1, Math.floor(((ph - yy) / ph) * bins));
    const p = d.lo + ((k + 0.5) * (d.hi - d.lo)) / bins;
    setHover(`${new Date(d.times[i]).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })} · near ${price(p)}: about ${usd(d.matrix[i][k])} estimated`);
  };

  const lv = d.levels;
  return (
    <div className="liqwrap">
      <div className="card liqchart">
        <div className="row between wrap small">
          <span><b>{d.symbol.replace(/USDT$/, "")}</b> · {d.source} futures · {d.interval} bars · updated {time(d.time)}</span>
          <span className="muted">{hover ?? "Estimate. Brighter = more estimated liquidations"}</span>
        </div>
        <div ref={box} style={{ width: "100%" }}>
          <canvas ref={cv} style={{ width: "100%", height: h, display: "block" }} onMouseMove={onMove} onMouseLeave={() => setHover(null)} aria-label={`Estimated liquidation heatmap for ${d.symbol}`} role="img" />
        </div>
      </div>
      {lv && (
        <div className="card liqside">
          <h3>Biggest estimated clusters</h3>
          <p className="muted small">Shorts above the price get squeezed if it rises; longs below get liquidated if it falls.</p>
          <table className="liqtable">
            <tbody>
              {lv.above.slice().reverse().map((x) => <tr key={`a${x.price}`}><td className="up">Shorts</td><td className="num">{price(x.price)}</td><td className="num">{usd(x.usd)}</td></tr>)}
              <tr className="nowrow"><td>Price now</td><td className="num"><b>{price(d.price)}</b></td><td /></tr>
              {lv.below.map((x) => <tr key={`b${x.price}`}><td className="down">Longs</td><td className="num">{price(x.price)}</td><td className="num">{usd(x.usd)}</td></tr>)}
            </tbody>
          </table>
          <h3 style={{ marginTop: 14 }}>Within reach (estimate)</h3>
          <table className="liqtable">
            <thead><tr><th>Move</th><th className="num">Longs if it falls</th><th className="num">Shorts if it rises</th></tr></thead>
            <tbody>
              {["2", "5", "10"].map((p) => lv.near[p] && (
                <tr key={p}><td>{p}%</td><td className="num down">{usd(lv.near[p].longs)}</td><td className="num up">{usd(lv.near[p].shorts)}</td></tr>
              ))}
            </tbody>
          </table>
          <p className="muted small">Real liquidations in view: {(d.real ?? []).length}{(d.real ?? []).length ? `, biggest ${usd(Math.max(...(d.real ?? []).map((r) => r.usd)))}` : ""}.</p>
        </div>
      )}
    </div>
  );
}
