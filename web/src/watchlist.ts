import { useSyncExternalStore } from "react";

/** Starred coins, kept only in this browser (no account needed). Stored as bases: "BTC", "ETH". */
const KEY = "fr.watchlist.v1";

function load(): string[] {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) || "[]");
    return Array.isArray(v) ? v.filter((x) => typeof x === "string").map((x) => x.toUpperCase()).slice(0, 200) : [];
  } catch {
    return [];
  }
}

let list = load();
const listeners = new Set<() => void>();
const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => { listeners.delete(l); };
};

export function getWatchlist(): string[] {
  return list;
}

export function isStarred(base: string): boolean {
  return list.includes(base.toUpperCase());
}

export function toggleStar(base: string) {
  const b = base.toUpperCase();
  list = list.includes(b) ? list.filter((x) => x !== b) : [...list, b];
  try {
    localStorage.setItem(KEY, JSON.stringify(list));
  } catch {
    /* ignore */
  }
  listeners.forEach((l) => l());
}

export function useWatchlist(): string[] {
  return useSyncExternalStore(subscribe, () => list);
}
