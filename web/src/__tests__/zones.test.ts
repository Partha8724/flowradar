// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { spread, zoneWords } from "../zoneLayer";
import { tune } from "../alerts";
import { zoneSays } from "../components/ZoneLive";
import { picked, zoneQuery, zonesOf, type ZoneFlow , zoneSignal } from "../zones";

const d = { support: [44000], resistance: [46000], zones: [{ kind: "DZ", lo: 43000, hi: 43200 }], gaps: [], atr: 400 };

describe("live zones", () => {
  it("only the kind of zone the trader picked", () => {
    const all = { ...d, blocks: [{ kind: "BOB", lo: 42000, hi: 42500 }, { kind: "SOB", lo: 47000, hi: 47400 }] };
    expect(zonesOf(all, 44100, picked("blocks")).map((z) => z.label)).toEqual(["Order block (buy)", "Order block (sell)"]);
    expect(zonesOf(all, 44100, picked("all"))).toHaveLength(5);
  });
  it("labels never cover each other, and buys are not invented", () => {
    const y = spread([100, 102, 300, 101], 40, 20, 400);
    const s = [...y].sort((a, b) => a - b);
    for (let i = 1; i < s.length; i++) expect(s[i] - s[i - 1]).toBeGreaterThanOrEqual(40);
    expect(Math.min(...spread([395, 396, 397], 40, 20, 400))).toBeGreaterThanOrEqual(20);
    const f = (buys: number | null) => ({ win: { "5m": { trades: 9, buys, sells: buys === null ? null : 9 - buys, buy: 1000, sell: 500 } } }) as unknown as ZoneFlow;
    expect(zoneWords(f(6), "5m").buys).toContain("6 buys");
    expect(zoneWords(f(null), "5m").buys).toContain("bought");
    expect(zoneWords(undefined, "5m").none).toBe(true);
  });
  it("nearest first, a thin band around a level, only the layers shown", () => {
    const z = zonesOf(d, 44100, { levels: true, zones: true, gaps: true });
    expect(z.map((x) => x.label)).toEqual(["Support", "Demand zone", "Resistance"]);
    expect([z[0].lo, z[0].hi]).toEqual([43900, 44100]);
    expect(zonesOf(d, 44100, { levels: false, zones: true, gaps: false })).toHaveLength(1);
    expect(zoneQuery(z)).toBe("43900-44100,43000-43200,45900-46100");
    expect(zoneQuery([{ ...z[0], lo: 0.00000123, hi: 0.0000013 }])).toBe("0.00000123-0.0000013");
  });
  it("speaks plainly", () => {
    const z = (buy: number, sell: number, trades = 9, last: number | null = 1) => ({ win: { "5m": { trades, buy, sell } }, last }) as unknown as ZoneFlow;
    expect(zoneSays(z(70, 30), "5m")).toContain("Buyers");
    expect(zoneSays(z(30, 70), "5m")).toContain("Sellers");
    expect(zoneSays(z(0, 0, 0), "5m")).toContain("No trades");
    expect(zoneSays(z(0, 0, 0, null), "5m")).toContain("not been here");
  });
  it("your own alert rings three times, up for buy and down for sell", () => {
    expect(tune("buy", true)).toHaveLength(9);
    expect(tune("buy", false).map((n) => n[1])).toEqual([659, 880, 1175]);
    expect(tune("sell", false)[2][1]).toBeLessThan(tune("sell", false)[0][1]);
  });
});

describe("zone signal", () => {
  const p = (new_long: number, new_short: number, long_close = 0, short_close = 0) => ({ new_long, new_short, long_close, short_close });
  it("names a side only when it is clearly bigger", () => {
    expect(zoneSignal(p(100_000, 20_000))?.text).toBe("Longs are entering");
    expect(zoneSignal(p(20_000, 100_000))?.text).toBe("Shorts are entering");
    expect(zoneSignal(p(10_000, 5_000, 80_000, 10_000))?.text).toBe("Positions are closing");
    expect(zoneSignal(p(50_000, 45_000))?.text).toBe("No clear side");
    expect(zoneSignal(p(100, 0))).toBeNull();
    expect(zoneSignal(null)).toBeNull();
  });
});
