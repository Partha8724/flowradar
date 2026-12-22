import { useEffect, useState } from "react";

export type Bar = [number, number, number, number]; // open, high, low, close
export type Kind = "up" | "down" | "warn" | "liq" | "info";
export interface Drawing {
  bars: Bar[];
  lines?: { p: number; label: string; kind: Kind }[];
  zones?: { lo: number; hi: number; from: number; label: string; kind: Kind }[];
  marks?: { i: number; side: "up" | "down"; label: string }[];
  ma?: { n: number; kind: Kind; label: string }[];
  focus?: number[]; // the candles this step is about; the others are dimmed
  vol?: number[]; // one bar under each candle, 0 to 100
  rsi?: boolean;
}
const COL: Record<Kind, string> = { up: "var(--up)", down: "var(--down)", warn: "var(--warn)", liq: "var(--liq)", info: "var(--ema-fast)" };

/** Candles from closing prices: each one opens where the last one closed. */
export function path(closes: number[], wick = 2): Bar[] {
  return closes.slice(1).map((c, i) => {
    const o = closes[i];
    const w = wick * (0.6 + ((i * 7) % 5) / 5); // uneven wicks, the same every time
    return [o, Math.max(o, c) + w, Math.min(o, c) - w * 0.8, c];
  });
}

/** Moving average of the closes; null until there are n of them. */
export function average(bars: Bar[], n: number): (number | null)[] {
  return bars.map((_, i) => (i < n - 1 ? null : bars.slice(i - n + 1, i + 1).reduce((a, b) => a + b[3], 0) / n));
}

/** RSI over n candles (Wilder's smoothing), null until there is enough history. */
export function rsiOf(bars: Bar[], n = 6): (number | null)[] {
  const out: (number | null)[] = [];
  let g = 0, l = 0;
  bars.forEach((b, i) => {
    const d = i ? b[3] - bars[i - 1][3] : 0;
    if (i <= n) { g += Math.max(d, 0) / n; l += Math.max(-d, 0) / n; }
    else { g = (g * (n - 1) + Math.max(d, 0)) / n; l = (l * (n - 1) + Math.max(-d, 0)) / n; }
    out.push(i < n ? null : l === 0 ? 100 : 100 - 100 / (1 + g / l));
  });
  return out;
}

/** A small candle chart that draws itself one candle at a time. */
export default function Draw({ d, height = 280 }: { d: Drawing; height?: number }) {
  const still = typeof matchMedia !== "undefined" && matchMedia("(prefers-reduced-motion: reduce)").matches;
  const n = d.bars.length;
  const [shown, setShown] = useState(still ? n : 0);
  const [run, setRun] = useState(0);
  useEffect(() => {
    if (still) { setShown(n); return; }
    setShown(0);
    let k = 0;
    const iv = window.setInterval(() => { k += 1; setShown(k); if (k >= n) window.clearInterval(iv); }, Math.min(160, 1800 / n));
    return () => window.clearInterval(iv);
  }, [d, n, run, still]);

  const W = 640, H = height, rsiH = d.rsi ? 110 : 0, volH = d.vol ? 84 : 0, plot = H - rsiH - volH, right = Math.max(110, 14 + 12 * Math.max(0, ...[...(d.lines ?? []), ...(d.zones ?? []), ...(d.ma ?? [])].map((x) => x.label.length))); // room for the longest name on a phone
  const all = [...d.bars.flatMap((b) => [b[1], b[2]]), ...(d.lines ?? []).map((l) => l.p), ...(d.zones ?? []).flatMap((z) => [z.lo, z.hi])];
  const max = Math.max(...all), min = Math.min(...all), pad = (max - min) * 0.12 || 1;
  const roomUp = (d.marks ?? []).some((m) => m.side !== "up") ? 26 : 0, roomLow = (d.marks ?? []).some((m) => m.side === "up") ? 30 : 0;
  const Y = (v: number) => 10 + roomUp + ((max + pad - v) / (max - min + 2 * pad)) * (plot - 20 - roomUp - roomLow);
  const step = (W - right - 16) / n, cw = Math.max(5, Math.min(26, step * 0.62));
  const X = (i: number) => 16 + step * (i + 0.5);
  const ready = shown >= n;
  const poly = (v: (number | null)[], y: (x: number) => number) => v.map((x, i) => (x === null || i >= shown ? "" : `${X(i)},${y(x)}`)).filter(Boolean).join(" ");
  const RY = (v: number) => plot + 8 + (1 - v / 100) * (rsiH - 14);

  return (
    <button type="button" className="ldraw" onClick={() => setRun((r) => r + 1)} aria-label={"Play the drawing again"}>
      <svg viewBox={`0 0 ${W} ${H}`} role="img">
        {(d.zones ?? []).map((z, k) => shown > z.from && (
          <g key={k} className="lfade">
            <rect x={X(z.from) - step / 2} y={Y(z.hi)} width={W - right - X(z.from) + step / 2} height={Math.max(4, Y(z.lo) - Y(z.hi))} rx={4} fill={COL[z.kind]} opacity={0.16} />
            <text x={W - right + 8} y={(Y(z.hi) + Y(z.lo)) / 2 + 5} fill={COL[z.kind]} className="llabel">{z.label}</text>
          </g>
        ))}
        {(d.lines ?? []).map((l, k) => (
          <g key={k} className="lfade" opacity={ready ? 1 : 0}>
            <line x1={12} x2={W - right} y1={Y(l.p)} y2={Y(l.p)} stroke={COL[l.kind]} strokeWidth={2} strokeDasharray="7 6" />
            <text x={W - right + 8} y={Y(l.p) + 5} fill={COL[l.kind]} className="llabel">{l.label}</text>
          </g>
        ))}
        {d.bars.slice(0, shown).map(([o, h, l, c], i) => {
          const col = c >= o ? "var(--up)" : "var(--down)";
          return (
            <g key={i} opacity={d.focus && ready && !d.focus.includes(i) ? 0.28 : 1} className="lbar">
              <line x1={X(i)} x2={X(i)} y1={Y(h)} y2={Y(l)} stroke={col} strokeWidth={2} />
              <rect x={X(i) - cw / 2} y={Y(Math.max(o, c))} width={cw} height={Math.max(2.5, Math.abs(Y(o) - Y(c)))} rx={2} fill={col} />
            </g>
          );
        })}
        {(d.ma ?? []).map((m, k) => {
          const v = average(d.bars, m.n), lastV = v[n - 1];
          return (
            <g key={k}>
              <polyline points={poly(v, Y)} fill="none" stroke={COL[m.kind]} strokeWidth={3} strokeLinejoin="round" />
              {ready && lastV !== null && <text x={W - right + 8} y={Y(lastV) + 5} fill={COL[m.kind]} className="llabel">{m.label}</text>}
            </g>
          );
        })}
        {ready && (d.marks ?? []).map((m, k) => {
          const b = d.bars[m.i], up = m.side === "up";
          const y = up ? Y(b[2]) + 16 : Y(b[1]) - 10;
          const x = Math.min(Math.max(X(m.i), 60), W - right - 30);
          return (
            <g key={k} className="lfade" fill={up ? "var(--up)" : "var(--down)"}>
              <path d={up ? `M${X(m.i) - 6} ${y} h12 l-6 -9z` : `M${X(m.i) - 6} ${y} h12 l-6 9z`} />
              <text x={x} y={up ? y + 20 : y - 9} textAnchor="middle" className="llabel">{m.label}</text>
            </g>
          );
        })}
        {d.vol?.slice(0, shown).map((v, i) => (
          <rect key={`v${i}`} className="lbar" x={X(i) - cw / 2} width={cw} y={H - 6 - (v / 100) * (volH - 16)} height={(v / 100) * (volH - 16)} rx={2}
            fill={d.bars[i][3] >= d.bars[i][0] ? "var(--up)" : "var(--down)"} opacity={d.focus && ready && !d.focus.includes(i) ? 0.2 : 0.55} />
        ))}
        {d.vol && <text x={W - right + 8} y={H - volH / 2 + 8} className="llabel" fill="var(--text-3)">Volume</text>}
        {d.rsi && (
          <g>
            {[70, 30].map((v) => <g key={v}><line x1={12} x2={W - right} y1={RY(v)} y2={RY(v)} stroke={v === 70 ? "var(--down)" : "var(--up)"} strokeDasharray="4 5" opacity={0.6} />
              <text x={W - right + 8} y={RY(v) + 4} className="llabel" fill="var(--text-3)">{v === 70 ? "RSI 70" : "RSI 30"}</text></g>)}
            <polyline points={poly(rsiOf(d.bars), RY)} fill="none" stroke="var(--ema-rsi)" strokeWidth={2.5} strokeLinejoin="round" />
          </g>
        )}
      </svg>
    </button>
  );
}
