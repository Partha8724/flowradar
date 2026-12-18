/**
 * Helpers for the live big-money animation. Every dot is one real whale trade from the server (flow message);
 * nothing is invented, interpolated or replayed. Kept free of React and canvas so it can be tested.
 */
import type { FlowRow, FlowTrade } from "./types";

export interface Node {
  symbol: string;
  base: string;
  x: number;
  y: number;
  r: number;
  /** share of big-trade money that was buying, 0..1 */
  buyShare: number;
  gross: number;
}

/**
 * Keeps each coin in the same place while it stays in the list (slots around a ring), so the picture doesn't jump.
 * Returns the new slot map: symbol -> slot number.
 */
export function assignSlots(prev: Map<string, number>, symbols: string[], slots: number): Map<string, number> {
  const keep = new Map<string, number>();
  for (const s of symbols) {
    const at = prev.get(s);
    if (at !== undefined && at < slots) keep.set(s, at);
  }
  const used = new Set(keep.values());
  for (const s of symbols) {
    if (keep.has(s)) continue;
    let i = 0;
    while (used.has(i) && i < slots) i++;
    if (i >= slots) break;
    keep.set(s, i);
    used.add(i);
  }
  return keep;
}

/** Coins placed on a ring around the hub; circle size = big-trade money in the window (square root, so small coins stay visible). */
export function layout(rows: FlowRow[], slots: Map<string, number>, nSlots: number, w: number, h: number): Node[] {
  const cx = w / 2, cy = h / 2;
  const rx = Math.max(60, w / 2 - 56), ry = Math.max(50, h / 2 - 44);
  const top = Math.max(1, ...rows.map((r) => r.buy_usd + r.sell_usd));
  const out: Node[] = [];
  for (const r of rows) {
    const slot = slots.get(r.symbol);
    if (slot === undefined) continue;
    const a = -Math.PI / 2 + (slot / nSlots) * Math.PI * 2;
    const gross = r.buy_usd + r.sell_usd;
    out.push({
      symbol: r.symbol, base: r.base,
      x: cx + Math.cos(a) * rx, y: cy + Math.sin(a) * ry,
      r: 13 + 17 * Math.sqrt(gross / top), buyShare: gross ? r.buy_usd / gross : 0.5, gross,
    });
  }
  return out;
}

/** Dot size from the trade's dollar size: $100K ≈ 3px, $1M ≈ 5px, $10M+ ≈ 7px. */
export function dotRadius(usd: number): number {
  return Math.max(2.5, Math.min(8, 3 + 2.2 * Math.log10(Math.max(1, usd) / 100_000)));
}

/** A buy travels from the market into the coin, a sell from the coin out to the market. */
export function direction(t: FlowTrade): "in" | "out" {
  return t.side === "BUY" ? "in" : "out";
}

/** How fresh the feed is: live (a message in the last 10 s), stale, or none yet. */
export function freshness(ts: number | undefined, now: number): "live" | "stale" | "none" {
  if (!ts) return "none";
  return now - ts < 10_000 ? "live" : "stale";
}
