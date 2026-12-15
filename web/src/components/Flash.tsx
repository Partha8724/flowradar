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
  const known: Record<string, string> = {
    BTC: "#f7931a", ETH: "#627eea", XRP: "#346aa9", SOL: "#9945ff", BNB: "#f0b90b", DOGE: "#c2a633",
    ADA: "#0033ad", TRX: "#ef0027", LINK: "#2a5ada", AVAX: "#e84142", DOT: "#e6007a", LTC: "#345d9d",
    XAU: "#d4af37", XAG: "#a8a9ad", PAXG: "#d4af37", SUI: "#4da2ff", TON: "#0098ea", SHIB: "#ffa409",
  };
  for (const k of Object.keys(known)) if (base.startsWith(k) || base.endsWith(k)) return known[k];
  let h = 0;
  for (const c of base) h = (h * 31 + c.charCodeAt(0)) % 360;
  return `hsl(${h} 55% 42%)`;
}
