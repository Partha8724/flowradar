import { describe, expect, it } from "vitest";
import {
  appendBars, closeAll, endFor, equity, FEE, indexAt, newPaper, openPnl, orderProblem, START_CASH, stats, stepSecs, toBars, trade,
} from "../replay";

const bar = (t: number, c = 100) => ({ t, o: c, h: c, l: c, c, v: 1, b: 0.5 });

describe("bar replay candles", () => {
  it("reads server rows, oldest first, one per time", () => {
    const b = toBars([[60, 1, 2, 0.5, 1.5, 10, 6], [60, 9, 9, 9, 9, 9, 9], [120, 1.5, 2, 1, 1.8, 5, -1]]);
    expect(b.map((x) => x.t)).toEqual([60, 120]);
    expect(b[1].b).toBe(-1);
  });
  it("adds only newer candles", () => {
    expect(appendBars([bar(60), bar(120)], [bar(120, 5), bar(180)]).map((x) => x.t)).toEqual([60, 120, 180]);
  });
  it("finds the last candle at or before a time", () => {
    const b = [bar(60), bar(120), bar(180)];
    expect(indexAt(b, 30)).toBe(-1);
    expect(indexAt(b, 120)).toBe(1);
    expect(indexAt(b, 179)).toBe(1);
    expect(indexAt(b, 9999)).toBe(2);
  });
  it("asks for candles before and after the start, never past now", () => {
    expect(endFor(1_000_000, 60, 1000, 300, 2_000_000)).toBe(1_000_000 + 700 * 60);
    expect(endFor(1_000_000, 60, 1000, 300, 1_010_000)).toBe(1_010_000);
    expect(stepSecs("4h")).toBe(14400);
  });
});

describe("practice account", () => {
  it("a long that goes up makes money, less a fee each way", () => {
    let p = trade(newPaper(), "buy", 1000, 100, 60);
    expect(p.pos?.side).toBe("long");
    expect(openPnl(p, 110)).toBeCloseTo(100);
    p = closeAll(p, 110, 120);
    expect(p.pos).toBeNull();
    const fees = 1000 * FEE + 1100 * FEE;
    expect(p.closed[0].pnl).toBeCloseTo(100 - fees);
    expect(p.cash).toBeCloseTo(START_CASH + 100 - fees);
    expect(stats(p)).toMatchObject({ trades: 1, wins: 1, winRate: 100 });
  });
  it("a short that goes up loses", () => {
    let p = trade(newPaper(), "sell", 1000, 100, 60);
    expect(equity(p, 120)).toBeCloseTo(START_CASH - 200 - 1000 * FEE);
    p = closeAll(p, 120, 120);
    expect(p.closed[0].pnl).toBeLessThan(-200);
    expect(stats(p).winRate).toBe(0);
  });
  it("adding to a position averages the price; selling more than held flips to short", () => {
    let p = trade(newPaper(), "buy", 1000, 100, 60);
    p = trade(p, "buy", 1000, 200, 120);
    expect(p.pos?.qty).toBeCloseTo(15);
    expect(p.pos?.entry).toBeCloseTo(2000 / 15);
    p = trade(p, "sell", 20 * 150, 150, 180); // sells 20, holds 15: closes 15 and opens a 5 short
    expect(p.closed).toHaveLength(1);
    expect(p.pos?.side).toBe("short");
    expect(p.pos?.qty).toBeCloseTo(5);
    expect(p.pos?.entry).toBe(150);
    // all fees paid so far stay counted once
    expect(p.fees).toBeCloseTo((1000 + 1000 + 3000) * FEE);
    const net = p.closed[0].pnl - (p.pos?.fee ?? 0); // the open short's fee is paid but not yet booked to a trade
    expect(START_CASH + net - p.cash).toBeCloseTo(0);
  });
  it("selling part of a long keeps the rest open", () => {
    let p = trade(newPaper(), "buy", 2000, 100, 60);
    p = trade(p, "sell", 1000, 100, 120);
    expect(p.pos?.side).toBe("long");
    expect(p.pos?.qty).toBeCloseTo(10);
  });
  it("refuses orders over 10x the account or when it is empty", () => {
    const p = newPaper();
    expect(orderProblem(p, "buy", 100_001, 100)).toMatch(/10x/);
    expect(orderProblem(p, "buy", 0, 100)).toMatch(/above 0/);
    expect(trade(p, "buy", 200_000, 100, 60)).toBe(p);
    const big = trade(p, "buy", 100_000, 100, 60);
    expect(orderProblem(big, "sell", 100_000, 100)).toBeNull(); // closing is always fine
    expect(orderProblem(big, "buy", 1000, 85)).toMatch(/no money left/);
  });
});
