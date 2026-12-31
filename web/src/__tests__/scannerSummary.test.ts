import { expect, it } from "vitest";
import { flowSummary, snapshotAge } from "../scannerSummary";

it("separates empty windows from balanced and sub-dollar trades", () => {
  expect(flowSummary(0, 0)).toBe("No trades in this window");
  expect(flowSummary(1, 1)).toContain("Balanced");
  expect(flowSummary(0.03, 0.01)).toBe("More buying · 75% buys / 25% sells");
  expect(flowSummary(1, 2)).toBe("More selling · 33% buys / 67% sells");
});

it("warns at 15 seconds and rejects unknown or implausible timestamps", () => {
  expect(snapshotAge(1000, 15999).warning).toBe(false);
  expect(snapshotAge(1000, 16000).warning).toBe(true);
  expect(snapshotAge(0, 16000).warning).toBe(true);
  expect(snapshotAge(31000, 16000).warning).toBe(true);
});
