import { useEffect, useState } from "react";
import { apiGet } from "../api";
import { time } from "../format";

export interface Note { date: string; time: number; since: number; hours: number; lines: string[]; partial: boolean; empty: boolean; note: string }

export function noteWindow(n: Note): string {
  return n.partial ? `Covers the last ${n.hours} hours (since ${time(n.since)})` : "Covers the last 24 hours";
}

export default function DailyNote() {
  const [n, setN] = useState<Note | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    let off = false;
    const load = () => apiGet<Note>("/api/note").then((r) => { if (!off) { setN(r); setErr(null); } }).catch((e) => !off && setErr(String(e.message)));
    load();
    const iv = setInterval(load, 15 * 60_000);
    return () => { off = true; clearInterval(iv); };
  }, []);
  if (err && !n) return null;
  return (
    <section className="card" style={{ marginBottom: 12 }}>
      <h3>Big money today</h3>
      {!n ? <div className="muted small">Loading…</div> : n.empty ? <div className="muted small">Not enough data collected yet. Check back in a little while.</div> : (
        <ul className="small" style={{ margin: "6px 0", paddingLeft: 18 }}>{n.lines.map((l, i) => <li key={i}>{l}</li>)}</ul>
      )}
      {n && <div className="muted small">{noteWindow(n)}, updated {time(n.time)}. {n.note}</div>}
    </section>
  );
}
