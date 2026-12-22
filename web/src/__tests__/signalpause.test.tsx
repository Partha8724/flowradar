// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { pausedText } from "../pages/Signals";
import { chainText } from "../pages/Record";

describe("paused signals and the record's chain check", () => {
  it("says why the signals are paused, with the test's own numbers", () => {
    const t = pausedText({ signals: 13962, dev_pct: -0.315, held_pct: -0.391, dev_gross: -0.015, held_gross: -0.091, coins: 30, months: 18, dev_until: "2026-06-25" });
    expect(t).toContain("13,962 signals");
    expect(t).toContain("they lost 0.32% per signal");
    expect(t).toContain("0.39% in the months held back");
    expect(t).not.toContain("lost -");
  });

  it("explains a forked chain instead of a bare BROKEN, and never calls it intact", () => {
    const fork = chainText({ chain_ok: false, chain: { edited: 0, unlinked: 2, forks: 3, first_break: Date.UTC(2026, 11, 21, 15), last_break: Date.UTC(2026, 11, 22, 6), intact_since: Date.UTC(2026, 11, 22, 7) } });
    expect(fork).toMatch(/^NOT intact/);
    expect(fork).toContain("3 times two rows point to the same earlier row");
    expect(fork).toContain("2 rows point to a row that is not in the record");
    expect(fork).toContain("two of our servers");
    const edited = chainText({ chain_ok: false, chain: { edited: 1, unlinked: 0, forks: 0, first_break: 1, last_break: 1, intact_since: null } });
    expect(edited).toContain("changed after it was written");
    expect(edited).not.toContain("two of our servers");
    expect(chainText({ chain_ok: true })).toMatch(/^intact/);
  });
});
