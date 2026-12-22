/**
 * Bar replay: play a coin's past candles one by one and practise trading on them with a pretend account.
 * Everything here is plain logic (no chart, no React) so it can be tested.
 */

export interface Bar { t: number; o: number; h: number; l: number; c: number; v: number; b: number } // t = unix seconds

export const REPLAY_INTERVALS: [string, number][] = [["1m", 60], ["5m", 300], ["15m", 900], ["1h", 3600], ["4h", 14400], ["1d", 86400]];
export const SPEEDS = [0.5, 1, 2, 3, 5, 10]; // candles per second
export const START_CASH = 10_000; // pretend USDT
export const FEE = 0.0005; // 0.05% of each fill, about a taker fee on a big exchange
export const MAX_LEVERAGE = 10; // an open position can be at most 10x the account

export function stepSecs(interval: string): number {
  return REPLAY_INTERVALS.find(([k]) => k === interval)?.[1] ?? 60;
}

/** Turn the server's rows [t, o, h, l, c, v, b] into bars, oldest first, one per time. */
export function toBars(rows: number[][]): Bar[] {
  const out: Bar[] = [];
  for (const [t, o, h, l, c, v, b] of rows) {
    if (out.length && t <= out[out.length - 1].t) continue;
    out.push({ t, o, h, l, c, v, b });
  }
  return out;
}

/** Add newer bars to the end; bars that are already there are skipped. */
export function appendBars(have: Bar[], more: Bar[]): Bar[] {
  const last = have.length ? have[have.length - 1].t : -Infinity;
  return have.concat(more.filter((b) => b.t > last));
}

/** Index of the last bar at or before time t (-1 if every bar is later). */
export function indexAt(bars: Bar[], t: number): number {
  let lo = 0, hi = bars.length - 1, ans = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (bars[mid].t <= t) { ans = mid; lo = mid + 1; } else hi = mid - 1;
  }
  return ans;
}

/**
 * Which `end` to ask the server for so a replay that starts at `start` gets some candles before it (to read the chart)
 * and as many as possible after it (to play): the server returns the `limit` candles up to `end`.
 */
export function endFor(start: number, secs: number, limit: number, before: number, now: number): number {
  return Math.min(start + (limit - before) * secs, Math.floor(now));
}

// ---------------------------------------------------------------- practice account

export type Side = "long" | "short";
export interface Position { side: Side; qty: number; entry: number; t: number; fee: number } // fee = entry fees not yet booked
export interface ClosedTrade { side: Side; qty: number; entry: number; exit: number; t0: number; t1: number; pnl: number } // pnl after fees
export interface Fill { t: number; dir: "buy" | "sell"; price: number; qty: number }
export interface Paper { cash: number; pos: Position | null; closed: ClosedTrade[]; fills: Fill[]; fees: number }

export function newPaper(cash = START_CASH): Paper {
  return { cash, pos: null, closed: [], fills: [], fees: 0 };
}

/** Profit or loss of the open position at `price`, before the fee to close it. */
export function openPnl(p: Paper, price: number): number {
  if (!p.pos) return 0;
  return (price - p.pos.entry) * p.pos.qty * (p.pos.side === "long" ? 1 : -1);
}

/** What the account is worth at `price`: cash plus the open position's profit or loss. */
export function equity(p: Paper, price: number): number {
  return p.cash + openPnl(p, price);
}

/** Why an order can't be placed, or null if it can. */
export function orderProblem(p: Paper, dir: "buy" | "sell", usd: number, price: number): string | null {
  if (!(usd > 0) || !(price > 0)) return "Enter an amount above 0.";
  const eq = equity(p, price);
  if (eq <= 0) return "The practice account has no money left. Reset it to start again.";
  const signed = (p.pos ? p.pos.qty * (p.pos.side === "long" ? 1 : -1) : 0) + (usd / price) * (dir === "buy" ? 1 : -1);
  const after = Math.abs(signed) * price;
  const before = p.pos ? p.pos.qty * price : 0;
  if (after > before && after > eq * MAX_LEVERAGE + 1e-6) return `That would be more than ${MAX_LEVERAGE}x your practice money. Use a smaller amount.`;
  return null;
}

/**
 * Buy or sell `usd` worth at `price` at time t. Buying while short closes the short first (and the rest opens a long);
 * selling while long does the same the other way. A fee of FEE is paid on every fill.
 */
export function trade(p: Paper, dir: "buy" | "sell", usd: number, price: number, t: number): Paper {
  if (orderProblem(p, dir, usd, price)) return p;
  const qty = usd / price;
  const fee = usd * FEE;
  const side: Side = dir === "buy" ? "long" : "short";
  let cash = p.cash - fee;
  let pos = p.pos ? { ...p.pos } : null;
  const closed = p.closed.slice();
  const fills = p.fills.concat({ t, dir, price, qty });
  if (!pos) {
    pos = { side, qty, entry: price, t, fee };
  } else if (pos.side === side) {
    const q = pos.qty + qty;
    pos = { ...pos, entry: (pos.entry * pos.qty + price * qty) / q, qty: q, fee: pos.fee + fee };
  } else {
    const closeQty = Math.min(qty, pos.qty);
    const gross = (price - pos.entry) * closeQty * (pos.side === "long" ? 1 : -1);
    const entryFee = pos.fee * (closeQty / pos.qty);
    const exitFee = fee * (closeQty / qty);
    cash += gross;
    closed.push({ side: pos.side, qty: closeQty, entry: pos.entry, exit: price, t0: pos.t, t1: t, pnl: gross - entryFee - exitFee });
    const left = pos.qty - closeQty;
    const rest = qty - closeQty;
    const eps = Math.max(pos.qty, qty) * 1e-9; // rounding dust
    if (left > eps) pos = { ...pos, qty: left, fee: pos.fee - entryFee };
    else if (rest > eps) pos = { side, qty: rest, entry: price, t, fee: fee * (rest / qty) };
    else pos = null;
  }
  return { cash, pos, closed, fills, fees: p.fees + fee };
}

/** Close the whole open position at `price`. */
export function closeAll(p: Paper, price: number, t: number): Paper {
  if (!p.pos) return p;
  return trade(p, p.pos.side === "long" ? "sell" : "buy", p.pos.qty * price, price, t);
}

export interface Stats { trades: number; wins: number; winRate: number | null; net: number; best: number | null; worst: number | null }

export function stats(p: Paper): Stats {
  const n = p.closed.length;
  const wins = p.closed.filter((c) => c.pnl > 0).length;
  const pnls = p.closed.map((c) => c.pnl);
  return {
    trades: n,
    wins,
    winRate: n ? (wins / n) * 100 : null,
    net: pnls.reduce((a, b) => a + b, 0),
    best: n ? Math.max(...pnls) : null,
    worst: n ? Math.min(...pnls) : null,
  };
}
