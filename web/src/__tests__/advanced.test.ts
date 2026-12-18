// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { fundingText, fundingYearly } from "../components/FuturesData";
import { journalHeadline, type JournalSummary } from "../components/Journal";
import { noteWindow, type Note } from "../components/DailyNote";

const base: JournalSummary = { trips: 0, closed: 0, open: 0, wins: 0, losses: 0, win_rate: null, net_usd: 0, fees_usd: 0, avg_win: null, avg_loss: null, flags: [], flagged_net_usd: 0 };

describe("futures data words", () => {
  it("says who pays funding", () => {
    expect(fundingText(0.0001)).toBe("0.0100% per 8h, longs pay shorts");
    expect(fundingText(-0.00025)).toBe("-0.0250% per 8h, shorts pay longs");
    expect(fundingText(0)).toBe("0.0000% per 8h, nobody pays");
  });
  it("turns an 8-hour rate into a yearly one", () => {
    expect(fundingYearly(0.0001)).toBe(10.95);
  });
});

describe("journal headline", () => {
  it("handles no trades and only open ones", () => {
    expect(journalHeadline(base, 7)).toBe("No trades in the last 7 days.");
    expect(journalHeadline({ ...base, trips: 1, open: 1 }, 3)).toBe("No closed trades in the last 3 days, 1 still open.");
  });
  it("sums up closed trades after fees", () => {
    expect(journalHeadline({ ...base, trips: 4, closed: 4, wins: 3, losses: 1, win_rate: 0.75, net_usd: 120.5, fees_usd: 8.2 }, 7))
      .toBe("4 closed trades in 7 days, won 75%, made $121 after $8 in fees.");
    expect(journalHeadline({ ...base, trips: 1, closed: 1, losses: 1, win_rate: 0, net_usd: -40, fees_usd: 2 }, 1))
      .toBe("1 closed trade in 1 day, won 0%, lost $40 after $2 in fees.");
  });
});

describe("daily note window", () => {
  it("says a full day when it has one", () => {
    const n: Note = { date: "2026-12-18", time: 0, since: 0, hours: 24, lines: [], partial: false, empty: true, note: "" };
    expect(noteWindow(n)).toBe("Covers the last 24 hours");
    expect(noteWindow({ ...n, partial: true, hours: 3 })).toMatch(/^Covers the last 3 hours \(since /);
  });
});
