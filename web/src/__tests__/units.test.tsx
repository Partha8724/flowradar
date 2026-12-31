// @vitest-environment jsdom
import { describe, expect, it, vi } from "vitest";
import { act, render, screen } from "@testing-library/react";
import { pct, plural, price, usd } from "../format";
import { pfText, type BoardRow } from "../components/BotArena";
import { featureName, planFor, trialAdj, trialLength, trialShort, type Billing } from "../components/Billing";
import DataState from "../components/DataState";

const billing: Billing = {
  enabled: true, trial_days: 3, free_coins: ["BTCUSDT"], networks: [],
  plans: [
    { key: "lite", name: "Lite", price: 5.99, days: 30, features: ["data", "alerts"], about: "" },
    { key: "pro", name: "Pro", price: 9.99, days: 30, features: ["data", "alerts", "forex", "positions", "signals"], about: "" },
  ],
  features: [
    { key: "data", name: "All coins live", plan: "lite" }, { key: "alerts", name: "Alerts", plan: "lite" },
    { key: "forex", name: "Gold & forex", plan: "pro" }, { key: "positions", name: "Big traders: longs, shorts", plan: "pro" },
    { key: "signals", name: "Signals", plan: "pro" },
  ],
  access: { tier: "free", features: [], exp: 0, id: "" },
};

describe("plan feature map", () => {
  it("longs/shorts, forex and signals need Pro; live data needs Lite", () => {
    expect(planFor(billing, "positions")?.name).toBe("Pro");
    expect(planFor(billing, "forex")?.name).toBe("Pro");
    expect(planFor(billing, "signals")?.name).toBe("Pro");
    expect(planFor(billing, "data")?.name).toBe("Lite");
    expect(featureName(billing, "positions")).toBe("Big traders: longs, shorts");
  });
  it("every lock agrees with the plans' own feature lists", () => {
    for (const f of billing.features!) expect(billing.plans.find((p) => p.key === f.plan)!.features).toContain(f.key);
  });
});

describe("free trial wording", () => {
  it("30 days reads as one month, other lengths as days", () => {
    expect(trialLength(30)).toBe("1 month");
    expect(trialAdj(30)).toBe("1-month");
    expect(trialShort(30)).toBe("1 month free");
    expect(trialLength(3)).toBe("3 days");
    expect(trialLength(1)).toBe("1 day");
    expect(trialAdj(7)).toBe("7-day");
    expect(trialShort(7)).toBe("7 days free");
  });
});

describe("number formatters", () => {
  it("money, percent and price", () => {
    expect(usd(1_250_000)).toMatch(/^\$1\.2[05]M$/);
    expect(usd(-850_700, true)).toMatch(/^[−-]\$850\.7K$/);
    expect(pct(1.234)).toBe("+1.23%");
    expect(pct(-0.5)).toBe("-0.50%");
    expect(pct(null)).toBe("—");
    expect(price(97_250)).toContain("97,250");
  });
  it("plural helper", () => {
    expect(plural(1, "coin")).toBe("1 coin");
    expect(plural(0, "coin")).toBe("0 coins");
    expect(plural(19, "more coin")).toBe("19 more coins");
    expect(plural(2, "person", "people")).toBe("2 people");
  });
});

describe("profit factor", () => {
  const row = (o: Partial<BoardRow>) => ({ trades: 0, profit_factor: null, ...o }) as BoardRow;
  it("never shows a fake number", () => {
    expect(pfText(row({ trades: 0 }))).toBe("—");
    expect(pfText(row({ trades: 5, profit_factor: null }))).toBe("No losses yet");
    expect(pfText(row({ trades: 9, profit_factor: 1.42 }))).toBe("1.42");
  });
});

describe("DataState", () => {
  it("loading -> error with Retry after 10 s", () => {
    vi.useFakeTimers();
    render(<DataState loaded={false} empty><p>rows</p></DataState>);
    expect(screen.getByLabelText("Loading")).toBeTruthy();
    act(() => { vi.advanceTimersByTime(10_001); });
    expect(screen.getByText("Couldn't load data.")).toBeTruthy();
    expect(screen.getByText("Retry")).toBeTruthy();
    vi.useRealTimers();
  });
  it("loaded shows the list; empty shows the message, never Loading", () => {
    const { rerender } = render(<DataState loaded empty={false}><p>rows</p></DataState>);
    expect(screen.getByText("rows")).toBeTruthy();
    rerender(<DataState loaded empty emptyText="No coin is up today."><p>rows</p></DataState>);
    expect(screen.getByText("No coin is up today.")).toBeTruthy();
    expect(screen.queryByText(/Loading/)).toBeNull();
  });
  it("plan-locked empty list offers the unlock link", () => {
    render(<DataState loaded empty locked={19} emptyText="Nothing for free coins.">{null}</DataState>);
    const a = screen.getByRole("link");
    expect(a.getAttribute("href")).toBe("#/pricing");
    expect(a.textContent).toContain("19 more coins");
  });
});
