// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { liveLine } from "../components/TestRules";

const rule = (closed: number, wins: number, avg: number | null) => ({
  key: "r1", name: "x", tf: "4h", side: "SHORT" as const, about: "", open: 0,
  live: { closed, wins, win_rate: closed ? wins / closed : null, avg_pct: avg, pf: null },
  tested: { trades: 46, win_rate: 0.91, avg_pct: 0.55, pf: 2.87, months: "5 of 6", coins: "11 of 13", luck_p: 0.55 },
});

describe("test rule line", () => {
  it("says there is no live result yet", () => {
    expect(liveLine(rule(0, 0, null))).toContain("No live result yet");
  });
  it("warns while there are too few live trades", () => {
    const t = liveLine(rule(4, 3, -0.4));
    expect(t).toContain("3 of 4 won");
    expect(t).toContain("-0.40%");
    expect(t).toContain("Too few trades");
  });
  it("drops the warning after 30 trades", () => {
    expect(liveLine(rule(40, 35, 0.2))).not.toContain("Too few");
  });
});
