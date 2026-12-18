import { useId } from "react";

/** The FlowRadar logo: three rising candles (the last one green) inside a faint radar ring, on a graphite tile.
 * The same design as web/public/icon.svg and the app icon (web/scripts/brand/make_brand.py makes those files). */
export function RadarMark({ size = 26 }: { size?: number; spin?: boolean }) {
  const id = useId().replace(/:/g, "");
  return (
    <svg className="radarmark" width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
      <defs>
        <linearGradient id={`${id}t`} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#1c1f26" /><stop offset="1" stopColor="#07080a" /></linearGradient>
        <linearGradient id={`${id}u`} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#3ee09a" /><stop offset="1" stopColor="#16a866" /></linearGradient>
        <radialGradient id={`${id}g`} cx="0.68" cy="0.3" r="0.6"><stop offset="0" stopColor="#1fc77e" stopOpacity=".22" /><stop offset="1" stopColor="#1fc77e" stopOpacity="0" /></radialGradient>
      </defs>
      <rect width="64" height="64" rx="15" fill={`url(#${id}t)`} />
      <rect width="64" height="64" rx="15" fill={`url(#${id}g)`} />
      <rect x=".75" y=".75" width="62.5" height="62.5" rx="14.25" fill="none" stroke="#fff" strokeOpacity=".1" strokeWidth="1.5" />
      <circle cx="32" cy="32" r="22" fill="none" stroke="#fff" strokeOpacity=".09" strokeWidth="2" />
      <g strokeLinecap="round" strokeWidth="2.4">
        <line x1="20" y1="34" x2="20" y2="48" stroke="#fff" strokeOpacity=".45" /><rect x="16" y="37" width="8" height="8" rx="2" fill="#fff" fillOpacity=".5" />
        <line x1="32" y1="23" x2="32" y2="47" stroke="#fff" strokeOpacity=".85" /><rect x="28" y="27" width="8" height="15" rx="2" fill="#fff" fillOpacity=".9" />
        <line x1="44" y1="11" x2="44" y2="45" stroke="#3ee09a" /><rect x="40" y="15" width="8" height="24" rx="2" fill={`url(#${id}u)`} />
      </g>
    </svg>
  );
}
