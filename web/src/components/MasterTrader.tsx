import CoinIcon from "./CoinIcon";
import { price, time, word } from "../format";
import { MIN_TRADES_FOR_RANKING, sinceText, useArena, warmText } from "./BotArena";
import { Paywall } from "./Billing";
import { Icon } from "./Icon";

interface Analyst { key: string; name: string; vote: "LONG" | "SHORT" | ""; why: string }
interface Master {
  analysts: Analyst[]; long: number; short: number; need: number; decision: "LONG" | "SHORT" | ""; veto: string;
  tier: "HOLD" | "QUICK" | ""; tp: number; sl: number; hold_sec: number; size: number; trail: boolean;
  support: number | null; resistance: number | null; rsi: number | null; time: number;
}

const ICON: Record<string, string> = { bigorder: "wall", trend: "trend", levels: "levels", candle: "candle", rsi: "gauge", flow: "flow", volume: "volume", ai: "chip" };
const pctb = (b: number) => `${(b / 100).toFixed(2)}%`;

/** Live checklist: 8 analysts vote on every coin, the master decides HOLD / QUICK / WAIT. */
export default function MasterTraderPanel({ following, onFollow }: { following?: string; onFollow: (k: string) => void }) {
  const a = useArena();
  if (!a) return <div className="skel" style={{ height: 320, borderRadius: 20 }} />;
  const master = (a as unknown as { master?: Record<string, Master> }).master ?? {};
  const row = a.board.find((r) => r.key === "master");
  const trades = a.recent["master"] ?? [];
  const coins = Object.entries(master).sort((x, y) => Math.max(y[1].long, y[1].short) - Math.max(x[1].long, x[1].short));
  return (
    <section className="master">
      <div className="arenahead row between wrap">
        <div>
          <h2>Master Trader</h2>
          <p className="muted">Eight analysts check every coin. The master trades when {coins[0]?.[1].need ?? 5} agree.</p>
          <p className="small trackline"><b>{sinceText(a.tracking_since)}</b></p>
          <details className="howitworks small">
            <summary>How it decides</summary>
            <p className="muted"><b>Hold</b> means strong agreement with the trend: full size, big target, the stop moves to break-even, held up to 2 hours.
            {" "}<b>Quick</b> means normal agreement or against the trend: half size, small target, out within 10 minutes.</p>
            <p className="muted">Results are counted like real orders: a target fills at the target price, never better; stops pay slippage;
            fees come off every trade. On a coin where its last 20 results lose money after fees, the master only practice-trades until they recover.
            {(row?.skipping?.length ?? 0) > 0 && <> Skipping now: <b>{row!.skipping!.map((x: string) => x.replace(/USDT$/, "")).join(", ")}</b>.</>}</p>
          </details>
        </div>
        {following === "master"
          ? <span className="small up row"><Icon name="checkcircle" /> Your bot copies the Master</span>
          : <button className="primary" style={{ width: "auto" }} onClick={() => onFollow("master")}>Copy the Master with my bot</button>}
      </div>
      {row && (
        <div className="stats" style={{ marginTop: 12 }}>
          <div className="card stat"><div className="label">Win rate</div><div className={`value ${(row.win_rate ?? 0) >= 0.5 ? "up" : ""}`}>{row.win_rate === null ? "—" : `${(row.win_rate * 100).toFixed(1)}%`}</div><div className="foot2">{row.trades ? `${row.wins} of ${row.trades} trades, after fees` : "No closed trades stored yet"}</div></div>
          <div className="card stat"><div className="label">Profit</div><div className={`value ${row.pnl_bps >= 0 ? "up" : "down"}`}>{row.trades ? `${row.pnl_bps >= 0 ? "+" : ""}${pctb(row.pnl_bps)}` : "—"}</div><div className="foot2">pretend money, live data</div></div>
          <div className="card stat"><div className="label">Direction right</div><div className="value">{row.accuracy === null ? "—" : `${(row.accuracy * 100).toFixed(1)}%`}</div><div className="foot2">{row.rank !== null ? `rank #${row.rank} of ${a.board.length} bots` : row.status === "below_zero" ? "Not ranked: below zero" : warmText(row, a.min_trades ?? MIN_TRADES_FOR_RANKING)}</div></div>
          <div className="card stat"><div className="label">Learning from</div><div className="value">{row.trades === 1 ? "1 trade" : `${row.trades} trades`}</div><div className="foot2">{row.gate_on ? "AI filter ON" : "exploring (AI filter starts at 30)"}</div></div>
        </div>
      )}
      {(a as unknown as { signals_locked?: boolean }).signals_locked && (
        <div style={{ maxWidth: 640, margin: "18px auto" }}><Paywall feature="signals" title="See the 8 analysts' live checklist and the Master's trades as they happen" /></div>
      )}
      <div className="mastergrid">
        {coins.length === 0 && !(a as unknown as { signals_locked?: boolean }).signals_locked && <div className="empty">The analysts need a few minutes of live candles to start.</div>}
        {coins.map(([sym, m]) => {
          const base = sym.replace(/USDT$/, "");
          const side = m.decision || (m.long > m.short ? "LONG" : m.short > m.long ? "SHORT" : "");
          const n = side === "LONG" ? m.long : side === "SHORT" ? m.short : 0;
          return (
            <div key={sym} className={`card mcard ${m.decision ? (m.decision === "LONG" ? "golong" : "goshort") : ""}`}>
              <div className="row between">
                <span className="coincell"><CoinIcon base={base} size={28} /><b style={{ fontSize: 16 }}>{base}</b></span>
                {m.decision
                  ? <span className={`verdict ${m.decision === "LONG" ? "up" : "down"}`}>{word(m.tier)} {word(m.decision)}</span>
                  : m.veto ? <span className="verdict blocked" title={m.veto}>Blocked</span>
                  : <span className="verdict wait">Wait</span>}
              </div>
              <div className="tally">
                <div className="tallybar"><span className="l" style={{ width: `${(m.long / 8) * 100}%` }} /><span className="s" style={{ width: `${(m.short / 8) * 100}%` }} /><i style={{ left: `${(m.need / 8) * 100}%` }} /></div>
                <span className="small"><b className="up">{m.long} long</b>, <b className="down">{m.short} short</b>, needs {m.need}</span>
              </div>
              <div className="checklist">
                {m.analysts.map((x) => (
                  <div key={x.key} className={`check ${x.vote === "LONG" ? "up" : x.vote === "SHORT" ? "down" : "none"} ${side && x.vote === side ? "agree" : ""}`}>
                    <span className="ic"><Icon name={ICON[x.key] ?? "spark"} size={15} /></span>
                    <span className="nm">{x.name}</span>
                    <span className="vt">{x.vote === "LONG" ? "Long" : x.vote === "SHORT" ? "Short" : "—"}</span>
                    <span className="wy">{x.why}</span>
                  </div>
                ))}
              </div>
              <div className="mfoot small muted">
                {m.support ? <>Support {price(m.support)}, </> : null}{m.resistance ? <>Resistance {price(m.resistance)}, </> : null}
                {m.rsi !== null ? <>RSI {m.rsi.toFixed(0)}</> : null}
                {m.decision && <div className="plan">Plan: {m.tier === "HOLD" ? "full size" : "half size"}, target {pctb(m.tp)}, stop {pctb(m.sl)}, up to {m.hold_sec >= 3600 ? `${m.hold_sec / 3600}h` : `${m.hold_sec / 60}m`}{m.trail ? ", stop follows the profit" : ""}</div>}
                {m.veto && <div className="plan hot">Blocked: {m.veto}</div>}
                {!m.decision && !m.veto && n > 0 && <div className="plan">{n} of {m.need} needed confirmations</div>}
              </div>
            </div>
          );
        })}
      </div>
      <section className="card" style={{ marginTop: 14 }}>
        <h3>Master's last trades</h3>
        {trades.length === 0 ? <div className="muted small">No finished trades yet.</div> : trades.map((t) => (
          <div key={t.closed + t.symbol} className="small mtrow2" title={t.why}>
            <span className="muted">{time(t.closed)}</span>
            <b>{t.symbol.replace(/USDT$/, "")}</b>
            <span className={`postag ${(t as { tier?: string }).tier === "HOLD" ? "up" : ""}`}>{word((t as { tier?: string }).tier) || "—"}</span>
            <span className={t.side === "LONG" ? "up" : "down"}>{word(t.side)}</span>
            <b className={t.win ? "up" : "down"}>{t.net_bps > 0 ? "+" : ""}{pctb(t.net_bps)}</b>
            <span className="muted">{t.reason}</span>
          </div>
        ))}
      </section>
    </section>
  );
}
