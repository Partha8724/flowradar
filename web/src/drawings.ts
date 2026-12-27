/** Lines the visitor draws on the chart, saved in this browser for each coin. Points are (time in seconds, price). */
export type Point = { t: number; p: number };
export type Drawing = { kind: "level"; p: number } | { kind: "line"; a: Point; b: Point };
export type Tool = "" | "level" | "line";

const key = (sym: string) => `fr.draw.${sym}`;
export function loadDrawings(sym: string): Drawing[] {
  try { const v = JSON.parse(localStorage.getItem(key(sym)) || "[]"); return Array.isArray(v) ? v : []; } catch { return []; }
}
export function saveDrawings(sym: string, list: Drawing[]) {
  try { localStorage.setItem(key(sym), JSON.stringify(list)); } catch { /* ignore */ }
}
/** Where a time sits among the candles, as a position that can fall between two of them or past the newest. */
export function indexAt(times: number[], t: number, step: number): number {
  let i = times.length - 1;
  while (i > 0 && times[i] > t) i--;
  return i + (t - times[i]) / step;
}
export function timeAt(times: number[], index: number, step: number): number {
  const i = Math.min(Math.max(Math.floor(index), 0), times.length - 1);
  return times[i] + (index - i) * step;
}
/** Heikin Ashi candles: each one averages the price, so a trend is easier to see. */
export function heikin<T extends { o: number; h: number; l: number; c: number }>(bars: T[]): T[] {
  const out: T[] = [];
  for (const b of bars) {
    const prev = out[out.length - 1], c = (b.o + b.h + b.l + b.c) / 4, o = prev ? (prev.o + prev.c) / 2 : (b.o + b.c) / 2;
    out.push({ ...b, o, c, h: Math.max(b.h, o, c), l: Math.min(b.l, o, c) });
  }
  return out;
}
