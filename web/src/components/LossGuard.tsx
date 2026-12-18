import { useEffect, useState } from "react";
import { apiGet, apiPost } from "../api";
import { usd } from "../format";

export interface Guard {
  daily_loss_usd: number;
  cooldown_min: number;
  pending: { daily_loss_usd: number; cooldown_min: number; from: number } | null;
  today: Record<string, { start: number; blocked: boolean }>;
}

/** Plain words for the current settings, shown on the Trade page. */
export function guardSummary(g: Guard): string {
  const parts: string[] = [];
  parts.push(g.daily_loss_usd ? `New orders stop for the day once this account is down ${usd(g.daily_loss_usd)} (UTC day).` : "No daily loss limit.");
  if (g.cooldown_min) parts.push(`While it's down on the day, orders are at least ${g.cooldown_min} minutes apart.`);
  if (g.pending) {
    const when = new Date(g.pending.from).toISOString().slice(0, 16).replace("T", " ");
    const next = g.pending.daily_loss_usd ? `limit ${usd(g.pending.daily_loss_usd)}` : "no limit";
    parts.push(`Your looser setting (${next}, cool-down ${g.pending.cooldown_min || "off"}${g.pending.cooldown_min ? " min" : ""}) starts at ${when} UTC.`);
  }
  const blocked = Object.entries(g.today).filter(([, s]) => s.blocked).map(([m]) => m);
  if (blocked.length) parts.push(`Limit reached today on ${blocked.join(" and ")}: only closing orders go through until 00:00 UTC.`);
  return parts.join(" ");
}

/** Daily loss limit and cool-down for orders placed through FlowRadar with this key. */
export default function LossGuard() {
  const [g, setG] = useState<Guard | null>(null);
  const [loss, setLoss] = useState("");
  const [cool, setCool] = useState("");
  const [msg, setMsg] = useState("");
  useEffect(() => {
    apiGet<{ guard: Guard }>("/api/trade/guard").then((r) => {
      setG(r.guard);
      setLoss(r.guard.daily_loss_usd ? String(r.guard.daily_loss_usd) : "");
      setCool(r.guard.cooldown_min ? String(r.guard.cooldown_min) : "");
    }).catch(() => setG(null));
  }, []);
  if (!g) return null;
  const save = async () => {
    setMsg("");
    try {
      const r = await apiPost<{ guard: Guard }>("/api/trade/guard", { daily_loss_usd: Number(loss) || 0, cooldown_min: Number(cool) || 0 });
      setG(r.guard);
      setMsg("Saved.");
    } catch (e) {
      setMsg((e as Error).message);
    }
  };
  return (
    <section className="card" style={{ marginBottom: 12 }}>
      <h3>Daily loss limit</h3>
      <p className="small muted">{guardSummary(g)}</p>
      <div className="row" style={{ gap: 8, flexWrap: "wrap", alignItems: "end" }}>
        <label className="small">Stop new orders after losing (USDT)<br /><input inputMode="decimal" value={loss} onChange={(e) => setLoss(e.target.value)} placeholder="off" style={{ width: 110 }} /></label>
        <label className="small">Cool-down between orders when down (minutes)<br /><input inputMode="numeric" value={cool} onChange={(e) => setCool(e.target.value)} placeholder="off" style={{ width: 110 }} /></label>
        <button onClick={save}>Save</button>
      </div>
      <p className="small muted">Counts the account's value from your first order of the UTC day (futures: wallet + open profit; spot: all balances in USDT). A stricter setting starts now; a looser one starts at the next 00:00 UTC. Closing a position is always allowed. Deposits and withdrawals change the value too.</p>
      {msg && <p className="small">{msg}</p>}
    </section>
  );
}
