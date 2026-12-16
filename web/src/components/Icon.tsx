/** Small line icons (stroke = currentColor) so the UI never depends on emoji fonts. */
const P: Record<string, JSX.Element> = {
  bell: <path d="M6 8a6 6 0 1 1 12 0c0 7 3 8 3 8H3s3-1 3-8M10 20a2 2 0 0 0 4 0" />,
  belloff: <path d="M8.7 3.9A6 6 0 0 1 18 8c0 3.3.7 5.3 1.4 6.5M17 17H3s3-1 3-8c0-.6.1-1.2.3-1.8M10 20a2 2 0 0 0 4 0M3 3l18 18" />,
  lock: <><rect x="5" y="11" width="14" height="10" rx="2" /><path d="M8 11V8a4 4 0 0 1 8 0v3" /></>,
  check: <path d="m5 12 5 5 9-10" />,
  checkcircle: <><circle cx="12" cy="12" r="9" /><path d="m8 12 3 3 5-6" /></>,
  spark: <path d="M13 3 5 14h6l-1 7 8-11h-6l1-7Z" />,
  layers: <path d="m12 3 9 5-9 5-9-5 9-5ZM3 13l9 5 9-5" />,
  trophy: <path d="M8 4h8v5a4 4 0 0 1-8 0V4ZM8 6H4a3 3 0 0 0 4 4M16 6h4a3 3 0 0 1-4 4M12 13v4M8 21h8M9 17h6" />,
  wall: <path d="M3 6h18M3 12h18M3 18h18M8 6v6M16 6v6M12 12v6M6 12v6M18 12v6" />,
  trend: <path d="m3 17 6-6 4 4 8-8M15 7h6v6" />,
  trenddown: <path d="m3 7 6 6 4-4 8 8M15 17h6v-6" />,
  levels: <path d="M3 6h18M3 18h18M6 12h12" strokeDasharray="2 3" />,
  candle: <path d="M8 3v4M8 15v6M16 5v3M16 17v2M6 7h4v8H6zM14 8h4v9h-4z" />,
  gauge: <path d="M4 18a8 8 0 1 1 16 0M12 18l4-6M12 18h.01" />,
  flow: <path d="M4 8h13l-3-3M20 16H7l3 3" />,
  volume: <path d="M5 20V12M10 20V6M15 20v-9M20 20V9" />,
  chip: <><rect x="6" y="6" width="12" height="12" rx="2" /><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4M10 10h4v4h-4z" /></>,
  flame: <path d="M12 21c4 0 7-3 7-7 0-5-5-7-5-11-3 2-4 5-4 7-1-1-2-2-2-4-2 2-3 4-3 8 0 4 3 7 7 7Z" />,
  coins: <><ellipse cx="9" cy="7" rx="6" ry="3" /><path d="M3 7v5c0 1.7 2.7 3 6 3s6-1.3 6-3V7M3 12v5c0 1.7 2.7 3 6 3 1.6 0 3-.3 4-.8" /><ellipse cx="17" cy="14" rx="4" ry="2" /><path d="M13 14v4c0 1.1 1.8 2 4 2s4-.9 4-2v-4" /></>,
  arrowup: <path d="M12 19V5M6 11l6-6 6 6" />,
  arrowdown: <path d="M12 5v14M6 13l6 6 6-6" />,
  reset: <path d="M4 12a8 8 0 1 0 2.3-5.7M4 4v4h4" />,
  close: <path d="M6 6l12 12M18 6 6 18" />,
  help: <><circle cx="12" cy="12" r="9" /><path d="M9.6 9.3a2.5 2.5 0 0 1 4.8.9c0 1.7-2.4 2.2-2.4 3.6M12 17h.01" /></>,
  mail: <><rect x="3" y="5" width="18" height="14" rx="2" /><path d="m3.5 6.5 8.5 6.5 8.5-6.5" /></>,
  send: <path d="M21 3 3 10.5l7 2.5 2.5 7L21 3ZM10 13l4.5-4.5" />,
  shield: <path d="M12 3 5 6v5c0 4.5 3 8.3 7 10 4-1.7 7-5.5 7-10V6l-7-3Z" />,
  expand: <path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" />,
  shrink: <path d="M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5" />,
};

export function Icon({ name, size, className, title }: { name: keyof typeof P | string; size?: number; className?: string; title?: string }) {
  return (
    <svg className={`ico ${className ?? ""}`} viewBox="0 0 24 24" width={size ?? "1em"} height={size ?? "1em"} fill="none" stroke="currentColor"
      strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" aria-hidden={title ? undefined : true} role={title ? "img" : undefined}>
      {title && <title>{title}</title>}
      {P[name] ?? P.spark}
    </svg>
  );
}

/** Rank number in a small disc: 1 gold, 2 silver, 3 bronze. */
export function Rank({ n }: { n: number }) {
  return <span className={`rank r${n}`}>{n}</span>;
}
