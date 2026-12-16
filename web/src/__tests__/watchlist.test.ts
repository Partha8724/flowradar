// @vitest-environment jsdom
import { describe, expect, it, vi } from "vitest";

describe("watchlist", () => {
  it("stars and unstars coins, kept in localStorage", async () => {
    localStorage.clear();
    vi.resetModules();
    const w = await import("../watchlist");
    expect(w.getWatchlist()).toEqual([]);
    w.toggleStar("btc");
    w.toggleStar("ETH");
    expect(w.isStarred("BTC")).toBe(true);
    expect(JSON.parse(localStorage.getItem("fr.watchlist.v1") || "[]")).toEqual(["BTC", "ETH"]);
    w.toggleStar("BTC");
    expect(w.getWatchlist()).toEqual(["ETH"]);
    vi.resetModules();
    const again = await import("../watchlist");
    expect(again.getWatchlist()).toEqual(["ETH"]); // survives a reload
  });
});
