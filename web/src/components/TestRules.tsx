import { useEffect, useState } from "react";
import { apiGet } from "../api";
import { price, usd } from "../format";

/** The 3 rules that came closest in the big rule search, run live with pretend money only (backend/flowradar/testrules.py). */
interface Stats { closed: number; wins: number; win_rate: number | null; avg_pct: number | null; pf: number | null }
interface Rule {
  key: string; name: string; tf: string; side: "LONG" | "SHORT"; about: string; open: number; live: Stats;
  tested: { trades: number; win_rate: number; avg_pct: number; pf: number; months: string; coins: string; luck_p: number | null };
}
interface Row {
  key: string; published: number; rule: string; coin: string; side: "LONG" | "SHORT"; tf: string; source: string;
  state: "waiting" | "open" | "closed"; entry: number | null; tp: number | null; sl: number | null; exit: number | null;
  why: string | null; ret_pct: number | null; price?: number | null; paper: { taken: boolean; skipped?: string; pnl?: number; notional?: number } | null;
}
export interface TestRulesView {
  off?: boolean; updated?: number; chain_ok?: boolean; since?: number | null; costs_pct?: number; sources?: string[];
  errors?: Record<string, string>; rules: Rule[]; rows: Row[]; live?: Stats;
  paper?: { capital: number; equity: number; risk_per_trade: number; open: number; trades: number;
    limits: { daily_loss: number; loss_streak: number; max_dd: number; max_open: number };
    risk: { reason: string; streak: number; blocked: number } };
}

const pct = (x: number | null | undefined, d = 2) => (x == null ? "—" : `${x > 0 ? "+" : ""}${x.toFixed(d)}%`);
const rate = (s: Stats) => (s.win_rate == null ? "—" : `${Math.round(s.win_rate * 100)}%`);
const whyText: Record<string, string> = { target: "Target", stop: "Stop", time: "Time limit", no_data: "No data" };

/** One plain line on how a rule is doing live, compared with what it did on the unseen months. */
export function liveLine(r: Rule): string {
  const t = r.tested;
  const was = `On unseen months it won ${Math.round(t.win_rate * 100)}% of ${t.trades} trades, ${pct(t.avg_pct)} per trade after costs.`;
  if (!r.live.closed) return `${was} No live result yet.`;
  return `${was} Live so far: ${r.live.wins} of ${r.live.closed} won, ${pct(r.live.avg_pct)} per trade.${r.live.closed < 30 ? " Too few trades to judge yet." : ""}`;
}

export default function TestRules() {
  const [v, setV] = useState<TestRulesView | null>(null);
  useEffect(() => {
    const load = () => apiGet<TestRulesView>("/api/signals/test-rules").then(setV).catch(() => undefined);
    load();
    const iv = window.setInterval(load, 60_000);
    return () => window.clearInterval(iv);
  }, []);
  if (!v || v.off) return null;
  const p = v.paper;
  const recent = v.rows.slice(0, 12);
  return (
    <section className="testrules">
      <h2 className="sectionh">Test rules <span className="badge">Test, paper only</span></h2>
      <div className="card" style={{ padding: 16 }}>
        <p className="small"><b>What this is.</b> We tested about 245,000 “big money footprint” rules (open interest, funding, top traders, real buying and selling) on 15 coins and gold, then checked them on six months they had never seen. Most lost money after costs, and none passed the check for luck. These 3 came closest. They are shown here only to find out, on new data, whether they really work. Nothing trades real money and no exchange key is used: a paper bot follows them with pretend money.</p>
        <p className="small down"><b>Read this before you copy one.</b> Each rule wins small and loses big: the target is 0.5 ATR and the stop 3 ATR, so one loss wipes out about 6 wins. A high win rate here does not mean profit. Signals are data, not advice.</p>
      </div>

      <div className="tablewrap">
        <table className="grid">
          <thead><tr><th className="left">Rule</th><th>Side</th><th>Candles</th><th>Unseen months</th><th>Live</th><th>Open now</th></tr></thead>
          <tbody>{v.rules.map((r) => (
            <tr key={r.key} style={{ cursor: "default" }} title={r.about}>
              <td className="left"><b>{r.name}</b><div className="small muted">{liveLine(r)}</div></td>
              <td className={r.side === "LONG" ? "up" : "down"}>{r.side === "LONG" ? "Buy" : "Sell"}</td>
              <td className="num">{r.tf}</td>
              <td className="num">{Math.round(r.tested.win_rate * 100)}% of {r.tested.trades}</td>
              <td className="num">{r.live.closed ? `${rate(r.live)} of ${r.live.closed}` : "—"}</td>
              <td className="num">{r.open}</td>
            </tr>))}</tbody>
        </table>
      </div>

      {p && (
        <p className="small">
          <b>Paper bot:</b> {usd(p.equity)} from {usd(p.capital)} pretend money, {p.trades} trades closed, {p.open} open.
          {" "}Risk control: {Math.round(p.risk_per_trade * 100)}% of the account at risk per trade, at most {p.limits.max_open} trades open and one per coin, stops for the day after a {Math.round(p.limits.daily_loss * 100)}% loss, pauses for a day after {p.limits.loss_streak} losses in a row, stops at a {Math.round(p.limits.max_dd * 100)}% drawdown.
          {p.risk.reason ? <span className="down"> Now: {p.risk.reason}.</span> : ""}
        </p>
      )}

      {recent.length > 0 ? (
        <div className="tablewrap">
          <table className="grid">
            <thead><tr><th className="left">Coin</th><th className="left">Rule</th><th>Side</th><th>Entry</th><th>Target</th><th>Stop</th><th>Result</th><th className="left">Paper bot</th></tr></thead>
            <tbody>{recent.map((r) => (
              <tr key={r.key} style={{ cursor: "default" }}>
                <td className="left"><b>{r.coin}</b> <span className="small muted">{new Date(r.published).toLocaleString()}</span></td>
                <td className="left small">{v.rules.find((x) => x.key === r.rule)?.name ?? r.rule}</td>
                <td className={r.side === "LONG" ? "up" : "down"}>{r.side === "LONG" ? "Buy" : "Sell"}</td>
                <td className="num">{r.entry == null ? "next open" : price(r.entry)}</td>
                <td className="num">{r.tp == null ? "—" : price(r.tp)}</td>
                <td className="num">{r.sl == null ? "—" : price(r.sl)}</td>
                <td className={`num ${r.ret_pct == null ? "" : r.ret_pct > 0 ? "up" : "down"}`}>
                  {r.state === "closed" ? `${whyText[r.why ?? ""] ?? r.why} ${pct(r.ret_pct)}` : r.state === "open" ? "Open" : "Waiting"}
                </td>
                <td className="left small">{!r.paper ? "—" : r.paper.taken ? (r.paper.pnl != null ? usd(r.paper.pnl) : "In the trade") : `Skipped: ${r.paper.skipped}`}</td>
              </tr>))}</tbody>
          </table>
        </div>
      ) : (
        <p className="small muted">No test signal yet. They are rare: a few a week across all coins.</p>
      )}
      <p className="small muted">
        Checked on every closed 1-hour and 4-hour candle of {v.rules.length ? "15 coins and gold" : "the test coins"}. Every signal is written down the moment it appears and linked to the one before it by a SHA-256 hash, so nothing can be added later or changed{v.chain_ok === false ? "" : " (chain checks out)"}. Results after {v.costs_pct ?? 0.16}% costs per trade plus funding. Data: {v.sources?.length ? v.sources.join(" and ") : "Binance, or OKX when Binance is not reachable"}{v.sources?.includes("OKX") ? " (OKX top-trader numbers are OKX's own traders, a stand-in for Binance's)" : ""}. Judge them after about 30 live trades each, not before.
      </p>
    </section>
  );
}
