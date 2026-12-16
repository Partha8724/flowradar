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
