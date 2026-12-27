/** Chart indicators and price action, calculated from candles. A value is null until there is enough history for it. */
export type Bar = { t: number; o: number; h: number; l: number; c: number; v: number; b?: number };
export type Line = (number | null)[];

export function sma(x: Line, n: number): Line {
  const out: Line = [];
  let sum = 0, have = 0;
  x.forEach((v, i) => {
    if (v !== null) { sum += v; have++; }
    const old = i >= n ? x[i - n] : null;
    if (old !== null && old !== undefined) { sum -= old; have--; }
    out.push(have === n ? sum / n : null);
  });
  return out;
}
/** Exponential average, started with the plain average of the first n values. `k` defaults to the EMA weight. */
export function ema(x: Line, n: number, k = 2 / (n + 1)): Line {
  let prev: number | null = null, sum = 0, have = 0;
  return x.map((v) => {
    if (v === null) return prev;
    if (prev === null) { sum += v; if (++have === n) prev = sum / n; return prev; }
    prev += (v - prev) * k;
    return prev;
  });
}
export function rsi(c: number[], n = 14): Line {
  const up = c.map((v, i) => (i ? Math.max(0, v - c[i - 1]) : null)), down = c.map((v, i) => (i ? Math.max(0, c[i - 1] - v) : null));
  const a = ema(up, n, 1 / n), b = ema(down, n, 1 / n);
  return a.map((u, i) => { const d = b[i]; return u === null || d === null ? null : u + d === 0 ? 50 : (100 * u) / (u + d); });
}
export function macd(c: number[]): { macd: Line; signal: Line; hist: Line } {
  const fast = ema(c, 12), slow = ema(c, 26);
  const m = fast.map((v, i) => (v === null || slow[i] === null ? null : v - slow[i]!));
  const s = ema(m, 9);
  return { macd: m, signal: s, hist: m.map((v, i) => (v === null || s[i] === null ? null : v - s[i]!)) };
}
function extreme(x: number[], i: number, n: number, f: (...v: number[]) => number): number | null {
  return i < n - 1 ? null : f(...x.slice(i - n + 1, i + 1));
}
export function stochastic(b: Bar[], n = 14): { k: Line; d: Line } {
  const h = b.map((x) => x.h), l = b.map((x) => x.l);
  const raw = b.map((x, i) => { const hi = extreme(h, i, n, Math.max), lo = extreme(l, i, n, Math.min); return hi === null || lo === null ? null : hi === lo ? 50 : (100 * (x.c - lo)) / (hi - lo); });
  const k = sma(raw, 3);
  return { k, d: sma(k, 3) };
}
export function bollinger(c: number[], n = 20, mult = 2): { mid: Line; up: Line; low: Line } {
  const mid = sma(c, n);
  const sd = mid.map((m, i) => (m === null ? null : Math.sqrt(c.slice(i - n + 1, i + 1).reduce((a, v) => a + (v - m) ** 2, 0) / n)));
  return { mid, up: mid.map((m, i) => (m === null ? null : m + mult * sd[i]!)), low: mid.map((m, i) => (m === null ? null : m - mult * sd[i]!)) };
}
export function atr(b: Bar[], n = 14): Line {
  return ema(b.map((x, i) => (i ? Math.max(x.h - x.l, Math.abs(x.h - b[i - 1].c), Math.abs(x.l - b[i - 1].c)) : x.h - x.l)), n, 1 / n);
}
export function supertrend(b: Bar[], n = 10, mult = 3): { up: Line; down: Line } {
  const a = atr(b, n), up: Line = [], down: Line = [];
  let top = Infinity, bottom = -Infinity, rising = true;
  b.forEach((x, i) => {
    if (a[i] === null) { up.push(null); down.push(null); return; }
    const mid = (x.h + x.l) / 2, t = mid + mult * a[i]!, d = mid - mult * a[i]!, prev = i ? b[i - 1].c : x.c;
    top = t < top || prev > top ? t : top;
    bottom = d > bottom || prev < bottom ? d : bottom;
    if (rising && x.c < bottom) { rising = false; top = t; }
    else if (!rising && x.c > top) { rising = true; bottom = d; }
    up.push(rising ? bottom : null);
    down.push(rising ? null : top);
  });
  return { up, down };
}
/** Volume-weighted average price, starting again every day (UTC). */
export function vwap(b: Bar[]): Line {
  let day = -1, pv = 0, v = 0;
  return b.map((x) => {
    const d = Math.floor(x.t / 86400);
    if (d !== day) { day = d; pv = 0; v = 0; }
    pv += ((x.h + x.l + x.c) / 3) * x.v; v += x.v;
    return v > 0 ? pv / v : null;
  });
}
/** Ichimoku. The two cloud lines are returned where they are drawn: 26 candles ahead (so they are 26 longer). */
export function ichimoku(b: Bar[]): { tenkan: Line; kijun: Line; spanA: Line; spanB: Line } {
  const h = b.map((x) => x.h), l = b.map((x) => x.l);
  const mid = (n: number) => b.map((_, i) => { const hi = extreme(h, i, n, Math.max), lo = extreme(l, i, n, Math.min); return hi === null || lo === null ? null : (hi + lo) / 2; });
  const tenkan = mid(9), kijun = mid(26), ahead = Array<null>(26).fill(null);
  return { tenkan, kijun, spanA: [...ahead, ...tenkan.map((v, i) => (v === null || kijun[i] === null ? null : (v + kijun[i]!) / 2))], spanB: [...ahead, ...mid(52)] };
}

// ---- price action -------------------------------------------------------------------------------------------------
export type Pivot = { i: number; price: number; high: boolean };
/** Swing highs and lows. A swing is only known `n` candles later, so nothing here changes once drawn. */
export function pivots(b: Bar[], n = 5): Pivot[] {
  const out: Pivot[] = [];
  for (let i = n; i < b.length - n; i++) {
    let hi = true, lo = true;
    for (let j = 1; j <= n; j++) {
      if (!(b[i].h > b[i - j].h && b[i].h >= b[i + j].h)) hi = false;
      if (!(b[i].l < b[i - j].l && b[i].l <= b[i + j].l)) lo = false;
    }
    if (hi) out.push({ i, price: b[i].h, high: true });
    if (lo) out.push({ i, price: b[i].l, high: false });
  }
  return out;
}
export type Break = { from: number; to: number; price: number; up: boolean; kind: "BOS" | "CHoCH" };
/** A candle that closes beyond the last swing: BOS when the trend goes on, CHoCH when it turns. */
export function structure(b: Bar[], n = 5): Break[] {
  const piv = pivots(b, n), out: Break[] = [];
  let hi: Pivot | null = null, lo: Pivot | null = null, trend = 0, k = 0;
  b.forEach((x, i) => {
    while (k < piv.length && piv[k].i + n <= i) { if (piv[k].high) hi = piv[k]; else lo = piv[k]; k++; }
    if (hi && x.c > hi.price) { out.push({ from: hi.i, to: i, price: hi.price, up: true, kind: trend < 0 ? "CHoCH" : "BOS" }); trend = 1; hi = null; }
    if (lo && x.c < lo.price) { out.push({ from: lo.i, to: i, price: lo.price, up: false, kind: trend > 0 ? "CHoCH" : "BOS" }); trend = -1; lo = null; }
  });
  return out;
}
/** Swing points joined in turn, high then low. */
export function zigzag(b: Bar[], n = 5): Pivot[] {
  const out: Pivot[] = [];
  for (const p of pivots(b, n)) {
    const last = out[out.length - 1];
    if (!last || last.high !== p.high) out.push(p);
    else if (p.high ? p.price > last.price : p.price < last.price) out[out.length - 1] = p;
  }
  return out;
}
export type Level = { i: number; price: number; high: boolean; swept: number | null };
/** Old highs and lows where stop orders often wait. Swept: price went past and closed back. A level price closed beyond is gone. */
export function liquidity(b: Bar[], n = 8): Level[] {
  const out: Level[] = [];
  for (const p of pivots(b, n)) {
    let j = p.i + 1;
    while (j < b.length && !(p.high ? b[j].h > p.price : b[j].l < p.price)) j++;
    if (j === b.length) out.push({ ...p, swept: null });
    else if (p.high ? b[j].c < p.price : b[j].c > p.price) out.push({ ...p, swept: j });
  }
  const pick = (high: boolean, open: boolean) => out.filter((x) => x.high === high && (x.swept === null) === open).slice(open ? -3 : -2);
  return [...pick(true, true), ...pick(false, true), ...pick(true, false), ...pick(false, false)];
}
export type Trend = { a: Pivot; b: Pivot; end: number; broken: boolean };
/** The newest falling line over swing highs and rising line under swing lows that no close crossed in between. */
export function trendlines(bars: Bar[], n = 5): Trend[] {
  const piv = pivots(bars, n), out: Trend[] = [];
  for (const high of [true, false]) {
    const side = piv.filter((p) => p.high === high);
    search: for (let j = side.length - 1; j > 0; j--) {
      for (let i = j - 1; i >= Math.max(0, j - 6); i--) {
        const a = side[i], b = side[j];
        if (high ? b.price >= a.price : b.price <= a.price) continue;
        const at = (x: number) => a.price + ((b.price - a.price) * (x - a.i)) / (b.i - a.i);
        const crosses = (x: number) => (high ? bars[x].c > at(x) : bars[x].c < at(x));
        let x = a.i + 1;
        while (x < bars.length && !crosses(x)) x++;
        if (x <= b.i) continue;
        out.push({ a, b, end: Math.min(x, bars.length - 1), broken: x < bars.length });
        break search;
      }
    }
  }
  return out;
}
/** Fibonacci levels of the biggest move in the last `n` candles; 0 is where that move ended. */
export function fibonacci(b: Bar[], n = 120): { from: number; levels: [number, number][] } | null {
  const start = Math.max(0, b.length - n);
  let hi = start, lo = start;
  for (let i = start; i < b.length; i++) { if (b[i].h > b[hi].h) hi = i; if (b[i].l < b[lo].l) lo = i; }
  if (hi === lo) return null;
  const rose = hi > lo, end = rose ? b[hi].h : b[lo].l, begin = rose ? b[lo].l : b[hi].h;
  return { from: Math.min(hi, lo), levels: [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1].map((r) => [r, end + (begin - end) * r]) };
}
/** How much traded at each price across these candles. */
export function volumeProfile(b: Bar[], rows = 24): { lo: number; hi: number; volume: number }[] {
  if (!b.length) return [];
  const lo = Math.min(...b.map((x) => x.l)), hi = Math.max(...b.map((x) => x.h)), size = (hi - lo) / rows;
  if (!(size > 0)) return [];
  const out = Array.from({ length: rows }, (_, i) => ({ lo: lo + i * size, hi: lo + (i + 1) * size, volume: 0 }));
  for (const x of b) {
    const range = x.h - x.l;
    for (const r of out) {
      const part = range > 0 ? Math.max(0, Math.min(x.h, r.hi) - Math.max(x.l, r.lo)) / range : x.c >= r.lo && x.c < r.hi ? 1 : 0;
      r.volume += x.v * part;
    }
  }
  return out;
}

// ---- the menu -----------------------------------------------------------------------------------------------------
export type Id = "structure" | "trendlines" | "liquidity" | "ema" | "sma" | "vwap" | "supertrend" | "ichimoku" | "rsi" | "macd" | "stoch" | "bollinger" | "atr" | "profile" | "fib" | "volume" | "labels";
export const GROUPS: [string, [Id, string][]][] = [
  ["FlowRadar Price Action", [["structure", "Market structure (BOS, CHoCH)"], ["trendlines", "Trend lines"], ["liquidity", "Liquidity levels and sweeps"]]],
  ["Trend", [["ema", "EMA 20, 50, 200"], ["sma", "SMA 50, 200"], ["vwap", "VWAP"], ["supertrend", "Supertrend"], ["ichimoku", "Ichimoku cloud"]]],
  ["Momentum", [["rsi", "RSI"], ["macd", "MACD"], ["stoch", "Stochastic"]]],
  ["Range and volume", [["bollinger", "Bollinger Bands"], ["atr", "ATR"], ["profile", "Volume profile"], ["volume", "Volume bars"]]],
  ["Drawing", [["fib", "Automatic Fibonacci"], ["labels", "Big number boxes on zones"]]],
];
export const FREE: Id[] = ["ema", "sma", "rsi", "volume", "labels"];
export const DEFAULT_ON: Id[] = ["structure", "trendlines", "liquidity", "volume"];
