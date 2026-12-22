import { useEffect, useState } from "react";
import { apiGet } from "../api";
import { price } from "../format";

export interface RecordRow {
  key: string; published: number; symbol: string; side: "LONG" | "SHORT"; kind: string; candle: number;
  entry: number; sl: number; tp1: number; tp2: number; prev_hash: string; hash: string;
  result: "win" | "loss" | "expired" | "no_data" | null; closed: number | null; exit: number | null; ret_pct: number | null; r: number | null;
}
interface SetupStats { name: string; closed: number; wins: number; win_rate: number | null; avg_pct: number | null; sum_pct: number; avg_r: number | null }
export interface RecordView {
  since: number | null; total: number; open: number; wins: number; losses: number; expired: number;
  closed: number; win_rate: number | null; avg_pct: number | null; sum_pct: number; avg_r: number | null;
  by_setup: Record<string, SetupStats & { paused?: boolean }>; paused?: boolean; paused_since?: string;
  chain?: { edited: number; unlinked: number; forks: number; first_break: number | null; last_break: number | null; intact_since: number | null };
  chain_ok: boolean; head: string; permanent: boolean; costs: string; lookahead_h: number; rows: RecordRow[];
}

const RESULT: Record<string, [string, string]> = {
  win: ["Target 1", "up"], loss: ["Stopped out", "down"], expired: ["Expired", ""], no_data: ["No price data", "muted"],
};
const when = (ms: number) => new Date(ms).toISOString().slice(0, 16).replace("T", " ");
const pctTxt = (v: number | null) => (v === null ? "—" : `${v > 0 ? "+" : ""}${v.toFixed(2)}%`);

/** The hash-chain check in plain words: what broke, when, and since when it is whole again. Nothing is repaired. */
export function chainText(d: Pick<RecordView, "chain_ok" | "chain">): string {
  if (d.chain_ok) return "intact: no row was changed or removed.";
  const c = d.chain;
  if (!c) return "BROKEN.";
  const parts: string[] = [];
  if (c.edited) parts.push(`${c.edited} row${c.edited > 1 ? "s" : ""} no longer match${c.edited > 1 ? "" : "es"} its own hash (changed after it was written)`);
  if (c.forks) parts.push(`${c.forks} time${c.forks > 1 ? "s" : ""} two rows point to the same earlier row`);
  if (c.unlinked) parts.push(`${c.unlinked} row${c.unlinked > 1 ? "s" : ""} point to a row that is not in the record`);
  const span = c.first_break && c.last_break ? ` between ${when(c.first_break)} and ${when(c.last_break)} UTC` : "";
  const why = !c.edited ? " This happened while two of our servers wrote to the same record at once during a server move; the record keeps every row as it was stored, gaps included." : "";
  const since = c.intact_since ? ` Every row since ${when(c.intact_since)} UTC links cleanly.` : "";
  return `NOT intact: ${parts.join("; ")}${span}.${why}${since}`;
}

/** One sentence that sums the record up, for the top of the page. */
export function recordSummary(v: RecordView): string {
  if (!v.total) return "No signals recorded yet. The first one is written down the hour it appears on the Signals page.";
  const start = v.since ? new Date(v.since).toISOString().slice(0, 10) : "";
  const decided = v.closed ? ` Of ${v.closed} closed, ${v.wins} reached target 1, ${v.losses} hit the stop and ${v.expired} expired: ${Math.round((v.win_rate ?? 0) * 100)}% won, ${pctTxt(v.avg_pct)} per signal on average after costs.` : " None has closed yet.";
  return `${v.total} signals since ${start}, ${v.open} still open.${decided}`;
}

export default function SignalRecord() {
  const [v, setV] = useState<RecordView | null | "error">(null);
  useEffect(() => {
    const load = () => apiGet<RecordView>("/api/signals/record?limit=300").then(setV).catch(() => setV("error"));
    load();
    const id = window.setInterval(load, 60_000);
    return () => window.clearInterval(id);
  }, []);
  const d = v && v !== "error" ? v : null;
  return (
    <div className="page">
      <div className="pagehead">
        <div>
          <h1>Signal record</h1>
          <p>Every signal from the <a href="#/signals">Signals page</a>, written down the hour it appeared and never deleted or changed. Results are after {d?.costs ?? "fees and slippage"}.</p>
        </div>
      </div>
      {v === "error" && <p className="muted">The record could not load. Try again in a minute.</p>}
      {d && <p><b>{recordSummary(d)}</b></p>}
      {d?.paused && <p className="small warnline">New signals are paused since {d.paused_since}: none of the setups made money after fees in an 18-month test (<a href="#/signals">why</a>). Signals still open finish as usual and get their result here.</p>}
      {d && !d.permanent && <p className="small warnline">This server keeps the record on a disk that is wiped when it restarts. Set DATABASE_URL to keep it for good.</p>}
      {d && (
        <div className="tablewrap">
          <table className="grid">
            <thead><tr><th className="left">Setup</th><th>Closed</th><th>Won</th><th>Win rate</th><th>Average after costs</th><th>Total</th></tr></thead>
            <tbody>{Object.entries(d.by_setup).filter(([, x]) => x.closed > 0).map(([k, x]) => (
              <tr key={k} style={{ cursor: "default" }}><td className="left">{x.name}{x.paused ? <span className="muted small"> (paused)</span> : null}</td><td className="num">{x.closed}</td><td className="num up">{x.wins}</td>
                <td className="num">{x.win_rate === null ? "—" : `${Math.round(x.win_rate * 100)}%`}</td>
                <td className={`num ${(x.avg_pct ?? 0) >= 0 ? "up" : "down"}`}>{pctTxt(x.avg_pct)}</td>
                <td className={`num ${x.sum_pct >= 0 ? "up" : "down"}`}>{pctTxt(x.sum_pct)}</td></tr>))}</tbody>
          </table>
        </div>
      )}
      {d && d.rows.length > 0 && (
        <div className="tablewrap">
          <table className="grid">
            <thead><tr><th className="left">Shown (UTC)</th><th className="left">Coin</th><th className="left">Side</th><th>Entry</th><th>Stop</th><th>Target 1</th><th className="left">Result</th><th>After costs</th></tr></thead>
            <tbody>{d.rows.map((r) => {
              const [label, cls] = r.result ? RESULT[r.result] : ["Open", ""];
              return (
                <tr key={r.key} style={{ cursor: "default" }} title={`Hash ${r.hash}`}>
                  <td className="left">{when(r.published)}</td><td className="left"><b>{r.symbol.replace(/USDT$/, "")}</b></td>
                  <td className={`left ${r.side === "LONG" ? "up" : "down"}`}>{r.side === "LONG" ? "Buy" : "Sell"}</td>
                  <td className="num">{price(r.entry)}</td><td className="num">{price(r.sl)}</td><td className="num">{price(r.tp1)}</td>
                  <td className={`left ${cls}`}>{label}{r.closed && r.result !== "no_data" ? <span className="muted small"> {when(r.closed)}</span> : null}</td>
                  <td className={`num ${(r.ret_pct ?? 0) >= 0 ? "up" : "down"}`}>{pctTxt(r.ret_pct)}</td>
                </tr>
              );
            })}</tbody>
          </table>
        </div>
      )}
      {d && (
        <p className="small muted">
          A result is "Target 1" when price reached the first target before the stop within {d.lookahead_h} hours; if both happened in the same hourly candle it counts as stopped out. "Expired" closes at the price after {d.lookahead_h} hours.
          Each row carries a SHA-256 hash of its time, coin, side, entry, stop and targets plus the hash of the row before it, so a changed or removed row breaks the chain.
          Chain check: {chainText(d)} Latest hash: <code>{d.head.slice(0, 16)}…</code> (full list: <a href="/api/signals/record?limit=5000">/api/signals/record</a>).
          Past results don't promise future ones. These are data, not financial advice.
        </p>
      )}
    </div>
  );
}
