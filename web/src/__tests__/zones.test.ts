// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { tune } from "../alerts";
import { zoneSays } from "../components/ZoneLive";
import { zoneQuery, zonesOf, type ZoneFlow } from "../zones";

const d = { support: [44000], resistance: [46000], zones: [{ kind: "DZ", lo: 43000, hi: 43200 }], gaps: [], atr: 400 };

describe("live zones", () => {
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
