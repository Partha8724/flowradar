// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

const shown: number[] = []; // times of candles the chart shows, newest last
let click: ((p: { time?: number }) => void) | null = null;
vi.mock("lightweight-charts", () => {
  const series = {
    setData: (rows: { time: number }[]) => { shown.length = 0; shown.push(...rows.map((r) => r.time)); },
    update: (b: { time: number }) => { if (b.time < shown[shown.length - 1]) throw new Error("Cannot update oldest data"); if (b.time > shown[shown.length - 1]) shown.push(b.time); },
    applyOptions: vi.fn(), setMarkers: vi.fn(), createPriceLine: vi.fn(() => ({})), removePriceLine: vi.fn(),
  };
  const vol = { ...series, setData: vi.fn(), update: vi.fn() };
  const chart = {
    addCandlestickSeries: () => series, addHistogramSeries: () => vol, priceScale: () => ({ applyOptions: vi.fn() }),
    timeScale: () => ({ setVisibleLogicalRange: vi.fn() }), remove: vi.fn(),
    subscribeClick: (f: typeof click) => { click = f; }, unsubscribeClick: () => { click = null; },
  };
  return { createChart: () => chart, ColorType: { Solid: "solid" }, CrosshairMode: { Normal: 0 } };
});

import Replay from "../components/Replay";

const NOW = Math.floor(Date.now() / 1000 / 60) * 60;
const T0 = NOW - 2000 * 60;
const px = (t: number) => 100 * 1.01 ** ((t - T0) / 60); // +1% every candle
const urls: string[] = [];
globalThis.fetch = vi.fn(async (u: RequestInfo | URL) => {
  const url = String(u);
  urls.push(url);
  const q = new URL(url, "http://x").searchParams;
  const n = Number(q.get("limit"));
  const end = Number(q.get("end") || 0) || NOW;
  const last = Math.floor(end / 60) * 60;
  const rows = Array.from({ length: n }, (_, i) => { const t = last - (n - 1 - i) * 60; const c = px(t); return [t, c / 1.01, c, c / 1.01, c, 1000, 600]; });
  return new Response(JSON.stringify({ candles: rows, source: "binance" }), { status: 200, headers: { "Content-Type": "application/json" } });
}) as typeof fetch;

afterEach(() => {
  cleanup();
  urls.length = 0;
});

describe("Bar replay", () => {
  it("starts at a clicked candle, hides the future, plays one candle at a time and keeps practice P&L", async () => {
    const exit = vi.fn();
    render(<Replay market="spot" symbol="BTCUSDT" interval="1m" onExit={exit} />);
    await waitFor(() => expect(shown.length).toBeGreaterThan(900)); // picking: the recent candles
    expect(screen.getByText(/Click a candle/)).toBeTruthy();

    const start = T0 + 500 * 60;
    await act(async () => click?.({ time: start }));
    await waitFor(() => expect(shown[shown.length - 1]).toBe(start));
    expect(urls.some((u) => u.includes(`end=${start + 700 * 60}`))).toBe(true); // asked for candles around the start

    fireEvent.change(screen.getByLabelText("Practice amount in dollars"), { target: { value: "1000" } });
    fireEvent.click(screen.getByRole("button", { name: "Buy" }));
    expect(screen.getByText(/Long \$1,000\.00 at/)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Next/ }));
    expect(shown[shown.length - 1]).toBe(start + 60); // exactly one more candle
    expect(screen.getByText("+$10.00")).toBeTruthy(); // price +1%: +$10 on $1,000 open

    fireEvent.click(screen.getByRole("button", { name: "Close position" }));
    expect(screen.getByText(/1 closed trade, 100% won/)).toBeTruthy();
    expect(screen.getByText(/No open position/)).toBeTruthy();

    // keys: right arrow = next candle
    fireEvent.keyDown(screen.getByLabelText("Bar replay"), { key: "ArrowRight" });
    expect(shown[shown.length - 1]).toBe(start + 120);

    fireEvent.click(screen.getByRole("button", { name: "Exit replay" }));
    expect(exit).toHaveBeenCalled();
  });

  it("plays on its own and stops at the newest finished candle", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true, now: NOW * 1000 + 1000 }); // a minute must not pass mid-test
    try {
      render(<Replay market="spot" symbol="BTCUSDT" interval="1m" onExit={() => {}} />);
      await waitFor(() => expect(shown.length).toBeGreaterThan(900));
      const start = NOW - 5 * 60;
      await act(async () => click?.({ time: start }));
      await waitFor(() => expect(shown[shown.length - 1]).toBe(start));
      fireEvent.change(screen.getByLabelText("Speed"), { target: { value: "10" } });
      fireEvent.click(screen.getByRole("button", { name: "Play" }));
      await act(async () => { vi.advanceTimersByTime(2000); });
      await waitFor(() => expect(screen.getByText(/newest finished candle/)).toBeTruthy());
      expect(shown[shown.length - 1]).toBeLessThan(NOW); // the forming candle is never shown
    } finally {
      vi.useRealTimers();
    }
  });
});
