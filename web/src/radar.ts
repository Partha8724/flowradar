import type { ScannerRow } from "./types";

type Flow = Pick<ScannerRow, "buy_usd" | "sell_usd" | "spike" | "whale_buy_usd" | "whale_sell_usd">;

export function activity(r: Flow) {
  const total = r.buy_usd + r.sell_usd;
  const buy = total > 0 ? 100 * r.buy_usd / total : null;
  const whales = r.whale_buy_usd + r.whale_sell_usd;
  const score = buy === null || !(r.spike > 0) ? null : Math.round(
    50 * Math.min(1, r.spike / 5) + 30 * Math.abs(buy - 50) / 50 + 20 * Math.min(1, whales / total));
  return { buy, whales, score };
}

export function journalStats(rows: { pnl: number }[]) {
  let net = 0, wins = 0, peak = 0, drawdown = 0;
  for (const { pnl } of rows) {
    net += pnl;
    if (pnl > 0) wins++;
    peak = Math.max(peak, net);
    drawdown = Math.max(drawdown, peak - net);
  }
  return { net, drawdown, winRate: rows.length ? Math.round(100 * wins / rows.length) : null };
}
