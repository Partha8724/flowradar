import { useEffect, useState } from "react";
import { apiGet, apiPost } from "../api";
import { time, usd } from "../format";

interface Rep { trades: number; win_rate: number | null; expectancy: number | null; profit_factor: number | null; max_dd: number; net: number; fees: number }
interface Bot { key: string; name: string; family: string; about: string; badge: "DEMO" | "PAPER"; open: number; paused: string; report: Rep }
interface Desk {
  connected: boolean; live: boolean; why: string; stopped: boolean; bots: Bot[]; note: string;
  symbols: Record<string, { bars: number; regime: string | null }>;
  account?: { mode: string; company: string; server: string; login: number; currency: string; balance: number; equity: number; trading: string; why: string };
  positions?: { ticket: number; symbol: string; side: string; volume: number; open: number; sl: number; tp: number; profit: number; comment: string }[];
  log?: { time: number; kind: string; text: string; ok: boolean }[];
}

/** FlowRadar's candle strategy bots on MT5: paper results for everyone; account, positions, log and Stop for the owner. */
export default function MT5Bots({ owner }: { owner: boolean }) {
  const [d, setD] = useState<Desk | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const load = () => apiGet<Desk>("/api/mt5/desk").then(setD).catch(() => undefined);
  useEffect(() => {
    load();
    const iv = window.setInterval(load, 10_000);
    return () => window.clearInterval(iv);
  }, []);
  if (!d) return null;
  const act = async (what: "stop" | "start") => {
    if (what === "stop" && !window.confirm("Stop the MT5 bots and close every FlowRadar position on MT5 now?")) return;
    setBusy(true);
    try {
      const r = await apiPost<{ ok: boolean; closed?: number; error?: string }>(`/api/mt5/${what}`, {});
      setMsg(what === "stop" ? (r.ok ? `Stopped. Closed ${r.closed ?? 0} MT5 positions.` : r.error || "Could not stop.") : "Started.");
      load();
    } catch (e) {
      setMsg(String((e as Error).message));
    } finally {
      setBusy(false);
    }
  };
  const regimes = Object.entries(d.symbols).filter(([, s]) => s.regime);
  return (
    <section className="mt5bots">
      <h2 className="sectionh">Strategy bots on MT5</h2>
      <div className="card mt5status">
        <span className={`status ${d.live ? "status-live" : "status-connecting"}`}>{d.live ? `Trading the MT5 ${d.account?.mode ?? "demo"} account` : "Paper only"}</span>
        <span className="small muted">{d.live ? "Orders go to MT5 with a stop-loss on every trade." : d.why}</span>
        {owner && (d.stopped
          ? <button className="small" disabled={busy} onClick={() => act("start")}>Start the MT5 bots</button>
          : <button className="small danger" disabled={busy} onClick={() => act("stop")}>Stop and close all</button>)}
        {msg && <span className="small">{msg}</span>}
      </div>

      {owner && d.account && d.account.mode && (
        <div className="card mt5acct">
          <span className={`badge ${d.account.mode === "demo" ? "" : "warnbadge"}`}>{d.account.mode.toUpperCase()}</span>
          <span><b>{d.account.company}</b> <span className="muted small">#{d.account.login}, {d.account.server}</span></span>
          <span>Balance <b>{d.account.balance?.toLocaleString()} {d.account.currency}</b></span>
          <span>Equity <b>{d.account.equity?.toLocaleString()} {d.account.currency}</b></span>
          <span className="small muted">MT5_TRADING={d.account.trading}</span>
        </div>
      )}

      <div className="tablewrap">
        <table className="grid">
          <thead><tr><th className="left">Bot</th><th>Trades</th><th>Win rate</th><th>Per trade, after costs</th><th>Profit factor</th><th>Max drawdown</th><th>Open</th></tr></thead>
          <tbody>
            {d.bots.map((b) => (
              <tr key={b.key} style={{ cursor: "default" }} title={b.about}>
                <td className="left"><b>{b.name}</b> <span className="badge">{b.badge}</span>{b.paused && <span className="small down"> Paused: {b.paused}</span>}</td>
                <td className="num">{b.report.trades}</td>
                <td className="num">{b.report.win_rate === null ? "—" : `${Math.round(b.report.win_rate * 100)}%`}</td>
                <td className={`num ${b.report.expectancy === null ? "muted" : b.report.expectancy >= 0 ? "up" : "down"}`}>{b.report.expectancy === null ? "—" : usd(b.report.expectancy, true)}</td>
                <td className="num">{b.report.profit_factor ?? "—"}</td>
                <td className="num">{(b.report.max_dd * 100).toFixed(1)}%</td>
                <td className="num">{b.open}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {regimes.length > 0 && <p className="small muted">Market type now: {regimes.map(([s, v]) => `${s} ${v.regime?.replace("_", " ").toLowerCase()}`).join(", ")}.</p>}
      <p className="small muted">Hourly candles from your broker. Results on 10,000 of practice money. {d.note} Past results do not predict future results. Not financial advice.</p>

      {owner && d.positions && d.positions.length > 0 && (
        <>
          <h3 className="sectionh">Open MT5 positions</h3>
          <div className="tablewrap">
            <table className="grid">
              <thead><tr><th className="left">Symbol</th><th>Side</th><th>Lots</th><th>Open</th><th>Stop</th><th>Target</th><th>Profit</th></tr></thead>
              <tbody>{d.positions.map((p) => (
                <tr key={p.ticket} style={{ cursor: "default" }}>
                  <td className="left"><b>{p.symbol}</b> <span className="muted small">{p.comment}</span></td>
                  <td className={`num ${p.side === "BUY" ? "up" : "down"}`}>{p.side === "BUY" ? "Buy" : "Sell"}</td>
                  <td className="num">{p.volume}</td><td className="num">{p.open}</td><td className="num">{p.sl || "—"}</td><td className="num">{p.tp || "—"}</td>
                  <td className={`num ${p.profit >= 0 ? "up" : "down"}`}>{p.profit.toFixed(2)}</td>
                </tr>))}</tbody>
            </table>
          </div>
        </>
      )}
      {owner && d.log && d.log.length > 0 && (
        <details className="card mt5log">
          <summary>Recent MT5 bot activity</summary>
          <ul>{d.log.slice(0, 30).map((l, i) => <li key={i} className={l.ok ? "" : "down"}><span className="muted">{time(l.time)}</span> {l.text}</li>)}</ul>
        </details>
      )}
    </section>
  );
}
