// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { UpiCheckout, UpiStatus, cleanUtr, getClaims, rupees, upiLink } from "../components/Upi";

const upi = { enabled: true, upi_id: "shop@ybl", name: "Flow Radar", prices: { lite: 99, pro: 199 } };

afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.clear(); });

function fakeFetch(answers: Record<string, unknown>) {
  const calls: { path: string; body: unknown }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const path = new URL(url, "http://x").pathname;
    calls.push({ path, body: init?.body ? JSON.parse(String(init.body)) : null });
    return new Response(JSON.stringify(answers[path] ?? { error: "no" }), { status: answers[path] ? 200 : 404 });
  }));
  return calls;
}

describe("UPI helpers", () => {
  it("makes a UPI pay link with the exact amount", () => {
    const u = upiLink(upi, 99, "Lite");
    expect(u.startsWith("upi://pay?")).toBe(true);
    const q = new URLSearchParams(u.split("?")[1]);
    expect(q.get("pa")).toBe("shop@ybl");
    expect(q.get("am")).toBe("99.00");
    expect(q.get("cu")).toBe("INR");
    expect(q.get("pn")).toBe("Flow Radar");
  });
  it("accepts only a 12-digit UTR", () => {
    expect(cleanUtr("4123 4567 8901")).toBe("412345678901");
    expect(cleanUtr("12345")).toBe("");
    expect(rupees(199)).toBe("₹199");
  });
});

describe("UPI pay screen", () => {
  it("sends the UTR and keeps the claim for the status banner", async () => {
    const calls = fakeFetch({ "/api/billing/upi/request": { ok: true, claim: "FR-claim.x", id: "a1", plan: "lite", plan_name: "Lite", amount: 99, status: "pending", utr_end: "8901", created: 1, decided: 0, reason: "" } });
    render(<UpiCheckout plan={{ key: "lite", name: "Lite", days: 30 }} upi={upi} onClose={() => undefined} />);
    expect(screen.getByText("shop@ybl")).toBeTruthy();
    const btn = screen.getByText("I have paid, send the UTR") as HTMLButtonElement;
    expect(btn.disabled).toBe(true);
    fireEvent.change(screen.getByPlaceholderText(/12 digits/), { target: { value: "4123 4567 8901" } });
    expect(btn.disabled).toBe(false);
    await act(async () => { fireEvent.click(btn); });
    expect(calls.find((c) => c.path === "/api/billing/upi/request")?.body).toEqual({ plan: "lite", utr: "412345678901" });
    expect(screen.getByText("Payment sent for checking")).toBeTruthy();
    expect(getClaims()).toEqual(["FR-claim.x"]);
  });

  it("shows pending, then unlocks the plan once approved", async () => {
    localStorage.setItem("fr.upi", JSON.stringify(["FR-claim.x"]));
    fakeFetch({ "/api/billing/upi/status": { ok: true, id: "a1", plan: "pro", plan_name: "Pro", amount: 199, status: "approved", utr_end: "8901", created: 1, decided: 2, reason: "", license: "FR-lic.y", until: Date.now() + 86400000 } });
    await act(async () => { render(<UpiStatus />); });
    expect(await screen.findByText(/approved\. Pro is active/)).toBeTruthy();
    expect(localStorage.getItem("fr.license")).toBe("FR-lic.y");
  });

  it("shows the owner's reason when a payment is rejected", async () => {
    localStorage.setItem("fr.upi", JSON.stringify(["FR-claim.z"]));
    fakeFetch({ "/api/billing/upi/status": { ok: true, id: "b2", plan: "lite", plan_name: "Lite", amount: 99, status: "rejected", utr_end: "1111", created: 1, decided: 2, reason: "No payment found" } });
    await act(async () => { render(<UpiStatus />); });
    expect(await screen.findByText(/not approved: No payment found/)).toBeTruthy();
    expect(localStorage.getItem("fr.license")).toBeNull();
  });
});
