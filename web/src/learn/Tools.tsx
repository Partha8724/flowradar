import { useState } from "react";

/** Push the price up and down yourself and watch one candle take shape. */
export function BuildCandle() {
  const [ps, setPs] = useState<number[]>([50]);
  const push = (d: number) => setPs((p) => [...p, Math.min(96, Math.max(4, p[p.length - 1] + d))]);
  const o = ps[0], c = ps[ps.length - 1], h = Math.max(...ps), l = Math.min(...ps);
  const H = 260, Y = (v: number) => 14 + (1 - v / 100) * (H - 28);
  const col = c >= o ? "var(--up)" : "var(--down)";
  const body = Math.abs(c - o), low = Math.min(o, c) - l, top = h - Math.max(o, c);
  const says = ps.length === 1 ? ("Press the buttons below and watch the candle form.")
    : low >= 2 * Math.max(body, 4) && low > top ? ("Long lower wick: sellers pushed the price down, but buyers brought it back up.")
    : top >= 2 * Math.max(body, 4) && top > low ? ("Long upper wick: buyers pushed the price up, but sellers knocked it back down.")
    : body < 4 ? ("Almost no body: buyers and sellers ended even.")
    : c > o ? ("Green candle: the price closed above where it opened. Buyers won.")
    : ("Red candle: the price closed below where it opened. Sellers won.");
  const names: [number, string][] = [[h, "High"], [o, "Open"], [c, "Close"], [l, "Low"]];
  // keep the four names readable when the prices are close together
  const ys = names.map(([v, name], i) => ({ y: Y(v), i, name })).sort((a, b) => a.y - b.y || a.i - b.i);
  for (let i = 1; i < ys.length; i++) ys[i].y = Math.max(ys[i].y, ys[i - 1].y + 26);
  const over = Math.max(0, ys[3].y - (H - 6));
  const pts = ps.slice(-40);
  return (
    <div className="lbuild">
      <svg viewBox={`0 0 640 ${H}`} role="img" aria-label={says}>
        <polyline points={pts.map((v, i) => `${20 + i * (270 / Math.max(12, pts.length))},${Y(v)}`).join(" ")} fill="none" stroke="var(--text-3)" strokeWidth={2.5} strokeLinejoin="round" />
        <g className="lgrow">
          <line x1={400} x2={400} y1={Y(h)} y2={Y(l)} stroke={col} strokeWidth={4} strokeLinecap="round" />
          <rect x={372} y={Y(Math.max(o, c))} width={56} height={Math.max(4, Y(Math.min(o, c)) - Y(Math.max(o, c)))} rx={5} fill={col} />
        </g>
        {ys.map((r) => <text key={r.i} x={446} y={r.y - over + 5} className="llabel" fill="var(--text-2)">{r.name}</text>)}
      </svg>
      <div className="row lbtns">
        <button className="lbuy" onClick={() => push(9)}>{"Buy ▲"}</button>
        <button className="lsell" onClick={() => push(-9)}>{"Sell ▼"}</button>
        <button onClick={() => setPs([50])}>{"New candle"}</button>
      </div>
      <p className="lsays" aria-live="polite">{says}</p>
    </div>
  );
}

/** What ten losing trades in a row leave you with, at the risk you choose. */
export const leftAfter = (riskPct: number, losses: number) => 100 * Math.pow(1 - riskPct / 100, losses);
export function RiskTool() {
  const [r, setR] = useState(2);
  const left = leftAfter(r, 10);
  return (
    <div className="lbuild">
      <div className="lrisk">
        {Array.from({ length: 11 }, (_, i) => {
          const v = leftAfter(r, i);
          return <span key={i}><i style={{ transform: `scaleY(${v / 100})`, background: v > 75 ? "var(--up)" : v > 45 ? "var(--warn)" : "var(--down)" }} /><small>{i}</small></span>;
        })}
      </div>
      <label className="lslide">
        <span>{"Risk on each trade"}: <b>{r}%</b></span>
        <input type="range" min={1} max={20} value={r} onChange={(e) => setR(Number(e.target.value))} />
      </label>
      <p className="lsays" aria-live="polite">{`After 10 losses in a row, $${left.toFixed(0)} of $100 is left.`}</p>
    </div>
  );
}
