import { useEffect, useRef, useState } from "react";
import { live, useLive } from "../store";
import { time, usd } from "../format";
import { tok, tokA } from "../theme";
import type { FlowTrade } from "../types";
import { assignSlots, direction, dotRadius, freshness, layout, type Node } from "../moneyFlow";
import CoinIcon from "./CoinIcon";

interface Dot { sym: string; dir: "in" | "out"; r: number; t0: number; color: string }
const TRAVEL_MS = 1500;

function reducedMotion(): boolean {
  return typeof window !== "undefined" && !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}

/**
 * Live big money on Binance: every dot is one real trade bigger than that coin's whale size, drawn the moment
 * the server sees it. Green dots go into a coin (big buyers), red dots come out (big sellers).
 */
export default function MoneyFlow({ compact = false }: { compact?: boolean }) {
  const flow = useLive((s) => s.flow);
  const flowAt = useLive((s) => s.flowAt);
  const status = useLive((s) => s.status);
  const [, tick] = useState(0);
  const [recent, setRecent] = useState<FlowTrade[]>([]);
  const wrap = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const dots = useRef<Dot[]>([]);
  const pulses = useRef(new Map<string, number>());
  const slots = useRef(new Map<string, number>());
  const nodes = useRef<Node[]>([]);
  const size = useRef({ w: 600, h: compact ? 260 : 360 });
  const nSlots = compact ? 8 : 10;

  useEffect(() => {
    live.watchFlow(true);
    const iv = window.setInterval(() => tick((n) => n + 1), 2000); // keeps the "live / last update" line honest
    return () => {
      live.watchFlow(false);
      window.clearInterval(iv);
    };
  }, []);

  // real trades -> dots
  useEffect(() => live.onFlowTrades((trades) => {
    setRecent((r) => [...trades.slice().reverse(), ...r].slice(0, compact ? 4 : 8));
    if (reducedMotion() || document.visibilityState !== "visible") return;
    const now = performance.now();
    trades.forEach((t, i) => {
      if (!slots.current.has(t.s)) return;
      dots.current.push({ sym: t.s, dir: direction(t), r: dotRadius(t.usd), t0: now + i * 90, color: tok(t.side === "BUY" ? "up" : "down") });
    });
    if (dots.current.length > 120) dots.current.splice(0, dots.current.length - 120);
  }), [compact]);

  // coins on the ring
  const rows = (flow?.rows ?? []).slice(0, nSlots);
  slots.current = assignSlots(slots.current, rows.map((r) => r.symbol), nSlots);
  nodes.current = layout(rows, slots.current, nSlots, size.current.w, size.current.h);

  // canvas: size + draw loop
  useEffect(() => {
    const el = canvas.current, box = wrap.current;
    if (!el || !box) return;
    const ctx = el.getContext("2d");
    if (!ctx) return;
    let raf = 0;
    const resize = () => {
      const w = Math.max(280, box.clientWidth);
      const h = compact ? 260 : Math.min(400, Math.max(300, w * 0.5));
      size.current = { w, h };
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      el.width = w * dpr;
      el.height = h * dpr;
      el.style.width = `${w}px`;
      el.style.height = `${h}px`;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      tick((n) => n + 1);
    };
    resize();
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(resize) : null;
    ro?.observe(box);
    const draw = () => {
      const { w, h } = size.current;
      const cx = w / 2, cy = h / 2;
      const now = performance.now();
      ctx.clearRect(0, 0, w, h);
      // spokes
      ctx.lineWidth = 1;
      for (const n of nodes.current) {
        ctx.strokeStyle = tokA("text-3", 0.18);
        ctx.beginPath();
        ctx.moveTo(cx, cy);
        ctx.lineTo(n.x, n.y);
        ctx.stroke();
      }
      // hub
      ctx.fillStyle = tok("surface-3");
      ctx.strokeStyle = tok("hair-2");
      ctx.beginPath();
      ctx.arc(cx, cy, 30, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = tok("text-2");
      ctx.font = "600 11px Inter Variable, Inter, system-ui, sans-serif";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText("Binance", cx, cy - 6);
      ctx.fillStyle = tok("text-3");
      ctx.font = "500 9px Inter Variable, Inter, system-ui, sans-serif";
      ctx.fillText("big trades", cx, cy + 7);
      // dots travelling along a spoke
      const byName = new Map(nodes.current.map((n) => [n.symbol, n]));
      dots.current = dots.current.filter((d) => {
        const n = byName.get(d.sym);
        if (!n) return false;
        const p = (now - d.t0) / TRAVEL_MS;
        if (p < 0) return true;
        if (p >= 1) {
          if (d.dir === "in") pulses.current.set(d.sym, now);
          return false;
        }
        const e = p < 0.5 ? 2 * p * p : 1 - Math.pow(-2 * p + 2, 2) / 2;
        const [ax, ay, bx, by] = d.dir === "in" ? [cx, cy, n.x, n.y] : [n.x, n.y, cx, cy];
        const x = ax + (bx - ax) * e, y = ay + (by - ay) * e;
        ctx.fillStyle = d.color;
        ctx.globalAlpha = 0.25;
        ctx.beginPath();
        ctx.arc(x, y, d.r * 2.2, 0, Math.PI * 2);
        ctx.fill();
        ctx.globalAlpha = 1;
        ctx.beginPath();
        ctx.arc(x, y, d.r, 0, Math.PI * 2);
        ctx.fill();
        return true;
      });
      // coins
      for (const n of nodes.current) {
        const buy = n.buyShare >= 0.5;
        const strength = Math.min(1, Math.abs(n.buyShare - 0.5) * 2.5);
        const pulse = pulses.current.get(n.symbol);
        if (pulse && now - pulse < 600) {
          const k = (now - pulse) / 600;
          ctx.strokeStyle = tokA("up", 0.6 * (1 - k));
          ctx.lineWidth = 2;
          ctx.beginPath();
          ctx.arc(n.x, n.y, n.r + 4 + k * 12, 0, Math.PI * 2);
          ctx.stroke();
        }
        ctx.fillStyle = tok("surface-2");
        ctx.beginPath();
        ctx.arc(n.x, n.y, n.r, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = tokA(buy ? "up" : "down", 0.12 + 0.4 * strength);
        ctx.fill();
        ctx.lineWidth = 1.5;
        ctx.strokeStyle = tokA(buy ? "up" : "down", 0.5 + 0.5 * strength);
        ctx.stroke();
        ctx.fillStyle = tok("text");
        ctx.font = "600 11px Inter Variable, Inter, system-ui, sans-serif";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(n.base, n.x, n.y);
        ctx.fillStyle = tok("text-3");
        ctx.font = "500 10px Inter Variable, Inter, system-ui, sans-serif";
        ctx.fillText(usd(n.gross), n.x, n.y + n.r + 10);
      }
      raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);
    return () => {
      cancelAnimationFrame(raf);
      ro?.disconnect();
    };
  }, [compact]);

  const state = status === "offline" ? "offline" : freshness(flowAt, Date.now());
  const empty = !!flow && flow.rows.length === 0;
  const totals = (flow?.rows ?? []).reduce((a, r) => ({ buy: a.buy + r.buy_usd, sell: a.sell + r.sell_usd }), { buy: 0, sell: 0 });

  return (
    <section className={`card moneyflow ${compact ? "compact" : ""}`} aria-label="Big money on Binance, live">
      <div className="row between mfhead">
        <div>
          <h3>Big money, live</h3>
          <p className="muted small">Real trades on Binance bigger than each coin's whale size, the moment they happen.</p>
        </div>
        <LiveBadge state={state} at={flowAt} />
      </div>
      {state === "offline" && <div className="warnline small">Can't reach the FlowRadar server right now. Retrying; nothing below is updating.</div>}
      <div ref={wrap} className="mfcanvas">
        <canvas ref={canvas} aria-hidden="true" />
        {!flow && state !== "offline" && <div className="mfover muted small">Connecting to the live trade feed…</div>}
        {empty && <div className="mfover muted small">No big trades in the last 15 minutes yet. A dot appears the moment one happens.</div>}
      </div>
      {flow && flow.rows.length > 0 && (
        <div className="row between small mftotals">
          <span className="muted">Last 15 min{flow.from > flow.ts - 15 * 60_000 + 60_000 ? ` (since ${time(flow.from)})` : ""}:</span>
          <span><b className="up">{usd(totals.buy)}</b> big buys, <b className="down">{usd(totals.sell)}</b> big sells</span>
        </div>
      )}
      {!compact && flow && flow.rows.length > 0 && (
        <div className="tablewrap mftable">
          <table className="grid">
            <thead><tr><th className="left">Coin</th><th>Big buys (in)</th><th>Big sells (out)</th><th>Net</th><th>Trades</th></tr></thead>
            <tbody>
              {flow.rows.map((r) => (
                <tr key={r.symbol} onClick={() => (location.hash = `#/coin/spot/${r.symbol}`)}>
                  <td className="left"><span className="coincell"><CoinIcon base={r.base} size={22} /><b>{r.base}</b></span></td>
                  <td className="num up">{usd(r.buy_usd)}</td>
                  <td className="num down">{usd(r.sell_usd)}</td>
                  <td className={`num ${r.net_usd >= 0 ? "up" : "down"}`}><b>{usd(r.net_usd, true)}</b></td>
                  <td className="num">{r.count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {recent.length > 0 && (
        <ul className="mfticker small" aria-live="polite">
          {recent.map((t) => (
            <li key={`${t.t}${t.s}${t.side}${t.usd}`}>
              <span className="muted">{time(t.t)}</span> <b>{t.s.replace(/USDT$/, "")}</b>{" "}
              <span className={t.side === "BUY" ? "up" : "down"}>big {t.side === "BUY" ? "buy" : "sell"} {usd(t.usd)}</span>
              <span className="muted"> {t.m === "spot" ? "spot" : "futures"}</span>
            </li>
          ))}
        </ul>
      )}
      {flow && flow.locked > 0 && (
        <p className="small muted">Big trades on {flow.locked} more {flow.locked === 1 ? "coin" : "coins"} are hidden. <a href="#/pricing">All coins come with the Lite plan.</a></p>
      )}
      <details className="small muted mfhow">
        <summary>How to read this</summary>
        <p>Each dot is one executed trade on Binance bigger than that coin's whale size. A green dot moves into a coin: a big buyer paid for it. A red dot moves out of a coin: a big seller sold it. Circle size is the big-trade money in that coin over the last 15 minutes; its colour shows whether buyers or sellers had more.</p>
        <p>Exchange data shows each trade, not where the money goes next, so no dot jumps from one coin to another. This is market data, not advice.</p>
      </details>
      {compact && <a className="small" href="#/whales/bigtraders">Open the big traders panel</a>}
    </section>
  );
}

export function LiveBadge({ state, at }: { state: "live" | "stale" | "none" | "offline"; at: number }) {
  if (state === "live") return <span className="livebadge on"><i />Live</span>;
  if (state === "none") return <span className="livebadge">Connecting…</span>;
  return <span className="livebadge off">{state === "offline" ? "Offline" : "Paused"}{at ? `, last update ${time(at)}` : ""}</span>;
}
