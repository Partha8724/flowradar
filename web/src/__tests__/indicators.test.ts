import { describe, expect, it } from "vitest";
import { heikin, indexAt, timeAt } from "../drawings";
import { bollinger, ema, fibonacci, liquidity, macd, rsi, sma, structure, supertrend, trendlines, volumeProfile, type Bar } from "../indicators";

const bars = (closes: number[]): Bar[] => closes.map((c, i) => ({ t: i * 60, o: i ? closes[i - 1] : c, h: Math.max(c, i ? closes[i - 1] : c) + 0.5, l: Math.min(c, i ? closes[i - 1] : c) - 0.5, c, v: 10 }));
/** Straight runs between the given points, `n` candles each. */
const path = (points: number[], n = 10) => bars(points.slice(1).flatMap((p, i) => Array.from({ length: n }, (_, k) => points[i] + ((p - points[i]) * (k + 1)) / n)));

describe("indicators", () => {
  it("averages wait for enough candles", () => {
    expect(sma([1, 2, 3, 4], 3)).toEqual([null, null, 2, 3]);
    expect(ema([1, 2, 3, 4], 3)).toEqual([null, null, 2, 3]);
    expect(macd(Array(60).fill(5)).hist[59]).toBe(0);
  });
  it("RSI is 100 when price only rises and 0 when it only falls", () => {
    const up = Array.from({ length: 30 }, (_, i) => i);
    expect(rsi(up)[29]).toBe(100);
    expect(rsi([...up].reverse())[29]).toBe(0);
  });
  it("Bollinger bands close up on a flat price; Supertrend shows one side at a time", () => {
    const b = bollinger(Array(25).fill(7));
    expect([b.up[24], b.low[24]]).toEqual([7, 7]);
    const s = supertrend(path([100, 130, 80]));
    expect(s.up.some((v, i) => v !== null && s.down[i] !== null)).toBe(false);
    expect(s.down[s.down.length - 1]).not.toBeNull();
  });
  it("marks a continuing break as BOS and a turn as CHoCH", () => {
    const e = structure(path([100, 110, 105, 120, 112, 130, 95]));
    expect(e.some((x) => x.kind === "BOS" && x.up)).toBe(true);
    expect(e[e.length - 1]).toMatchObject({ kind: "CHoCH", up: false });
  });
  it("draws a rising line under higher lows and finds a swept high", () => {
    const t = trendlines(path([120, 100, 118, 108, 126, 116, 135]));
    expect(t.some((x) => !x.a.high && x.b.price > x.a.price && !x.broken)).toBe(true);
    const b = path([100, 120, 105, 115]);
    b.push({ t: b.length * 60, o: 115, h: 125, l: 114, c: 116, v: 10 });
    expect(liquidity(b).some((l) => l.high && l.swept === b.length - 1)).toBe(true);
  });
  it("Fibonacci and volume profile", () => {
    const f = fibonacci(path([100, 200]))!;
    expect(f.levels[0][1]).toBeGreaterThan(f.levels[6][1]);
    expect(volumeProfile(bars([1, 2, 3, 2, 1])).reduce((a, r) => a + r.volume, 0)).toBeCloseTo(50);
  });
});

describe("drawings", () => {
  it("keeps a point's place between candles and past the newest, and Heikin Ashi stays inside its own range", () => {
    const times = [0, 60, 120];
    expect(indexAt(times, 90, 60)).toBe(1.5);
    expect(timeAt(times, indexAt(times, 300, 60), 60)).toBe(300);
    expect(heikin(bars([1, 3, 2])).every((b) => b.h >= Math.max(b.o, b.c) && b.l <= Math.min(b.o, b.c))).toBe(true);
  });
});
