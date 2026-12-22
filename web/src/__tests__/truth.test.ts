// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { luckText, pastText, splitTargets, type Result } from "../pages/Truth";

const res = (past: Partial<Result["past"]>) => ({ tip: { symbol: "BTCUSDT", side: "long", entry: 100, targets: [105, 110], stop: 95, leverage: 20, hype: false }, past: { last: 101, tf: "1m", ...past } }) as Result;

describe("Truth Check", () => {
  it("splits targets the way people type them", () => {
    expect(splitTargets("96500 / 98,000")).toEqual(["96500", "98,000"]);
    expect(splitTargets("0.37, 0.4;0.5")).toEqual(["0.37", "0.4", "0.5"]);
  });
  it("tells the past plainly", () => {
    expect(pastText(res({ result: "stop", move: -0.05 })).title).toBe("It lost");
    expect(pastText(res({ result: "target", hit: 2, move: 0.05 })).text).toContain("2 of 2");
    expect(pastText(res({ result: "liquidated", move: -0.045 })).text).toContain("20x");
    expect(pastText(res({ result: "open", move: -0.01 })).text).toContain("down 1.00%");
  });
  it("never sells luck as skill", () => {
    const l = { win: 0.8, need: 0.86 } as Result["luck"];
    expect(luckText(l)).toContain("did not reach");
    expect(luckText({ ...l, win: 0.9 })).toContain("can change");
    expect(luckText({ ...l, win: null })).toContain("no score");
  });
});
