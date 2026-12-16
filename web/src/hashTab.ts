import { useState } from "react";

/** A tab that lives in the address (#/bot/arena), so refresh and shared links open the same tab. */
export function useHashTab<T extends string>(tabs: readonly T[], fallback: () => T): [T, (t: T) => void] {
  const fromHash = (): T | null => {
    const p = location.hash.replace(/^#\/?/, "").split("/");
    return tabs.find((t) => t === p[1]) ?? null;
  };
  const [tab, setTab] = useState<T>(() => fromHash() ?? fallback());
  const set = (t: T) => {
    setTab(t);
    const base = location.hash.replace(/^#\/?/, "").split("/")[0];
    history.replaceState(null, "", `#/${base}/${t}`);
  };
  return [tab, set];
}
