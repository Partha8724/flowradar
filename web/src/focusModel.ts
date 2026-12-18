import type { FocusInitMsg, FocusMsg, SymbolDetail, Trade } from "./types";

export interface Column {
  sec: number;
  bids: number[]; // flat [p, q, p, q, ...]
  asks: number[];
}

/** One key per real trade: the exchange's trade id when the server sends it, else its time, price, size and side. */
export function tradeKey(t: Trade): string {
  return t[5] !== undefined && t[5] !== null ? `#${t[5]}` : `${t[0]}|${t[1]}|${t[2]}|${t[3] ? 1 : 0}`;
}

/** Adds new trades to a list without repeating any (the same trade can come twice after a reconnect),
 * keeps the list in time order and at most `max` long. Returns the same array, changed in place. */
export function mergeTrades(list: Trade[], incoming: Trade[], max = 3000): Trade[] {
  if (!incoming.length) return list;
  const have = new Set(list.slice(-1000).map(tradeKey));
  let outOfOrder = false;
  for (const t of incoming) {
    const k = tradeKey(t);
    if (have.has(k)) continue;
    have.add(k);
    const last = list[list.length - 1];
    if (last && t[0] < last[0]) outOfOrder = true;
    list.push(t);
  }
  if (outOfOrder) list.sort((a, b) => a[0] - b[0] || (a[5] ?? 0) - (b[5] ?? 0));
  if (list.length > max) list.splice(0, list.length - max);
  return list;
}

/** Holds the live data for one coin page. Mutated in place, read by canvas renderers. */
export class FocusModel {
  columns: Column[] = [];
  trades: Trade[] = [];
  cvd = new Map<number, [number, number, number]>();
  detail: SymbolDetail | null = null;
  fullBook = false;
  error: string | null = null;
  version = 0;
  maxColumns = 900;

  init(m: FocusInitMsg) {
    this.columns = m.heatmap.map(([sec, bids, asks]) => ({ sec, bids, asks }));
    this.trades = mergeTrades([], m.trades.slice(-3000));
    this.cvd = new Map(m.cvd.map((p) => [p[0], p]));
    this.fullBook = m.full_book;
    this.version++;
  }

  update(m: FocusMsg) {
    if (m.error) {
      this.error = m.error;
      this.version++;
      return;
    }
    if (m.detail) {
      this.detail = m.detail;
      const b = m.detail.book;
      if (b) {
        const sec = Math.floor(Date.now() / 1000);
        const col: Column = { sec, bids: b.bids.flat(), asks: b.asks.flat() };
        const last = this.columns[this.columns.length - 1];
        if (last && last.sec === sec) this.columns[this.columns.length - 1] = col;
        else this.columns.push(col);
        if (this.columns.length > this.maxColumns) this.columns.splice(0, this.columns.length - this.maxColumns);
      }
    }
    if (m.trades?.length) mergeTrades(this.trades, m.trades);
    m.cvd?.forEach((p) => this.cvd.set(p[0], p));
    if (this.cvd.size > 3600) {
      const keys = [...this.cvd.keys()].sort((a, b) => a - b);
      keys.slice(0, keys.length - 3600).forEach((k) => this.cvd.delete(k));
    }
    this.version++;
  }

  cvdSeries(): [number, number, number][] {
    return [...this.cvd.values()].sort((a, b) => a[0] - b[0]);
  }

  mid(): number {
    const d = this.detail;
    if (d?.book && d.book.bids.length && d.book.asks.length) return (d.book.bids[0][0] + d.book.asks[0][0]) / 2;
    if (d?.book_summary?.bid && d.book_summary.ask) return (d.book_summary.bid + d.book_summary.ask) / 2;
    return d?.price ?? 0;
  }
}
