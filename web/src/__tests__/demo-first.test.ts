// @vitest-environment jsdom
import { describe, expect, it, vi } from "vitest";

describe("Trade page opens on demo money", () => {
  it("ignores an old saved 'real money' choice", async () => {
    localStorage.setItem("fr.tradeMode", "live");
    vi.resetModules();
    const api = await import("../api");
    expect(api.getTradeMode()).toBe("demo");
    expect(localStorage.getItem("fr.tradeMode")).toBeNull();
  });
  it("a choice lasts only for this tab", async () => {
    const api = await import("../api");
    api.setTradeMode("live");
    expect(sessionStorage.getItem("fr.tradeMode")).toBe("live");
    expect(localStorage.getItem("fr.tradeMode")).toBeNull();
    sessionStorage.clear();
    expect(api.getTradeMode()).toBe("demo");
  });
});
