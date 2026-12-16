import { useEffect, useRef, useState } from "react";

/** Text that briefly glows green/red when its value goes up/down. */
export function FlashNum({ value, text, className = "" }: { value: number; text: string; className?: string }) {
  const prev = useRef(value);
  const [dir, setDir] = useState<"" | "up" | "down">("");
  const [n, setN] = useState(0);
  useEffect(() => {
    if (value !== prev.current && Number.isFinite(value) && Number.isFinite(prev.current)) {
      setDir(value > prev.current ? "up" : "down");
      setN((x) => x + 1);
    }
    prev.current = value;
  }, [value]);
  return (
    <span key={n} className={`${className} ${dir ? `tflash-${dir}` : ""}`}>
      {text}
    </span>
  );
}

/** Stable, pleasant colour for a coin avatar. */
export function avatarColor(base: string): string {
  const known = ["BTC", "ETH", "XRP", "SOL", "BNB", "DOGE", "ADA", "TRX", "LINK", "AVAX", "DOT", "LTC", "XAU", "XAG", "PAXG", "SUI", "TON", "SHIB"];
  for (const k of known) if (base.startsWith(k) || base.endsWith(k)) return `var(--coin-${k.toLowerCase()})`; // brand colours live in styles.css :root
  let h = 0;
  for (const c of base) h = (h * 31 + c.charCodeAt(0)) % 360;
  return `hsl(${h} var(--avatar-sat) var(--avatar-light))`;
}
