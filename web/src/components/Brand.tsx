import type { ScannerRow } from "../types";
import { usd } from "../format";

/** The FlowRadar mark: radar rings, a sweeping beam and one buy (green) + one sell (red) blip. */
export function RadarMark({ size = 26, spin = true }: { size?: number; spin?: boolean }) {
  return (
    <svg className={`radarmark ${spin ? "spin" : ""}`} width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
      <defs>
        <linearGradient id="rm-beam" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" style={{ stopColor: "var(--paper)" }} stopOpacity="0" />
          <stop offset="1" style={{ stopColor: "var(--paper)" }} stopOpacity="0.55" />
        </linearGradient>
      </defs>
      <rect width="64" height="64" rx="16" style={{ fill: "var(--mark-bg)" }} />
      <rect x="0.75" y="0.75" width="62.5" height="62.5" rx="15.25" fill="none" style={{ stroke: "var(--hair-2)" }} strokeWidth="1.5" />
      <g fill="none" style={{ stroke: "var(--paper)" }} strokeOpacity="0.16" strokeWidth="1.4">
        <circle cx="32" cy="32" r="22" />
        <circle cx="32" cy="32" r="14" />
        <circle cx="32" cy="32" r="6" />
      </g>
      <g className="beam">
        <path d="M32 32 L54 32 A22 22 0 0 0 47.6 16.4 Z" fill="url(#rm-beam)" />
        <line x1="32" y1="32" x2="54" y2="32" style={{ stroke: "var(--paper)" }} strokeWidth="1.6" strokeLinecap="round" />
      </g>
      <circle cx="44" cy="22" r="3.4" style={{ fill: "var(--up)" }} />
      <circle cx="22" cy="43" r="2.8" style={{ fill: "var(--down)" }} />
      <circle cx="32" cy="32" r="1.8" style={{ fill: "var(--paper)" }} />
    </svg>
  );
}

/**
 * The live money radar on the home page: each blip is a real coin from the scanner.
 * Angle = coin, distance from the centre = how one-sided the flow is, size = money traded, colour = buyers or sellers.
 */
export function MoneyRadar({ rows, market }: { rows: ScannerRow[]; market: string }) {
  const top = [...rows].sort((a, b) => (b.buy_usd + b.sell_usd) - (a.buy_usd + a.sell_usd)).slice(0, 10);
  const maxVol = Math.max(1, ...top.map((r) => r.buy_usd + r.sell_usd));
  return (
    <svg className="moneyradar" viewBox="0 0 400 400" role="img" aria-label="Live money radar: the most traded coins, green where buyers lead, red where sellers lead">
      <defs>
        <radialGradient id="mr-bg" cx="50%" cy="50%" r="50%">
          <stop offset="0" style={{ stopColor: "var(--up-deep)" }} stopOpacity="0.55" />
          <stop offset="0.6" style={{ stopColor: "var(--mark-bg)" }} stopOpacity="0.2" />
          <stop offset="1" style={{ stopColor: "var(--bg)" }} stopOpacity="0" />
        </radialGradient>
        <linearGradient id="mr-beam" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" style={{ stopColor: "var(--up)" }} stopOpacity="0" />
          <stop offset="1" style={{ stopColor: "var(--up)" }} stopOpacity="0.28" />
        </linearGradient>
      </defs>
      <circle cx="200" cy="200" r="196" fill="url(#mr-bg)" />
      <g fill="none" style={{ stroke: "var(--paper)" }} strokeOpacity="0.09">
        {[190, 142, 95, 48].map((r) => <circle key={r} cx="200" cy="200" r={r} />)}
        <line x1="10" y1="200" x2="390" y2="200" />
        <line x1="200" y1="10" x2="200" y2="390" />
      </g>
      <g className="sweep">
        <path d="M200 200 L390 200 A190 190 0 0 0 334.4 65.6 Z" fill="url(#mr-beam)" />
        <line x1="200" y1="200" x2="390" y2="200" style={{ stroke: "var(--up)" }} strokeOpacity="0.7" strokeWidth="1.5" />
      </g>
      {top.map((r, i) => {
        const total = r.buy_usd + r.sell_usd;
        const lean = total ? (r.buy_usd - r.sell_usd) / total : 0; // -1 .. 1
        const ang = (i / Math.max(1, top.length)) * Math.PI * 2 - Math.PI / 2;
        const dist = 40 + (1 - Math.min(1, Math.abs(lean) * 2.2)) * 130; // strong one-sided flow = close to the centre
        const x = 200 + Math.cos(ang) * dist, y = 200 + Math.sin(ang) * dist;
        const rad = 5 + Math.sqrt(total / maxVol) * 13;
        const buy = lean >= 0;
        return (
          <a key={r.symbol} href={`#/coin/${market}/${r.symbol}`} className="blip">
            <title>{`${r.base}: bought ${usd(r.buy_usd)}, sold ${usd(r.sell_usd)}`}</title>
            <circle cx={x} cy={y} r={rad + 7} style={{ fill: buy ? "var(--up)" : "var(--down)" }} opacity="0.12" />
            <circle cx={x} cy={y} r={rad} style={{ fill: buy ? "var(--up)" : "var(--down)" }} />
            <text x={x} y={y + rad + 15} textAnchor="middle" className="blipl">{r.base}</text>
          </a>
        );
      })}
      <circle cx="200" cy="200" r="4" style={{ fill: "var(--paper)" }} />
    </svg>
  );
}
