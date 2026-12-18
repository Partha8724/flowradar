import { useEffect, useState } from "react";

/** A tab that lives in the address (#/bot/arena), so refresh and shared links open the same tab. */
export function useHashTab<T extends string>(tabs: readonly T[], fallback: () => T): [T, (t: T) => void] {
  const fromHash = (): T | null => {
    const p = location.hash.replace(/^#\/?/, "").split("/");
    return tabs.find((t) => t === p[1]) ?? null;
  };
  const [tab, setTab] = useState<T>(() => fromHash() ?? fallback());
  // a link to another tab of the same page (e.g. an alert) changes the address without remounting the page
  useEffect(() => {
    const on = () => {
      const t = fromHash();
      if (t) setTab(t);
    };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const set = (t: T) => {
    setTab(t);
    const base = location.hash.replace(/^#\/?/, "").split("/")[0];
    history.replaceState(null, "", `#/${base}/${t}`);
  };
  return [tab, set];
}
