// @vitest-environment jsdom
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";

vi.mock("../components/Billing", () => ({
  useBilling: () => ({ enabled: true, accounts: true, user: null }),
}));

import MobileNav, { tabFor } from "../components/MobileNav";

describe("phone and app navigation", () => {
  it("lights the right tab for every page", () => {
    expect(tabFor("")).toBe("scanner");
    expect(tabFor("today")).toBe("today");
    expect(tabFor("signals")).toBe("signals");
    expect(tabFor("learn")).toBe("learn");
    for (const r of ["whales", "charts", "liquidations", "alerts", "forex", "metals", "bot", "strategies", "account", "pricing", "help", "app", "terms", "me", "signin?next=1"]) {
      expect(tabFor(r)).toBe("more");
    }
    expect(tabFor("coin")).toBeNull();
  });

  it("has five tabs with Learn, and More reaches every other page", () => {
    render(<MobileNav route="" />);
    const tabs = screen.getByRole("navigation", { name: "Main" });
    expect(tabs.querySelectorAll("a, button").length).toBe(5);
    expect(screen.getByRole("link", { name: "Learn" }).getAttribute("href")).toBe("#/learn");
    fireEvent.click(screen.getByRole("button", { name: "More" }));
    const sheet = screen.getByRole("dialog", { name: "More" });
    const hrefs = Array.from(sheet.querySelectorAll("a")).map((a) => a.getAttribute("href"));
    for (const h of ["#/whales", "#/charts", "#/liquidations", "#/alerts", "#/forex", "#/bot", "#/strategies", "#/account", "#/signals/record", "#/signin", "#/pricing", "#/help", "#/app", "#/terms"]) {
      expect(hrefs).toContain(h);
    }
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
