// @vitest-environment jsdom
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../api";
import { readTraderInBrowser, roundTrips, stops, worstDrop } from "../hlBrowser";
import { loadTrader, type TraderDetail, type TraderRow } from "../topTraders";

const A = "0x" + "a1".repeat(20);

const answers: Record<string, unknown> = {
  clearinghouseState: {
    assetPositions: [
      { position: { coin: "BTC", szi: "1", entryPx: "95000", positionValue: "97000", unrealizedPnl: "2000", returnOnEquity: "0.2",
        liquidationPx: "80000", leverage: { type: "cross", value: 10 }, marginUsed: "9700" } },
      { position: { coin: "@107", szi: "5", positionValue: "10" } }, // spot: left out
    ],
    marginSummary: { accountValue: "1500000" },
  },
  frontendOpenOrders: [
    { coin: "BTC", isTrigger: true, reduceOnly: true, triggerPx: "90000", orderType: "Stop Market" },
    { coin: "BTC", isTrigger: true, isPositionTpsl: true, triggerPx: "110000", orderType: "Take Profit Market" },
  ],
  userFills: [
    { time: 2, coin: "BTC", side: "A", sz: "1", startPosition: "1", px: "97000", closedPnl: "500", fee: "5", dir: "Close Long" },
    { time: 1, coin: "BTC", side: "B", sz: "1", startPosition: "0", px: "96000", closedPnl: "0", fee: "5", dir: "Open Long" },
  ],
  portfolio: [["month", { accountValueHistory: [[1, "1000000"], [2, "1000000"]], pnlHistory: [[1, "0"], [2, "-1000"]] }]],
};

function hyperliquid() {
  const asked: string[] = [];
  const fetcher = vi.fn(async (_u: string, init?: RequestInit) => {
    const t = JSON.parse(String(init?.body)).type as string;
    asked.push(t);
    return new Response(JSON.stringify(answers[t]), { status: 200 });
  }) as unknown as typeof fetch;
  return { fetcher, asked };
}

const row = { addr: A, name: "Alpha", rank: 1, account: 1, pnl_30d: 800000, roi_30d: 25 } as unknown as TraderRow;

describe("trader card read by the browser", () => {
  it("gives the same card the server gives", async () => {
    const { fetcher, asked } = hyperliquid();
    const d = await readTraderInBrowser(A.toUpperCase().replace("0X", "0x"), row, fetcher);
    expect(asked).toEqual(["clearinghouseState", "frontendOpenOrders", "userFills", "portfolio"]); // one at a time
    expect(d.addr).toBe(A);
    expect(d.via).toBe("browser");
    expect(d.name).toBe("Alpha");
    expect(d.account).toBe(1500000);
    expect(d.positions).toHaveLength(1);
    expect(d.positions[0]).toMatchObject({ coin: "BTC", side: "LONG", mark: 97000, lev: 10, stop: 90000, tp: 110000, roe: 20 });
    expect(d.trades).toMatchObject({ closed: 1, wins: 1, win_rate: 100 });
    expect(d.worst_drop_30d).toEqual({ usd: 1000, pct: 0.1 });
    expect(d.fills[0].dir).toBe("Close Long");
    expect(d.results?.pnl_30d).toBe(800000);
  });

  it("keeps every stop when there are several, and reads a flip as a closed trade", () => {
    const s = stops([
      { coin: "ETH", isTrigger: true, reduceOnly: true, triggerPx: "3000", orderType: "Stop Market" },
      { coin: "ETH", isTrigger: true, reduceOnly: true, triggerPx: "2900", orderType: "Stop Limit" },
      { coin: "ETH", isTrigger: true, reduceOnly: false, triggerPx: "4000", orderType: "Take Profit Market" }, // opens: not a TP
    ]);
    expect(s.ETH).toEqual({ stop: [3000, 2900] });
    const t = roundTrips([{ time: 1, coin: "ETH", side: "A", sz: "3", startPosition: "1", closedPnl: "-50", fee: "1" }]);
    expect(t).toMatchObject({ closed: 1, wins: 0, win_rate: 0 });
    expect(worstDrop([["month", { pnlHistory: [[1, "5"]] }]])).toBeNull();
  });

  it("says when Hyperliquid refuses this browser too", async () => {
    const fetcher = vi.fn(async () => new Response("", { status: 429 })) as unknown as typeof fetch;
    await expect(readTraderInBrowser(A, row, fetcher)).rejects.toThrow("too many requests");
  });
});

describe("loadTrader", () => {
  const card = { addr: A, positions: [] } as unknown as TraderDetail;

  it("uses the server when it can", async () => {
    const { fetcher, asked } = hyperliquid();
    const d = await loadTrader(A, row, fetcher, async () => card);
    expect(d.via).toBe("server");
    expect(asked).toEqual([]);
  });

  it("reads from the browser when Hyperliquid refuses the server", async () => {
    const { fetcher } = hyperliquid();
    const d = await loadTrader(A, row, fetcher, async () => { throw new ApiError("Hyperliquid is busy", 502); });
    expect(d.via).toBe("browser");
    expect(d.positions[0].coin).toBe("BTC");
  });

  it("keeps a locked card locked", async () => {
    const { fetcher, asked } = hyperliquid();
    await expect(loadTrader(A, row, fetcher, async () => { throw new ApiError("Pro", 402); })).rejects.toMatchObject({ status: 402 });
    expect(asked).toEqual([]);
  });
});
