/**
 * Colours for canvas and chart code, read from the design tokens in styles.css (:root).
 * One palette for the whole site: change a token there and the charts follow.
 */
const cache = new Map<string, string>();

/** A token's colour, e.g. tok("up") -> the value of --up. */
export function tok(name: string): string {
  let v = cache.get(name);
  if (v === undefined) {
    v = typeof document === "undefined" ? "" : getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim();
    cache.set(name, v || "#888888");
    v = v || "#888888";
  }
  return v;
}

/** A token's colour with transparency, e.g. tokA("up", 0.35) -> rgba(…, 0.35). */
export function tokA(name: string, alpha: number): string {
  const hex = tok(name).replace("#", "");
  if (!/^[0-9a-f]{6}$/i.test(hex)) return tok(name);
  const n = parseInt(hex, 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}
