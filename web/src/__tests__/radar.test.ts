import { it, expect } from "vitest";
import { activity, journalStats } from "../radar";

it("ranks observed activity symmetrically without inventing missing data", () => {
  const r = { buy_usd: 100, sell_usd: 0, whale_buy_usd: 100, whale_sell_usd: 0, spike: 8 };
  expect(activity(r)).toEqual({ buy: 100, whales: 100, score: 100 });
  expect(activity({ ...r, buy_usd: 0, sell_usd: 100 }).score).toBe(100);
  expect(activity({ ...r, spike: 0 }).score).toBeNull();
  expect(activity({ ...r, buy_usd: 0 }).buy).toBeNull();
});
it("tracks realized drawdown in chronological order", () => {
  expect(journalStats([]).winRate).toBeNull();
  expect(journalStats([10,-4,-8,6].map(pnl => ({ pnl })))).toEqual({ net: 4, drawdown: 12, winRate: 50 });
});
