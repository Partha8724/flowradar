// @vitest-environment jsdom
import { describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import Tour, { showTour } from "../components/Tour";

describe("first-visit tour", () => {
  it("opens once, can be skipped with Esc, and is remembered", () => {
    vi.useFakeTimers();
    localStorage.clear();
    const { unmount } = render(<Tour />);
    act(() => { vi.advanceTimersByTime(1300); });
    expect(screen.getByRole("dialog")).toBeTruthy();
    expect(screen.getByText("Step 1 of 4")).toBeTruthy();
    fireEvent.keyDown(window, { key: "ArrowRight" });
    expect(screen.getByText("Step 2 of 4")).toBeTruthy();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(localStorage.getItem("fr.tourSeen")).toBe("1");
    unmount();
    render(<Tour />);
    act(() => { vi.advanceTimersByTime(2000); });
    expect(screen.queryByRole("dialog")).toBeNull(); // not shown again by itself
    act(() => { showTour(); });
    expect(screen.getByRole("dialog")).toBeTruthy(); // Help can open it again
    vi.useRealTimers();
  });
});
