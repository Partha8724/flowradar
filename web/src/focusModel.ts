import type { FocusInitMsg, FocusMsg, SymbolDetail, Trade } from "./types";

export interface Column {
  sec: number;
  bids: number[]; // flat [p, q, p, q, ...]
  asks: number[];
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
    this.trades = m.trades.slice(-3000);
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
    if (m.trades?.length) {
      this.trades.push(...m.trades);
      if (this.trades.length > 3000) this.trades.splice(0, this.trades.length - 3000);
    }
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
