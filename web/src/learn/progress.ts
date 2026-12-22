import { useSyncExternalStore } from "react";

/** Which lessons are finished and the practice score, kept in this browser only. */
export interface Progress { done: string[]; played: number; right: number; streak: number; best: number }
const KEY = "fr.learn.v1";
const ZERO: Progress = { done: [], played: 0, right: 0, streak: 0, best: 0 };

function load(): Progress {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) || "null");
    if (v && Array.isArray(v.done)) return { ...ZERO, ...v };
  } catch { /* storage blocked or broken */ }
  return ZERO;
}
let p: Progress = load();
const subs = new Set<() => void>();
function set(n: Progress) {
  p = n;
  try { localStorage.setItem(KEY, JSON.stringify(n)); } catch { /* storage blocked */ }
  subs.forEach((f) => f());
}
export const finishLesson = (id: string) => { if (!p.done.includes(id)) set({ ...p, done: [...p.done, id] }); };
export function addGuess(right: boolean) {
  const streak = right ? p.streak + 1 : 0;
  set({ ...p, played: p.played + 1, right: p.right + (right ? 1 : 0), streak, best: Math.max(p.best, streak) });
}
export const resetPractice = () => set({ ...p, played: 0, right: 0, streak: 0, best: 0 });
export function useProgress(): Progress {
  return useSyncExternalStore((f) => { subs.add(f); return () => { subs.delete(f); }; }, () => p);
}
