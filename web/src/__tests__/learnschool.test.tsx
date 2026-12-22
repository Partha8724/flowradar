// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AlertRule } from "../alertRules";
import { hintText } from "../learn/Practice";
import { LESSONS } from "../learn/lessonList";
import { LessonPath, LessonPlayer, nextLesson } from "../learn/Lessons";
import { addGuess, resetPractice } from "../learn/progress";
import { leftAfter } from "../learn/Tools";
import { learnTab, startLayers } from "../pages/Learn";
import { merge } from "../telegram";

beforeEach(() => { vi.stubGlobal("matchMedia", () => ({ matches: true, addEventListener() {}, removeEventListener() {} })); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("chart school", () => {
  it("every lesson is complete and every quiz has its answer", () => {
    expect(new Set(LESSONS.map((l) => l.id)).size).toBe(LESSONS.length);
    for (const l of LESSONS) {
      const all = [l.title, l.goal, ...l.steps.map((s) => s.t), ...l.quiz.flatMap((q) => [q.q, q.why, ...q.opts])];
      for (const t of all) {
        expect(t.length).toBeGreaterThan(1);
      }
      expect(l.quiz.length).toBeGreaterThan(0);
      for (const q of l.quiz) expect(q.opts[q.a]).toBeDefined();
      for (const s of [...l.steps, ...l.quiz]) if (s.d?.vol) expect(s.d.vol.length).toBe(s.d.bars.length);
      for (const s of l.steps) for (const m of s.d?.marks ?? []) expect(s.d!.bars[m.i]).toBeDefined();
      for (const s of l.steps) for (const [o, h, lo, c] of s.d?.bars ?? []) expect(h >= Math.max(o, c) && lo <= Math.min(o, c), `${l.id} ${[o, h, lo, c]}`).toBe(true);
    }
    expect(LESSONS.filter((l) => l.free).map((l) => l.id)).toEqual(["candle", "trend", "levels", "volume", "turns", "safe"]);
  });

  it("a lesson can be finished from start to end and is then marked done", () => {
    render(<LessonPlayer id="trend" />);
    const l = LESSONS.find((x) => x.id === "trend")!;
    for (let i = 0; i < l.steps.length; i++) fireEvent.click(screen.getByText("Next"));
    for (const q of l.quiz) {
      fireEvent.click(screen.getByText(q.opts[q.a]));
      expect(screen.getByText("Right!")).toBeTruthy();
      fireEvent.click(screen.getByText("Next"));
    }
    expect(screen.getByText("Lesson done")).toBeTruthy();
    cleanup();
    render(<LessonPath />);
    expect(screen.getByText(`1 of ${LESSONS.length} done`)).toBeTruthy();
    expect(nextLesson(["candle", "trend"])?.id).toBe("levels");
  });

  it("routes, layers, hints and the small sums", () => {
    expect([[], ["lesson", "rsi"], ["practice"], ["words"], ["BTC", "1h"]].map(learnTab)).toEqual(["lessons", "lessons", "practice", "words", "chart"]);
    expect(Object.entries(startLayers(undefined)).filter(([, v]) => v).map(([k]) => k)).toEqual(["patterns", "levels", "volume"]);
    expect(Object.entries(startLayers("rsi")).filter(([, v]) => v).map(([k]) => k)).toEqual(["volume", "rsi"]);
    expect(Object.values(startLayers("all")).every(Boolean)).toBe(true);
    expect(leftAfter(10, 2)).toBeCloseTo(81);
    expect(hintText({ kind: "support", side: "bull" })).toContain("support");
    resetPractice(); addGuess(true); addGuess(false);
    expect(JSON.parse(localStorage.getItem("fr.learn.v1")!)).toMatchObject({ played: 2, right: 1, streak: 0, best: 1 });
  });

  it("alert lists of a browser and the account come together once, then the account's list wins", () => {
    const r = (id: string) => ({ id }) as AlertRule;
    expect(merge([r("a")], null, true)).toEqual({ rules: [r("a")], push: true });
    expect(merge([r("a"), r("b")], [r("b")], true)).toEqual({ rules: [r("b"), r("a")], push: true });
    expect(merge([r("a"), r("b")], [r("b")], false)).toEqual({ rules: [r("b")], push: false });
  });
});
