// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { mergeTrades } from "../focusModel";
import { moversNote } from "../pages/Signals";
import type { Trade } from "../types";

describe("live trades list", () => {
  it("never shows the same trade twice and keeps time order", () => {
    const list: Trade[] = [];
    mergeTrades(list, [[1000, 100, 1, true, 100, 1], [1001, 101, 1, false, 101, 2]]);
    mergeTrades(list, [[1001, 101, 1, false, 101, 2], [1002, 102, 1, true, 102, 3]]); // trade 2 again after a reconnect
    mergeTrades(list, [[999, 99, 1, true, 99, 0]]); // a late one
    expect(list.map((t) => t[5])).toEqual([0, 1, 2, 3]);
  });

  it("dedupes trades without an id by time, price, size and side", () => {
    const list: Trade[] = [];
    mergeTrades(list, [[1000, 100, 1, true, 100]]);
    mergeTrades(list, [[1000, 100, 1, true, 100], [1000, 100, 1, false, 100]]);
    expect(list.length).toBe(2);
  });

  it("keeps at most the newest trades", () => {
    const list: Trade[] = [];
    mergeTrades(list, Array.from({ length: 50 }, (_, i) => [i, 1, 1, true, 1, i] as Trade), 20);
    expect(list.length).toBe(20);
    expect(list[0][5]).toBe(30);
  });
});

describe("big movers note", () => {
  const row = (live: boolean) => ({ symbol: "X", price: 1, price_live: live, daily_close: Date.UTC(2026, 11, 18), chg_1d: 0, chg_7d: 0, vol_x: 1, breakout: false, near_high: 0, history: { n: 0, hit20: 0, hit50: 0 } });
  it("says when every price is live", () => {
    expect(moversNote([row(true)])).toContain("are live.");
    expect(moversNote([row(true)])).toContain("17 Dec");
  });
  it("points at the coins marked *", () => {
    expect(moversNote([row(true), row(false)])).toContain("marked *");
  });
  it("says so when no live price is reachable", () => {
    expect(moversNote([row(false)])).toContain("not reachable");
  });
});
