import { useCallback, useEffect, useRef, useState } from "react";
import { apiGet } from "../api";
import { useCan } from "../components/Billing";
import CoinIcon from "../components/CoinIcon";
import type { Bar } from "./Draw";
import { addGuess, resetPractice, useProgress } from "./progress";

interface Hint { kind: "trend" | "support" | "resistance" | "pattern"; side: "bull" | "bear"; key?: string; name?: string }
interface Round { symbol: string; tf: string; seen: Bar[]; next: Bar[]; support: number[]; resistance: number[]; up: boolean; move: number; at: number; hints: Hint[] }
const TF: Record<string, string> = { "1h": "1-hour candles", "4h": "4-hour candles", "1d": "daily candles" };

/** What a hint says. */
export function hintText(h: Hint): string {

  if (h.kind === "trend") return h.side === "bull" ? ("The recent move was up") : ("The recent move was down");
  if (h.kind === "support") return "The price was near support";
  if (h.kind === "resistance") return "The price was near resistance";
  return `Pattern: ${h.name}`;
}

/** "Up or down next?" on a random moment of a coin's real history. */
export default function Practice() {
  const p = useProgress();
  const can = useCan("learn");

  const [r, setR] = useState<Round | null>(null);
  const [err, setErr] = useState(false);
  const [guess, setGuess] = useState<"up" | "down" | null>(null);
  const [shown, setShown] = useState(0);
  const [copied, setCopied] = useState(false);
  const alive = useRef(true);

  const load = useCallback(() => {
    setR(null); setErr(false); setGuess(null); setShown(0);
    apiGet<Round>("/api/practice").then((x) => { if (alive.current) setR(x); }).catch(() => { if (alive.current) setErr(true); });
  }, []);
  useEffect(() => { alive.current = true; load(); return () => { alive.current = false; }; }, [load]);

  useEffect(() => { // the hidden candles appear one by one after the guess
    if (!guess || !r) return;
    if (matchMedia?.("(prefers-reduced-motion: reduce)").matches) { setShown(r.next.length); return; }
    let k = 0;
    const iv = window.setInterval(() => { k += 1; setShown(k); if (k >= r.next.length) window.clearInterval(iv); }, 180);
    return () => window.clearInterval(iv);
  }, [guess, r]);

  const pick = (g: "up" | "down") => { if (!r || guess) return; setGuess(g); addGuess((g === "up") === r.up); };
  const done = !!r && shown >= r.next.length && guess !== null;
  const right = !!r && guess !== null && (guess === "up") === r.up;
  const rate = p.played ? Math.round((p.right / p.played) * 100) : 0;
  const share = async () => {
    const text = `I read ${p.right} of ${p.played} real crypto charts right on FlowRadar. Try it:`;
    const url = `${location.origin.startsWith("http") && !location.hostname.includes("localhost") ? location.origin : "https://flowradar.dpdns.org"}/#/learn/practice`;
    try {
      if (navigator.share) await navigator.share({ text, url });
      else { await navigator.clipboard.writeText(`${text} ${url}`); setCopied(true); window.setTimeout(() => setCopied(false), 1500); }
    } catch { /* closed by the visitor */ }
  };

  return (
    <div className="lplay lpractice">
      <h2>{"Up or down next?"}</h2>
      <p className="muted">{"This is a real moment from a coin's past. Make your guess, then see what really happened."}</p>
      <div className="lscore">
        <span><b>{p.right}/{p.played}</b><small>{"right"}</small></span>
        <span><b>{p.played ? `${rate}%` : "0%"}</b><small>{"score"}</small></span>
        <span><b>{p.streak}</b><small>{"in a row"}</small></span>
        <span><b>{p.best}</b><small>{"best run"}</small></span>
      </div>
      <section className="card lstep">
        {err && <p className="warnline">{"Can't get a chart right now."} <button className="small" onClick={load}>{"Try again"}</button></p>}
        {!r && !err && <div className="skel" style={{ height: 300 }} />}
        {r && (
          <>
            <div className="row" style={{ gap: 10 }}>
              {done ? <><CoinIcon base={r.symbol.replace(/USDT$/, "")} size={24} /><b>{r.symbol.replace(/USDT$/, "")}</b><span className="muted small">{new Date(r.at).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}</span></>
                : <b>{"Mystery coin"}</b>}
              <span className="muted small">{TF[r.tf]}</span>
            </div>
            <Plot r={r} shown={shown} />
            {!guess ? (
              <div className="row lbtns">
                <button className="lbuy" onClick={() => pick("up")}>{"Up ▲"}</button>
                <button className="lsell" onClick={() => pick("down")}>{"Down ▼"}</button>
              </div>
            ) : done && (
              <div className="lwhy" role="status">
                <p><b className={right ? "up" : "down"}>{right ? ("Right!") : ("Not this time.")}</b>{" "}
                  {`10 candles later the price was ${Math.abs(r.move * 100).toFixed(2)}% ${r.up ? "higher" : "lower"}.`}</p>
                {r.hints.length > 0 ? (
                  <ul className="lhints">{r.hints.map((h, i) => {
                    const agreed = (h.side === "bull") === r.up;
                    return <li key={i}><span>{hintText(h)}</span><b className={agreed ? "up" : "down"}>{agreed ? ("right hint") : ("wrong hint")}</b></li>;
                  })}</ul>
                ) : <p className="small muted">{"There was no clear hint here. In real trading, skipping moments like this is fine."}</p>}
                <button className="primary lnext" onClick={load}>{"Next chart"}</button>
              </div>
            )}
          </>
        )}
      </section>
      {p.played >= 10 && <p className="small muted">{"Pure guessing gets about 50%. A high score over a few rounds can be luck."}</p>}
      <div className="row wrap" style={{ gap: 10 }}>
        {p.played >= 5 && <button className="small" onClick={share}>{copied ? ("Copied") : ("Share my score")}</button>}
        {p.played > 0 && <button className="small" onClick={resetPractice}>{"Reset score"}</button>}
        {!can && <span className="small muted">{"BTC and ETH are free. More coins with the trial or Lite."}</span>}
      </div>
    </div>
  );
}

function Plot({ r, shown }: { r: Round; shown: number }) {
  const bars = [...r.seen, ...r.next.slice(0, shown)], total = r.seen.length + r.next.length;
  const W = 760, H = 340, right = 134;
  // the hidden candles must not give the answer away through the scale, so it only grows as they appear
  const max = Math.max(...bars.map((b) => b[1])), min = Math.min(...bars.map((b) => b[2])), pad = (max - min) * 0.1;
  const near = (v: number) => v < max + pad * 3 && v > min - pad * 3;
  const lv = [...r.support.filter(near).map((v) => ({ v, up: true })), ...r.resistance.filter(near).map((v) => ({ v, up: false }))];
  const hiP = Math.max(max, ...lv.map((x) => x.v)) + pad, loP = Math.min(min, ...lv.map((x) => x.v)) - pad;
  const Y = (v: number) => 8 + ((hiP - v) / (hiP - loP)) * (H - 16);
  const step = (W - right - 10) / total, X = (i: number) => 10 + step * (i + 0.5), cut = X(r.seen.length - 0.5);

  return (
    <svg className="lplot" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={"Real candle chart"}>
      <rect x={cut} y={0} width={W - right - cut} height={H} fill="var(--paper)" opacity={0.04} />
      {shown === 0 && <text x={(cut + W - right) / 2} y={H / 2 + 14} textAnchor="middle" fontSize={44} fontWeight={800} fill="var(--text-3)">?</text>}
      {lv.map((x) => (
        <g key={`${x.up}${x.v}`} fill={x.up ? "var(--up)" : "var(--down)"} stroke="none">
          <line x1={6} x2={W - right} y1={Y(x.v)} y2={Y(x.v)} stroke={x.up ? "var(--up)" : "var(--down)"} strokeDasharray="7 6" strokeWidth={1.6} opacity={0.8} />
          <text x={W - right + 8} y={Y(x.v) + 5} className="llabel">{x.up ? ("Support") : ("Resistance")}</text>
        </g>
      ))}
      {bars.map(([o, h, l, c], i) => {
        const col = c >= o ? "var(--up)" : "var(--down)";
        return (
          <g key={i} className={i >= r.seen.length ? "lbar" : undefined}>
            <line x1={X(i)} x2={X(i)} y1={Y(h)} y2={Y(l)} stroke={col} strokeWidth={1.5} />
            <rect x={X(i) - step * 0.34} y={Y(Math.max(o, c))} width={step * 0.68} height={Math.max(1.5, Math.abs(Y(o) - Y(c)))} fill={col} />
          </g>
        );
      })}
    </svg>
  );
}
