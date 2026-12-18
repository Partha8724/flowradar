import { useCallback, useEffect, useState } from "react";
import { ApiError, apiGet } from "../api";
import { Paywall } from "./Billing";
import { price, usd } from "../format";
import type { Market } from "../types";

export interface Trip { symbol: string; side: "LONG" | "SHORT"; opened: number; closed: number | null; fills: number; flags: string[]; entry: number; exit: number | null; max_usd: number; gross: number; fees: number; net: number }
export interface JournalSummary {
  trips: number; closed: number; open: number; wins: number; losses: number; win_rate: number | null;
  net_usd: number; fees_usd: number; avg_win: number | null; avg_loss: number | null;
  flags: { key: string; text: string; count: number }[]; flagged_net_usd: number;
}
interface JournalResp { summary: JournalSummary; trips: Trip[]; flag_text: Record<string, string>; days: number; fills: number; mode: string; symbols: string[]; complete?: boolean }

/** One plain sentence about the period. */
export function journalHeadline(s: JournalSummary, days: number): string {
  const last = days === 1 ? "the last day" : `the last ${days} days`;
  if (!s.closed) return s.open ? `No closed trades in ${last}, ${s.open} still open.` : `No trades in ${last}.`;
  const wr = s.win_rate === null ? "" : `, won ${Math.round(s.win_rate * 100)}%`;
  return `${s.closed} closed trade${s.closed === 1 ? "" : "s"} in ${days} day${days === 1 ? "" : "s"}${wr}, ${s.net_usd >= 0 ? "made" : "lost"} ${usd(Math.abs(s.net_usd))} after ${usd(s.fees_usd)} in fees.`;
}

const day = (ms: number) => new Date(ms).toLocaleString("en-GB", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });

export default function Journal() {
  const [market, setMarket] = useState<Market>("futures");
  const [days, setDays] = useState(7);
  const [j, setJ] = useState<JournalResp | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [locked, setLocked] = useState(false);
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => {
    setBusy(true); setErr(null);
    try {
      setJ(await apiGet<JournalResp>(`/api/trade/journal?market=${market}&days=${days}`));
    } catch (e) {
      if (e instanceof ApiError && e.status === 402) setLocked(true);
      else setErr(String((e as Error).message));
    }
    setBusy(false);
  }, [market, days]);
  useEffect(() => { load(); }, [load]);
  if (locked) return <Paywall feature="data" compact title="Your trade journal" />;
  return (
    <section className="card" style={{ marginTop: 12 }}>
      <div className="row between">
        <h3>Trade journal</h3>
        <div className="row" style={{ gap: 8 }}>
          <div className="seg">{(["futures", "spot"] as Market[]).map((m) => <button key={m} className={market === m ? "on" : ""} onClick={() => setMarket(m)}>{m === "spot" ? "Spot" : "Futures"}</button>)}</div>
          <select value={days} onChange={(e) => setDays(Number(e.target.value))}>{[1, 3, 7].map((d) => <option key={d} value={d}>{d} day{d > 1 ? "s" : ""}</option>)}</select>
          <button className="small" disabled={busy} onClick={load}>{busy ? "Reading…" : "Refresh"}</button>
        </div>
      </div>
      <div className="muted small">Built from your own Binance fills (Binance shares the last 7 days). Positions opened before that are left out.{j?.complete === false ? " You traded a lot, so not every fill could be read; some trades may be missing." : ""}</div>
      {err ? <div className="down small">{err}</div> : !j ? <div className="muted small">Reading your trades…</div> : (
        <>
          <p className="small"><b>{journalHeadline(j.summary, j.days)}</b></p>
          {j.summary.flags.length > 0 && (
            <ul className="small" style={{ paddingLeft: 18 }}>
              {j.summary.flags.map((f) => <li key={f.key}>{f.text}: <b>{f.count}</b></li>)}
              <li className="muted">Flagged trades together: <span className={j.summary.flagged_net_usd >= 0 ? "up" : "down"}>{usd(j.summary.flagged_net_usd, true)}</span></li>
            </ul>
          )}
          {j.trips.length > 0 && (
            <table className="grid mini"><thead><tr><th className="left">Opened</th><th className="left">Coin</th><th>Side</th><th>Entry</th><th>Exit</th><th>Size</th><th>Net</th><th className="left">Flags</th></tr></thead><tbody>
              {j.trips.slice(0, 100).map((t, i) => (
                <tr key={i}>
                  <td className="left muted">{day(t.opened)}</td>
                  <td className="left"><b>{t.symbol.replace(/USDT$/, "")}</b></td>
                  <td className={t.side === "LONG" ? "up" : "down"}>{t.side === "LONG" ? "Long" : "Short"}</td>
                  <td className="num">{price(t.entry)}</td>
                  <td className="num">{t.exit ? price(t.exit) : <span className="muted">open</span>}</td>
                  <td className="num">{usd(t.max_usd)}</td>
                  <td className={`num ${t.net >= 0 ? "up" : "down"}`}>{t.closed ? usd(t.net, true) : "—"}<div className="sub">fees {usd(t.fees)}</div></td>
                  <td className="left small">{t.flags.map((k) => j.flag_text[k] || k).join("; ")}</td>
                </tr>
              ))}
            </tbody></table>
          )}
        </>
      )}
    </section>
  );
}
