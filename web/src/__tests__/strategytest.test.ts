// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import type { Stats } from "../pages/Strategies";
import { sentence, START, verdict } from "../pages/StrategyTest";

const st = (p: Partial<Stats>): Stats => ({ trades: 50, win_rate: 0.5, dollar_became: 3, max_drawdown: -0.2, profit_factor: 1.4, hold_became: 2, hold_max_drawdown: -0.7, from: 0, to: 1, ...p });
const part = (change: number) => ({ trades: 9, win_rate: 0.5, avg_trade: 0.01, change, hold_change: 0 });

describe("test your own strategy", () => {
  it("says the rule in plain words", () => {
    expect(sentence(START)).toBe("Buy BTC when the 20-candle average goes above the 50-candle average. Sell when it falls 10% or the trend turns down.");
    expect(sentence({ ...START, coin: "SOL", entry: "dip", tp: "8", hold: "20", above: true })).toBe("Buy SOL when RSI comes back above 30, only above the 200-candle average. Sell when it falls 10%, it rises 8% or 20 days have passed.");
  });
  it("is never kinder than the numbers", () => {
    expect(verdict(st({ trades: 0 })).tone).toBe("warn");
    expect(verdict(st({ dollar_became: 0.9, hold_became: 0.5 })).tone).toBe("down");
    expect(verdict(st({ dollar_became: 1.5 })).text).toContain("just holding made more");
    expect(verdict(st({ split: { cut: 0, older: part(2), recent: part(-0.1) } })).text).toContain("lost money in the last 2 years");
    expect(verdict(st({ trades: 12 })).text).toContain("luck");
    expect(verdict(st({})).tone).toBe("up");
  });
});
