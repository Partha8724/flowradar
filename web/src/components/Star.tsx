import { toggleStar, useWatchlist } from "../watchlist";

/** Star / unstar a coin for "My coins". Stops the click from opening the row. */
export default function Star({ base, size = 16 }: { base: string; size?: number }) {
  const on = useWatchlist().includes(base.toUpperCase());
  return (
    <button type="button" className={`star ${on ? "on" : ""}`} aria-pressed={on} aria-label={on ? `Remove ${base} from my coins` : `Add ${base} to my coins`}
      title={on ? "In my coins" : "Add to my coins"} onClick={(e) => { e.preventDefault(); e.stopPropagation(); toggleStar(base); }}>
      <svg viewBox="0 0 24 24" width={size} height={size} aria-hidden fill={on ? "currentColor" : "none"} stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round">
        <path d="m12 3.5 2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8-4.3-4.1 5.9-.9L12 3.5Z" />
      </svg>
    </button>
  );
}
