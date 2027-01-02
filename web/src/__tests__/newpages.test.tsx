// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

const billing = { enabled: true, free_coins: ["BTCUSDT", "ETHUSDT"], plans: [], networks: [], trial_days: 3, access: { tier: "free", features: [], exp: 0, id: "" } };
vi.mock("../components/Billing", () => ({
  useBilling: () => billing,
  useAccess: () => billing.access,
  TrialOrPro: () => <button>Free trial</button>,
  Paywall: ({ title }: { title?: string }) => <div>Locked: {title}</div>,
}));
const updates: number[] = [];
vi.mock("lightweight-charts", () => {
  let last = 0;
  // like the real library: updating a bar older than the newest one throws
  const update = (b: { time: number }) => { if (b.time < last) throw new Error("Cannot update oldest data"); last = b.time; updates.push(b.time); };
  const setData = (rows: { time: number }[]) => { last = rows.length ? rows[rows.length - 1].time : 0; };
  const series = { setData, update, applyOptions: vi.fn() };
  const chart = { subscribeCrosshairMove: vi.fn(), timeScale: () => ({ subscribeVisibleTimeRangeChange: vi.fn(), setVisibleRange: vi.fn(), setVisibleLogicalRange: vi.fn(), scrollToRealTime: vi.fn(), fitContent: vi.fn() }), addCandlestickSeries: () => Object.assign(series, { attachPrimitive: () => undefined }), addHistogramSeries: () => series, priceScale: () => ({ applyOptions: vi.fn() }), remove: vi.fn() };
  return { createChart: () => chart, ColorType: { Solid: "solid" } };
});

import Alerts from "../pages/Alerts";
import { _resetRules } from "../alertRules";
import LiqMap from "../pages/LiqMap";
import Charts from "../pages/Charts";

function mockFetch(handler: (url: string) => [number, unknown]) {
  globalThis.fetch = vi.fn(async (u: RequestInfo | URL) => {
    const [status, body] = handler(String(u));
    return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  }) as typeof fetch;
}

afterEach(() => {
  cleanup();
  _resetRules();
  localStorage.clear();
});

describe("Alerts page", () => {
  it("adds one free alert on BTC, then asks to upgrade for a second", () => {
    render(<Alerts />);
    expect(screen.getByText(/nothing checks your alerts/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Price (USDT)"), { target: { value: "150000" } });
    fireEvent.click(screen.getByRole("button", { name: "Add alert" }));
    expect(screen.getByText("BTC goes above 150,000.00")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Add alert" }));
    expect(screen.getByText(/The free plan has 1 alert/)).toBeTruthy();
  });
  it("free plan: other coins need Lite or Pro", () => {
    render(<Alerts />);
    fireEvent.change(screen.getByLabelText("Coin"), { target: { value: "xrp" } });
    fireEvent.change(screen.getByLabelText("Price (USDT)"), { target: { value: "3" } });
    fireEvent.click(screen.getByRole("button", { name: "Add alert" }));
    expect(screen.getByText(/alerts work for BTC and ETH/)).toBeTruthy();
  });
});

describe("Liquidation map page", () => {
  it("draws the map and the clusters, and says it is an estimate", async () => {
    const t0 = 1_700_000_000_000;
    mockFetch(() => [200, {
      symbol: "BTCUSDT", range: "1d", time: t0, estimate: true, source: "Binance", interval: "5m", price: 100, lo: 88, hi: 112, bins: 4, max: 10,
      times: [t0, t0 + 300_000], candles: [[100, 101, 99, 100], [100, 101, 99, 100]], matrix: [[0, 5, 0, 0], [0, 10, 0, 3]],
      leverage_mix: [{ leverage: 10, share: 0.3 }], mmr: 0.004,
      levels: { above: [{ price: 109, usd: 3 }], below: [{ price: 94, usd: 10 }], near: { "10": { longs: 10, shorts: 3 } } }, real: [],
    }]);
    render(<LiqMap symbol="BTCUSDT" />);
    await waitFor(() => expect(screen.getByText("Biggest estimated clusters")).toBeTruthy());
    expect(screen.getByText(/The colours are an estimate, not exchange data/)).toBeTruthy();
    expect(screen.getByText(/30% at 10x/)).toBeTruthy();
  });
  it("shows the lock for a paid coin", async () => {
    mockFetch(() => [402, { error: "This is part of the paid plans.", locked: true, feature: "data" }]);
    render(<LiqMap symbol="XRPUSDT" />);
    await waitFor(() => expect(screen.getByText("Locked: Liquidation map for XRP")).toBeTruthy());
  });
});

describe("Charts page", () => {
  it("links both symbols while keeping spot and futures distinct", async () => {
    mockFetch(() => [200, { candles: [[1, 1, 2, 0.5, 1.5, 10, 5]] }]);
    render(<Charts parts={["multi"]} />);
    fireEvent.click(screen.getByRole("button",{name:"Spot / futures"}));
    fireEvent.click(screen.getByRole("button",{name:"ETH"}));
    const saved=JSON.parse(localStorage.getItem("fr.charts.v1")!);
    expect(saved.panes.slice(0,2).map((p:{coin:string;market:string})=>[p.coin,p.market])).toEqual([["ETH","spot"],["ETH","futures"]]);
    await waitFor(()=>expect(screen.getAllByText(/across loaded bars/)).toHaveLength(2));
  });
  it("free: 2 charts, 4 is locked, a paid coin shows the upgrade", async () => {
    mockFetch(() => [200, { candles: [[1, 1, 2, 0.5, 1.5, 10, 5]] }]);
    localStorage.setItem("fr.charts.v1", JSON.stringify({ n: 4, panes: [{ coin: "BTC", market: "futures", interval: "15m" }, { coin: "XRP", market: "spot", interval: "1h" }] }));
    render(<Charts parts={["multi"]} />);
    expect((screen.getByRole("button", { name: "4 charts" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getAllByLabelText("Coin")).toHaveLength(2);
    expect(screen.getByText("XRP charts are in Lite and Pro.")).toBeTruthy();
    await waitFor(() => expect(screen.getByText(/across loaded bars/)).toBeTruthy());
  });
  it("a refresh only updates the newest bars, so the chart keeps updating", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let call = 0;
    mockFetch(() => [200, { candles: (call++ === 0 ? [100, 200, 300] : [200, 300, 400]).map((t) => [t, 1, 2, 0.5, 1.5, 10, 5]) }]);
    localStorage.setItem("fr.chartZones", "off"); // only the candle requests are counted here
    localStorage.setItem("fr.charts.v1", JSON.stringify({ n: 1, panes: [{ coin: "BTC", market: "futures", interval: "15m" }] }));
    render(<Charts parts={["multi"]} />);
    await waitFor(() => expect(call).toBe(1));
    await vi.advanceTimersByTimeAsync(15_000);
    await waitFor(() => expect(updates).toContain(400));
    expect(screen.queryByText(/Retrying/)).toBeNull();
    vi.useRealTimers();
  });
});
