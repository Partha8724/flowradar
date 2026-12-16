export function usd(v: number | undefined | null, sign = false): string {
  if (v === undefined || v === null || Number.isNaN(v)) return "—";
  const s = sign && v > 0 ? "+" : v < 0 ? "−" : "";
  const a = Math.abs(v);
  let out: string;
  if (a >= 1e9) out = (a / 1e9).toFixed(2) + "B";
  else if (a >= 1e6) out = (a / 1e6).toFixed(2) + "M";
  else if (a >= 1e3) out = (a / 1e3).toFixed(1) + "K";
  else out = a.toFixed(0);
  return `${s}$${out}`;
}

export function price(v: number | undefined | null): string {
  if (v === undefined || v === null || !v) return "—";
  const a = Math.abs(v);
  const d = a >= 1000 ? 2 : a >= 10 ? 3 : a >= 1 ? 4 : a >= 0.01 ? 5 : 8;
  return v.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
}

export function pct(v: number | undefined | null, digits = 2): string {
  if (v === undefined || v === null || Number.isNaN(v)) return "—";
  return `${v > 0 ? "+" : ""}${v.toFixed(digits)}%`;
}

export function time(ms: number): string {
  return new Date(ms).toLocaleTimeString("en-GB", { hour12: false });
}

export function qty(v: number): string {
  if (!v) return "0";
  if (v < 0) return "−" + qty(-v);
  if (v >= 1e9) return (v / 1e9).toFixed(2) + "B";
  if (v >= 1e6) return (v / 1e6).toFixed(2) + "M";
  if (v >= 1e3) return (v / 1e3).toFixed(2) + "K";
  if (v >= 1) return v.toFixed(3);
  return v.toPrecision(3);
}

/** "1 coin", "3 coins", "1 trade" - the plural word is the singular + "s" unless given. */
export function plural(n: number, one: string, many?: string): string {
  return `${n.toLocaleString()} ${n === 1 ? one : many ?? one + "s"}`;
}

/** Data words come in capitals from the exchange (LONG, SELL, HOLD); show them in sentence case. */
export function word(v: string | undefined | null): string {
  if (!v) return "";
  return v.charAt(0).toUpperCase() + v.slice(1).toLowerCase();
}

/** "Collecting, 12 of 60 min" for a window the server does not have full data for yet. */
export function collectingText(c?: [number, number]): string {
  return c ? `Collecting, ${c[0]} of ${c[1]} min` : "";
}
