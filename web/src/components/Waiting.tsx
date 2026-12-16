import { useEffect, useState } from "react";
import { live, useLive } from "../store";

/** "Loading…" that never hangs forever: after a while it explains what is going on and offers Retry. */
export default function Waiting({ label = "Loading…", after = 15000, empty }: { label?: string; after?: number; empty?: string }) {
  const status = useLive((s) => s.status);
  const [late, setLate] = useState(false);
  useEffect(() => {
    const t = window.setTimeout(() => setLate(true), after);
    return () => window.clearTimeout(t);
  }, [after]);
  if (!late) return <div className="muted small">{label}</div>;
  return (
    <div className="waitlate small">
      <span>
        {status !== "live"
          ? "Couldn't load live data — the connection is down. Retrying automatically."
          : empty ?? "No data yet. The server may still be waking up (this can take up to a minute)."}
      </span>
      <button className="small" onClick={() => live.reconnect()}>Retry</button>
    </div>
  );
}
