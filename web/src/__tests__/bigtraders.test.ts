// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from "vitest";
import { buildRow, lean, parse, readFromBrowser, _resetBrowserCache } from "../bigTraders";
import { assignSlots, direction, dotRadius, freshness, layout } from "../moneyFlow";

const STEP = 300_000;
const start = 1_700_000_000_000 - (1_700_000_000_000 % 1_800_000);
const rows = (n: number, first: number, step: number) =>
  Array.from({ length: n }, (_, i) => ({ symbol: "BTCUSDT", longAccount: (first + i * step).toFixed(4), shortAccount: "0", longShortRatio: "1", timestamp: start + i * STEP }));

describe("big traders maths (same as the server)", () => {
  it("now, changes, gap and chart", () => {
    const r = buildRow("BTCUSDT", { pos: parse(rows(289, 0.5, 0.0005)), acc: parse(rows(289, 0.6, 0)), all: parse(rows(289, 0.7, -0.0005)) })!;
    expect(r.top_pos_long).toBe(64.4);
    expect(r.lean).toBe("LONG");
    expect(r.top_acc_long).toBe(60);
    expect(r.all_long).toBe(55.6);
    expect(r.gap).toBe(8.8);
    expect(r.chg_1h).toBe(0.6);
    expect(r.chg_24h).toBe(14.4);
    expect(r.chart.length).toBe(49);
  });
  it("no history: no made-up changes", () => {
    const r = buildRow("ETHUSDT", { pos: parse([{ longAccount: "0.52", timestamp: 1000 }]) })!;
    expect(r.chg_1h).toBeUndefined();
    expect(r.all_long).toBeUndefined();
    expect(buildRow("ETHUSDT", {})).toBeNull();
  });
  it("labels", () => {
    expect([lean(60), lean(40), lean(50)]).toEqual(["LONG", "SHORT", "EVEN"]);
    expect(parse([{ longAccount: "x", timestamp: 1 }, { timestamp: 2 }]).size).toBe(0);
  });
});

describe("browser reads Binance when the server can't", () => {
  beforeEach(() => _resetBrowserCache());
  it("asks the three Binance addresses, 24h first, then only new points", async () => {
    const urls: string[] = [];
    const fetcher = vi.fn(async (u: string) => {
      urls.push(u);
      const limit = Number(new URL(u).searchParams.get("limit"));
      return new Response(JSON.stringify(rows(289, 0.55, 0).slice(-limit)));
    }) as unknown as typeof fetch;
    const a = await readFromBrowser(["BTCUSDT"], fetcher);
    expect(a.rows[0].top_pos_long).toBe(55);
    expect(urls.every((u) => u.startsWith("https://fapi.binance.com/futures/data/") && u.includes("limit=289"))).toBe(true);
    expect(urls.length).toBe(3);
    urls.length = 0;
    await readFromBrowser(["BTCUSDT"], fetcher);
    expect(urls.every((u) => u.includes("limit=6"))).toBe(true);
  });
  it("fails loudly instead of showing old numbers", async () => {
    const fetcher = vi.fn(async () => new Response("", { status: 451 })) as unknown as typeof fetch;
    await expect(readFromBrowser(["BTCUSDT"], fetcher)).rejects.toThrow("451");
  });
});

describe("money flow animation helpers", () => {
  it("coins keep their place on the ring", () => {
    const a = assignSlots(new Map(), ["BTC", "ETH", "SOL"], 8);
    const b = assignSlots(a, ["SOL", "XRP", "BTC"], 8);
    expect(b.get("BTC")).toBe(a.get("BTC"));
    expect(b.get("SOL")).toBe(a.get("SOL"));
    expect(b.get("XRP")).toBe(a.get("ETH")); // ETH left, XRP takes its free place
  });
  it("layout sizes by real money, colours by who traded more", () => {
    const slots = assignSlots(new Map(), ["BTCUSDT", "ETHUSDT"], 8);
    const n = layout([
      { symbol: "BTCUSDT", base: "BTC", buy_usd: 3e6, sell_usd: 1e6, net_usd: 2e6, count: 4, last: 0 },
      { symbol: "ETHUSDT", base: "ETH", buy_usd: 0, sell_usd: 1e6, net_usd: -1e6, count: 1, last: 0 },
    ], slots, 8, 600, 300);
    expect(n[0].r).toBeGreaterThan(n[1].r);
    expect(n[0].buyShare).toBe(0.75);
    expect(n[1].buyShare).toBe(0);
  });
  it("dots: size from dollars, buys go in, sells come out; freshness", () => {
    expect(dotRadius(10_000_000)).toBeGreaterThan(dotRadius(100_000));
    expect(direction({ s: "BTCUSDT", m: "spot", side: "BUY", usd: 1, t: 0 })).toBe("in");
    expect(direction({ s: "BTCUSDT", m: "spot", side: "SELL", usd: 1, t: 0 })).toBe("out");
    expect(freshness(0, 1000)).toBe("none");
    expect(freshness(1000, 5000)).toBe("live");
    expect(freshness(1000, 20_000)).toBe("stale");
  });
});
