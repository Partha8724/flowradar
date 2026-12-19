// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { cannotAdd, describe as say, evaluate, normSymbol, ruleLimit, runnable, type AlertRule, type EngineState, type Feed, type FeedCoin } from "../alertRules";
import { paneLimit } from "../pages/Charts";
import { heat } from "../pages/LiqMap";

const coin = (p: Partial<FeedCoin> = {}): FeedCoin => ({ price: 100, signal: "NEUTRAL", market: "futures", whales: [], liqs: [], ...p });
const feed = (c: Record<string, Partial<FeedCoin>>): Feed => ({ coins: Object.fromEntries(Object.entries(c).map(([k, v]) => [k, coin(v)])), now: 0 });
const rule = (p: Partial<AlertRule>): AlertRule => ({ id: "r1", kind: "above", symbol: "BTCUSDT", value: 100, dir: "any", repeat: false, on: true, created: 0, ...p });
const empty: EngineState = { last: {}, hist: {}, sig: {} };

describe("plan limits", () => {
  it("free 1, lite 5, pro / trial / owner 20", () => {
    expect([ruleLimit("free"), ruleLimit("lite"), ruleLimit("pro"), ruleLimit("trial"), ruleLimit("owner"), ruleLimit(undefined)]).toEqual([1, 5, 20, 20, 20, 1]);
    expect([paneLimit("free"), paneLimit("lite"), paneLimit("pro")]).toEqual([2, 4, 4]);
  });
  it("free plan: one rule, free coins only", () => {
    const free = ["BTCUSDT", "ETHUSDT"];
    expect(cannotAdd([], "free", "BTCUSDT", free, false)).toBeNull();
    expect(cannotAdd([], "free", "XRPUSDT", free, false)).toMatch(/BTC and ETH/);
    expect(cannotAdd([rule({})], "free", "ETHUSDT", free, false)).toMatch(/1 alert/);
    expect(cannotAdd([rule({ on: false })], "free", "ETHUSDT", free, false)).toBeNull(); // an off rule doesn't count
    expect(cannotAdd([rule({})], "lite", "XRPUSDT", free, true)).toBeNull();
    expect(cannotAdd([], "lite", null, free, true)).toMatch(/coin/);
  });
  it("runs only what the plan allows, oldest first", () => {
    const rules = [rule({ id: "a", created: 3 }), rule({ id: "b", created: 1, symbol: "XRPUSDT" }), rule({ id: "c", created: 2 })];
    expect(runnable(rules, "free", ["BTCUSDT"], false).map((r) => r.id)).toEqual(["c"]);
    expect(runnable(rules, "lite", ["BTCUSDT"], true).map((r) => r.id)).toEqual(["b", "c", "a"]);
  });
  it("reads coins the way people type them", () => {
    expect([normSymbol("btc"), normSymbol(" Eth/usdt "), normSymbol(""), normSymbol("x")]).toEqual(["BTCUSDT", "ETHUSDT", null, null]);
  });
});

describe("evaluate", () => {
  it("price above needs a cross, then turns off unless it repeats", () => {
    const r = rule({ kind: "above", value: 100 });
    const a = evaluate([r], feed({ BTCUSDT: { price: 101 } }), empty, 1000);
    expect(a.fired).toHaveLength(0); // first look: no cross yet
    const b = evaluate(a.rules, feed({ BTCUSDT: { price: 99 } }), a.state, 2000);
    expect(b.fired).toHaveLength(0);
    const c = evaluate(b.rules, feed({ BTCUSDT: { price: 100.5 } }), b.state, 3000);
    expect(c.fired[0].title).toMatch(/BTC ABOVE/);
    expect(c.rules[0].on).toBe(false);
    const rep = evaluate([{ ...r, repeat: true }], feed({ BTCUSDT: { price: 100.5 } }), b.state, 3000);
    expect(rep.rules[0].on).toBe(true);
  });
  it("price below", () => {
    const st = { ...empty, last: { BTCUSDT: 101 } };
    expect(evaluate([rule({ kind: "below", value: 100 })], feed({ BTCUSDT: { price: 99 } }), st, 1).fired[0].kind).toBe("sell");
  });
  it("percent move within 15 minutes, by direction", () => {
    const st = { ...empty, hist: { BTCUSDT: [[0, 100]] as [number, number][] }, last: { BTCUSDT: 100 } };
    expect(evaluate([rule({ kind: "move", value: 2 })], feed({ BTCUSDT: { price: 102.5 } }), st, 60_000).fired[0].title).toMatch(/UP \+2\.50% IN 1 MIN/);
    expect(evaluate([rule({ kind: "move", value: 2, dir: "down" })], feed({ BTCUSDT: { price: 102.5 } }), st, 60_000).fired).toHaveLength(0);
    expect(evaluate([rule({ kind: "move", value: 2 })], feed({ BTCUSDT: { price: 102.5 } }), st, 20 * 60_000).fired).toHaveLength(0); // too old
  });
  it("whale trade at or above the size, newer than the rule", () => {
    const whales = [{ time: 5, side: "SELL", usd: 2e6, price: 99, market: "spot" }, { time: 6, side: "BUY", usd: 5e5, price: 99, market: "spot" }];
    const f = feed({ BTCUSDT: { whales } });
    expect(evaluate([rule({ kind: "whale", value: 1e6 })], f, empty, 10).fired[0].title).toBe("WHALE SELL BTC $2.00M");
    expect(evaluate([rule({ kind: "whale", value: 1e6, dir: "up" })], f, empty, 10).fired).toHaveLength(0);
    expect(evaluate([rule({ kind: "whale", value: 1e6, created: 7 })], f, empty, 10).fired).toHaveLength(0);
  });
  it("liquidations: up = shorts liquidated, down = longs", () => {
    const liqs = [{ time: 5, side: "LONG" as const, usd: 8e5, price: 95, venue: "OKX" }];
    expect(evaluate([rule({ kind: "liq", value: 5e5, dir: "down" })], feed({ BTCUSDT: { liqs } }), empty, 10).fired[0].title).toBe("LONG LIQUIDATED BTC $800.0K");
    expect(evaluate([rule({ kind: "liq", value: 5e5, dir: "up" })], feed({ BTCUSDT: { liqs } }), empty, 10).fired).toHaveLength(0);
  });
  it("order flow: fires when the 5-min signal turns heavy", () => {
    const st = { ...empty, sig: { BTCUSDT: "LEAN_BUY" } };
    expect(evaluate([rule({ kind: "flow", dir: "up" })], feed({ BTCUSDT: { signal: "HEAVY_BUY" } }), st, 10).fired[0].title).toBe("HEAVY BUYING BTC");
    expect(evaluate([rule({ kind: "flow", dir: "down" })], feed({ BTCUSDT: { signal: "HEAVY_BUY" } }), st, 10).fired).toHaveLength(0);
    expect(evaluate([rule({ kind: "flow" })], feed({ BTCUSDT: { signal: "HEAVY_BUY" } }), empty, 10).fired).toHaveLength(0); // first look
  });
  it("off rules and coins missing from the feed never fire", () => {
    const st = { ...empty, last: { BTCUSDT: 99 } };
    expect(evaluate([rule({ on: false })], feed({ BTCUSDT: { price: 101 } }), st, 1).fired).toHaveLength(0);
    expect(evaluate([rule({ symbol: "XRPUSDT" })], feed({ BTCUSDT: { price: 101 } }), st, 1).fired).toHaveLength(0);
  });
  it("describes rules in plain words", () => {
    expect(say(rule({ kind: "liq", value: 1e6, dir: "down" }))).toBe("BTC longs liquidated, $1.00M or more");
    expect(say(rule({ kind: "flow", dir: "any", symbol: "ETHUSDT" }))).toBe("ETH heavy buying or selling (5 min)");
  });
});

describe("liquidation map colours", () => {
  it("fades in from transparent violet to bright yellow", () => {
    expect(heat(0)).toBe("rgba(40,16,70,0.150)");
    expect(heat(1)).toBe("rgba(255,230,60,1.000)");
  });
});
