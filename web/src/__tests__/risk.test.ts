// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { positionSize } from "../components/SizeCalc";
import { guardSummary } from "../components/LossGuard";
import { recordSummary, type RecordView } from "../pages/Record";

describe("position size", () => {
  it("risks about the chosen share of the account, costs included", () => {
    const z = positionSize(1000, 1, 100, 98, 104)!;
    expect(z.riskUsd).toBe(10);
    expect(z.lossAtStop).toBeCloseTo(10, 6);
    // 2 per coin + 0.15% each side on 100 and 98 = 2.297 per coin
    expect(z.qty).toBeCloseTo(10 / 2.297, 6);
    expect(z.gainAtTp1).toBeGreaterThan(15);
    expect(z.leverage).toBeLessThan(1);
  });
  it("works for a sell and says when it needs leverage", () => {
    const z = positionSize(100, 2, 100, 100.5, 99)!;
    expect(z.leverage).toBeGreaterThan(1);
  });
  it("refuses nonsense", () => {
    expect(positionSize(0, 1, 100, 98, 104)).toBeNull();
    expect(positionSize(1000, 1, 100, 100, 104)).toBeNull();
  });
});

describe("loss limit text", () => {
  it("says what is on and what waits for midnight", () => {
    const t = guardSummary({ daily_loss_usd: 50, cooldown_min: 15, pending: { daily_loss_usd: 0, cooldown_min: 0, from: Date.UTC(2026, 11, 19) }, today: { futures: { start: 1000, blocked: true } } });
    expect(t).toContain("$50");
    expect(t).toContain("15 minutes");
    expect(t).toContain("2026-12-19 00:00 UTC");
    expect(t).toContain("futures");
  });
  it("says when nothing is set", () => {
    expect(guardSummary({ daily_loss_usd: 0, cooldown_min: 0, pending: null, today: {} })).toBe("No daily loss limit.");
  });
});

describe("record summary", () => {
  const base: RecordView = { since: Date.UTC(2026, 11, 18), total: 5, open: 1, wins: 2, losses: 1, expired: 1, closed: 4, win_rate: 0.5, avg_pct: 1.234, sum_pct: 4.9,
    avg_r: 0.3, by_setup: {}, chain_ok: true, head: "ab", permanent: true, costs: "", lookahead_h: 48, rows: [] };
  it("counts wins, losses and the average after costs", () => {
    const s = recordSummary(base);
    expect(s).toContain("5 signals since 2026-12-18");
    expect(s).toContain("50% won");
    expect(s).toContain("+1.23%");
  });
  it("is honest when empty", () => {
    expect(recordSummary({ ...base, total: 0 })).toContain("No signals recorded yet");
  });
});
