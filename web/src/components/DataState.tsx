import type { ReactNode } from "react";
import { useEffect, useState } from "react";
import { live } from "../store";
import { useBilling } from "./Billing";
import { plural } from "../format";

/**
 * One way to show any list's state, used everywhere:
 *  loading -> skeleton (at most 10 s) -> error "Couldn't load data" + Retry
 *  loaded  -> the list
 *  empty   -> a plain message, or "Unlock N more coins with <plan>" when the list is empty only because of the plan
 */
export default function DataState({ loaded, empty, children, emptyText = "Nothing to show right now.", locked = 0, feature = "data", rows = 3, timeoutMs = 10_000 }: {
  loaded: boolean; empty: boolean; children: ReactNode; emptyText?: string; locked?: number; feature?: string; rows?: number; timeoutMs?: number;
}) {
  const [late, setLate] = useState(false);
  const b = useBilling();
  useEffect(() => {
    if (loaded) return;
    setLate(false);
    const t = window.setTimeout(() => setLate(true), timeoutMs);
    return () => window.clearTimeout(t);
  }, [loaded, timeoutMs]);

  if (!loaded) {
    if (late) {
      return (
        <div className="datastate err small" role="status">
          <span>Couldn't load data.</span>
          <button className="small" onClick={() => { setLate(false); live.reconnect(); }}>Retry</button>
        </div>
      );
    }
    return (
      <div className="datastate loading" aria-busy="true" aria-label="Loading">
        {Array.from({ length: rows }, (_, i) => <div key={i} className="skel" style={{ height: 18, marginBottom: 8, width: `${92 - i * 12}%` }} />)}
      </div>
    );
  }
  if (!empty) return <>{children}</>;
  if (locked > 0) {
    const plan = b?.plans.filter((p) => p.features.includes(feature)).sort((x, y) => x.price - y.price)[0];
    return (
      <div className="datastate locked small">
        <span>{emptyText}</span>
        <a href="#/pricing">Unlock {plural(locked, "more coin")} with {plan?.name ?? "a plan"} →</a>
      </div>
    );
  }
  return <div className="datastate emptymsg muted small">{emptyText}</div>;
}
