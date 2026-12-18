// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from "vitest";
import {
  _resetMoves, binanceSymbol, checkMoves, copyText, getFollows, isFollowing, moveLine, toggleFollow,
  type TraderMove, type TraderPosition,
} from "../topTraders";

const A = "0x" + "a1".repeat(20);
const B = "0x" + "b2".repeat(20);

const pos: TraderPosition = {
  coin: "BTC", side: "LONG", size: 2, usd: 194000, entry: 95000, mark: 97000, lev: 10, lev_type: "cross",
  liq: 86000, upnl: 4000, roe: 21, margin: 19400, stop: 93000, tp: [105000, 110000],
};

const move = (over: Partial<TraderMove> = {}): TraderMove => ({
  id: "x", addr: A, name: "Alpha", rank: 1, coin: "ETH", kind: "OPEN", side: "SHORT", before: 0, after: -10,
  usd: 35000, size_usd: 35000, entry: 3500, lev: 5, liq: 4200, mark: 3500, time: 1000, ...over,
});

describe("top traders", () => {
  beforeEach(() => {
    localStorage.clear();
    while (getFollows().length) toggleFollow(getFollows()[0], 99);
    _resetMoves();
  });

  it("copy text has everything to place the trade by hand", () => {
    const t = copyText(pos, { name: "Alpha", addr: A, pnl_30d: 800000 });
    expect(t).toContain("LONG BTC");
    expect(t).toContain("Entry 95,000.00");
    expect(t).toContain("Leverage 10x cross");
    expect(t).toContain("Stop 93,000.00");
    expect(t).toContain("Take profit 105,000.00 / 110,000.00");
    expect(t).toContain("liquidation price 86,000.00");
    expect(t).toContain(A);
    expect(t).toContain("not advice");
    expect(copyText({ ...pos, stop: undefined, tp: undefined }, { addr: A })).toContain("no stop order set");
  });

  it("maps Hyperliquid's per-1000 coins to Binance symbols", () => {
    expect(binanceSymbol("BTC")).toBe("BTCUSDT");
    expect(binanceSymbol("kPEPE")).toBe("1000PEPEUSDT");
  });

  it("follow keeps to the plan's limit", () => {
    expect(toggleFollow({ addr: A, name: "Alpha" }, 1)).toBe(true);
    expect(toggleFollow({ addr: B }, 1)).toBe(false);
    expect(isFollowing(A) && !isFollowing(B)).toBe(true);
    expect(JSON.parse(localStorage.getItem("fr.traders.follow.v1") || "[]")).toEqual([{ addr: A, name: "Alpha" }]);
    expect(toggleFollow({ addr: A }, 1)).toBe(true);
    expect(isFollowing(A)).toBe(false);
  });

  it("moves: first check only sets the start, then each new move once, oldest first", async () => {
    toggleFollow({ addr: A }, 5);
    const asked: string[] = [];
    let answer = { moves: [move({ id: "old", time: 500 })], watching: [A], limit: 5, error: "", ts: 1000 };
    const fetcher = async (p: string) => { asked.push(p); return answer; };
    expect(await checkMoves(fetcher)).toEqual([]);
    expect(asked[0]).toBe(`/api/traders/moves?addrs=${A}&since=0`);
    answer = { ...answer, ts: 70_000, moves: [move({ id: "n2", time: 65_000 }), move({ id: "n1", time: 64_000 }), move({ id: "old", time: 500 })] };
    expect((await checkMoves(fetcher)).map((m) => m.id)).toEqual(["n1", "n2"]);
    expect(await checkMoves(fetcher)).toEqual([]);
    expect(asked[2]).toContain("since=65000");
  });

  it("plain sentence for a move", () => {
    expect(moveLine(move())).toBe("Alpha opened a short ETH ($35.0K now)");
    expect(moveLine(move({ kind: "CLOSE", name: "" }))).toBe(`${A.slice(0, 6)}…${A.slice(-4)} closed a short ETH`);
    expect(moveLine(move({ kind: "FLIP", side: "LONG", size_usd: 2e6 }))).toBe("Alpha flipped to long ETH ($2.00M now)");
  });
});
