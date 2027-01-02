import { useEffect, useState } from "react";
import { apiGet } from "../api";
import CoinIcon from "./CoinIcon";
import { time, plural, word } from "../format";
import { Icon, Rank } from "./Icon";
import { tok, tokA } from "../theme";

export interface BoardRow {
  copy_paused?: boolean;
  forward?: { total: number; kept: number; wins: number; net: number; kept_net: number; drawdown: number;
    reasons: Record<string, number>; exits: Record<string, number> };
  key: string; name: string; style: string; about: string; rank: number | null;
  /** ranked = 20+ trades and an average clearly above zero (2+ standard errors); unproven = above zero but it could be
   * luck; warming = under 20 trades; below_zero = enough trades, total at or below zero */
  status?: "ranked" | "unproven" | "warming" | "below_zero";
  /** average result divided by its standard error (null = can't tell yet) */
  t?: number | null;
  trades: number; wins: number; win_rate: number | null; accuracy: number | null; recent_win_rate: number | null;
  pnl_bps: number; avg_bps: number | null; profit_factor: number | null; max_dd_bps: number; no_losses?: boolean;
  learned_from: number; gate_on: boolean; shadow: number; unfilled?: number; skipping?: string[]; risk?: { day_pnl: number; streak: number; paused_until: number | null; blocked: number; reason: string }; open: number; curve: [number, number][]; score: number;
  signals_now: Record<string, { side: "LONG" | "SHORT"; strength: number; why: string }>;
}
export interface ArenaView {
  volume_trial?: { gap_count?: number; gap_pnl?: number; reviewed?: number; blocked?: number; balance: number; drawdown: number; trades: number; wins: number; status: string; updated: number; since: number;
    history: {symbol: string; at: number; closed: number; reason: string; entry: number; exit: number; pnl: number}[] };
  available: boolean; market: string; started: number; tracking_since?: number | null; min_trades?: number; min_t?: number; doubled?: number;
  database?: { permanent?: boolean }; fee_bps: number; maker?: boolean; maker_fee_bps?: number; board: BoardRow[]; best: string | null;
  recent: Record<string, { symbol: string; side: string; net_bps: number; win: boolean; reason: string; why: string; closed: number }[]>;
}

export function useArena(): ArenaView | null {
  const [a, setA] = useState<ArenaView | null>(null);
  useEffect(() => {
    const load = () => apiGet<ArenaView>("/api/arena").then(setA).catch(() => undefined);
    load();
    const iv = window.setInterval(load, 3000);
    return () => window.clearInterval(iv);
  }, []);
  return a;
}

/** Profit factor text: a dash with no trades, "No losses yet" when nothing was lost (it would be infinite). */
export const pfText = (r: BoardRow) => (!r.trades ? "—" : r.profit_factor === null ? "No losses yet" : String(r.profit_factor));

const pctv = (v: number | null) => (v === null ? "—" : `${(v * 100).toFixed(1)}%`);
const bps = (v: number | null) => (v === null ? "—" : `${v > 0 ? "+" : ""}${(v / 100).toFixed(2)}%`);

function Curve({ pts }: { pts: [number, number][] }) {
  if (pts.length < 2) return <svg className="curve" viewBox="0 0 120 34" />;
  const vals = [0, ...pts.map((p) => p[1])];
  const lo = Math.min(...vals), hi = Math.max(...vals);
  const y = (v: number) => 31 - ((v - lo) / (hi - lo || 1)) * 28;
  const d = vals.map((v, i) => `${i ? "L" : "M"}${((i / (vals.length - 1)) * 120).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const up = vals[vals.length - 1] >= 0;
  return (
    <svg className="curve" viewBox="0 0 120 34" preserveAspectRatio="none">
      <line x1="0" x2="120" y1={y(0)} y2={y(0)} stroke={tokA("text", 0.15)} strokeDasharray="2 3" />
      <path d={d} fill="none" stroke={up ? tok("up") : tok("down")} strokeWidth="1.6" />
    </svg>
  );
}

/** Bots need this many closed trades before they can be ranked (the server sends the same number). */
export const MIN_TRADES_FOR_RANKING = 20;

/** "Warming up: 7 of 20 trades" for bots that cannot be ranked yet. */
export function warmText(r: BoardRow, min = MIN_TRADES_FOR_RANKING): string {
  return `Warming up: ${Math.min(r.trades, min)} of ${min} trades`;
}

/** "Tracking since 12 Dec 2026", from the first stored trade. */
export function sinceText(ms?: number | null): string {
  if (!ms) return "No trades stored yet";
  return `Tracking since ${new Date(ms).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}`;
}

/** Why a bot has no rank, in a few words. */
export function unrankedText(r: BoardRow, min: number): string {
  if (r.status === "below_zero") return "Not ranked: below zero";
  if (r.status === "unproven") return "Not ranked: could be luck";
  return warmText(r, min);
}

function verdict(r: BoardRow): [string, string] {
  if (r.status === "warming" || r.trades < MIN_TRADES_FOR_RANKING) return ["Warming up", "muted"];
  if (r.status === "unproven") return ["Too close to call", "muted"];
  if ((r.avg_bps ?? 0) > 2 && r.trades >= 30 && (r.profit_factor ?? Infinity) >= 1.2) return ["Strong", "up"];
  if ((r.avg_bps ?? 0) > 0) return ["Profitable", "up"];
  if ((r.avg_bps ?? 0) > -3) return ["Break-even", "muted"];
  return ["Losing", "down"];
}

/** One table with every bot's live numbers, updated every 3 seconds. */
function Scoreboard({ board, best, min }: { board: BoardRow[]; best: string | null; min: number }) {
  const tot = board.reduce((a, r) => ({ n: a.n + r.trades, w: a.w + r.wins, p: a.p + r.pnl_bps }), { n: 0, w: 0, p: 0 });
  return (
    <div className="tablewrap scoreboard">
      <table className="grid">
        <thead>
          <tr>
            <th className="left">Bot</th>
            <th className="hm" title="Closed trades on the live market">Trades</th>
            <th title="Trades that made money after fees">Win rate</th>
            <th title="Trades where price moved the way the bot predicted">Accuracy</th>
            <th className="hm" title="Win rate of the last 50 trades">Last 50</th>
            <th title="Total profit after fees, % of each trade added up">Profit</th>
            <th className="hm" title="Average profit per trade after fees">Per trade</th>
            <th className="hm" title="Money won ÷ money lost. Above 1 = makes money">Profit factor</th>
            <th className="left hm">Verdict</th>
          </tr>
        </thead>
        <tbody>
          {board.map((r) => {
            const [v, cls] = verdict(r);
            return (
              <tr key={r.key} style={{ cursor: "default" }}>
                <td className="left"><span className="row" style={{ gap: 8 }}><span className="rankcell">{r.rank ?? "—"}</span><span><b>{r.name}</b><span className="mo sub"> {plural(r.trades, "trade")}</span>{r.status === "warming" && <span className="warmbadge">{warmText(r, min)}</span>}</span>{best === r.key && <span className="pill">Best</span>}</span></td>
                <td className="num hm">{r.trades}</td>
                <td className="num">
                  <div className="wr"><span className={r.pnl_bps > 0 ? "up" : r.pnl_bps < 0 ? "down" : ""}>{pctv(r.win_rate)}</span>
                    <i><b style={{ width: `${(r.win_rate ?? 0) * 100}%` }} /></i></div>
                </td>
                <td className="num">{pctv(r.accuracy)}</td>
                <td className="num hm">{pctv(r.recent_win_rate)}</td>
                <td className={`num ${r.pnl_bps > 0 ? "up" : r.pnl_bps < 0 ? "down" : "muted"}`}>{r.trades ? bps(r.pnl_bps) : "—"}</td>
                <td className={`num hm ${(r.avg_bps ?? 0) > 0 ? "up" : (r.avg_bps ?? 0) < 0 ? "down" : "muted"}`}>{bps(r.avg_bps)}</td>
                <td className="num hm">{pfText(r)}</td>
                <td className={`left hm ${cls}`}>{v}</td>
              </tr>
            );
          })}
          <tr className="totalrow" style={{ cursor: "default" }}>
            <td className="left"><b>All bots</b><span className="mo sub"> {plural(tot.n, "trade")}</span></td>
            <td className="num hm">{tot.n}</td>
            <td className="num">{tot.n ? pctv(tot.w / tot.n) : "—"}</td>
            <td className="num muted">—</td>
            <td className="num muted hm">—</td>
            <td className={`num ${tot.p > 0 ? "up" : tot.p < 0 ? "down" : "muted"}`}>{tot.n ? bps(tot.p) : "—"}</td>
            <td className="num hm">{tot.n ? bps(tot.p / tot.n) : "—"}</td>
            <td className="num muted hm">—</td>
            <td className="left muted hm">Live, updates every 3s</td>
          </tr>
        </tbody>
      </table>
    </div>
  );
}

/** Public leaderboard of all strategy bots (paper trading on live data, after fees). */
export default function BotArena({ following, onFollow }: { following?: string; onFollow?: (key: string) => void }) {
  const a = useArena();
  const [showTests, setShowTests] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  if (!a) return <div className="skel" style={{ height: 320, borderRadius: 20 }} />;
  if (!a.available) return <div className="empty">The bot arena is turned off on this server.</div>;
  const passes = (r: BoardRow) => !r.copy_paused && r.status === "ranked" && r.pnl_bps > 0 && (r.win_rate ?? 0) >= .60 && (r.recent_win_rate ?? 0) >= .60;
  const board = a.board.filter(r=> showTests || passes(r) || r.key === following);
  const trial = a.volume_trial;
  const total = a.board.reduce((s, r) => s + r.trades, 0);
  const min = a.min_trades ?? MIN_TRADES_FOR_RANKING;
  return (
    <section className="arena">
      <div className="arenahead">
        <div>
          <h2>Bot Arena</h2>
          <p className="muted small">
            {a.board.length} bots trade the live {a.market} order book with pretend money, while the server runs. Results include simulated fees
            {a.maker ? ` (limit-order entry ${((a.maker_fee_bps ?? 2) / 100).toFixed(2)}%, exit up to ${(a.fee_bps / 100).toFixed(2)}%)` : ` (${(a.fee_bps * 2 / 100).toFixed(2)}% per trade)`}.
          </p>
          <p className="small trackline"><b>{sinceText(a.tracking_since)}</b>{a.tracking_since ? `, ${plural(total, "closed trade")} stored` : ""}. A bot is ranked after {min} trades only when its average after fees is clearly above zero (at least {a.min_t ?? 2} standard errors), so a lucky run is unlikely to be called a winner.
            {a.doubled ? ` ${plural(a.doubled, "trade")} stored twice while two of our servers ran at once ${a.doubled === 1 ? "is" : "are"} counted once.` : ""}
            {a.database && a.database.permanent === false ? " History on this server restarts when it is updated." : ""}</p>
        </div>
      </div>
      {trial && <section className="card" style={{marginBlock: 16}}>
        <div className="row between">
          <h3>Spot volume · $10 paper test</h3>
          <span className="pill">{trial.updated && Date.now()/1000 - trial.updated > 20 ? "Updates delayed" : trial.status}</span>
        </div>
        <div className="row" style={{flexWrap:"wrap", gap:18}}>
          <strong>${trial.balance.toFixed(3)} settled</strong>
          <span>{trial.wins} wins / {trial.trades} closed</span>
          <span>Peak drawdown {(100 * trial.drawdown).toFixed(2)}%</span>
        </div>
        <p className="muted small">Shared server simulation, separate from your browser session. One position at a time, up to $5.
          Includes 0.10% fees and 0.05% slippage per side. New entries pause after 10 closes or a 3% settled loss for the UTC day.</p>
        {trial.since > 0 && <p className="muted small">Started {new Date(trial.since*1000).toLocaleString()} · Updated {new Date(trial.updated*1000).toLocaleString()}</p>}
        {trial.gap_count != null && <p className="small">
          Data gaps ended {trial.gap_count} of {trial.reviewed} stored trades · {(trial.gap_pnl ?? 0).toFixed(4)} USDT included in results.
          {" "}{trial.blocked} candidates skipped at the last entry scan for interrupted data or cooldown.
        </p>}
        <details><summary>Recent closed positions</summary>
          {!trial.history.length && <p>No closed trades yet.</p>}
          {trial.history.map(t => <p key={t.closed} className="small">
            {new Date(t.closed*1000).toLocaleString()} · <b>{t.symbol}</b> · {t.entry.toPrecision(6)} → {t.exit.toPrecision(6)} · {t.reason} ·
            <b className={t.pnl > 0 ? "up" : "down"}> {t.pnl.toFixed(4)} USDT</b>
          </p>)}
        </details>
      </section>}
      <p className="small">Shortlist · ranked bots with positive net results and ≥60% wins overall and recently. A bot you already follow remains visible.</p>
      <button className="small" onClick={()=>setShowTests(x=>!x)}>{showTests?"Show shortlist":"Review all test results"}</button>
      {board.length ? <Scoreboard board={board} best={a.best} min={min} /> : <p>No bots pass the shortlist yet.</p>}
      <div className="arenagrid">
        {board.map((r) => {
          const isBest = a.best === r.key;
          const sigs = Object.entries(r.signals_now);
          return (
            <div key={r.key} className={`card botcard ${isBest ? "best" : ""} ${following === r.key ? "mine" : ""}`}>
              <div className="row between">
                <span className="rankcell">{r.rank === null ? <span className="warmbadge">{unrankedText(r, min)}</span> : r.rank <= 3 ? <Rank n={r.rank} /> : `#${r.rank}`}</span>
                <span className="pill">{r.style}</span>
              </div>
              <h3 className="botname">{r.name}{isBest && <span className="bestpill">Best</span>}</h3>
              <div className="muted small about">{r.about}</div>
              <div className="bignums">
                <div><span className="muted small">Win rate</span><b className={r.pnl_bps > 0 ? "up" : r.pnl_bps < 0 ? "down" : ""}>{pctv(r.win_rate)}</b></div>
                <div><span className="muted small">Profit</span><b className={r.trades === 0 ? "" : r.pnl_bps >= 0 ? "up" : "down"}>{r.trades ? bps(r.pnl_bps) : "—"}</b></div>
                <div><span className="muted small">Trades</span><b>{r.trades}</b></div>
              </div>
              <Curve pts={r.curve} />
              {r.copy_paused && <p className="down small">Demo copying paused · total or last 20 trades at or below zero. Paper testing continues.</p>}
              {r.forward && <details className="small">
                <summary>Forward test · {r.forward.kept} of {r.forward.total} trades passed</summary>
                <p>New paper trades only. Entry filters check data age, depth, costs, volatility and direction. Skips count as zero. Totals add equal-size trade returns.</p>
                {r.forward.total > 0 && <>
                  <p>Baseline {bps(r.forward.net)} · Filtered {r.forward.kept ? bps(r.forward.kept_net) : "No entries"}</p>
                  <p>Average per trade · All {bps(r.forward.net/r.forward.total)} · Passed {r.forward.kept ? bps(r.forward.kept_net/r.forward.kept) : "—"}</p>
                  {r.forward.kept < 100 && <p>Fewer than 100 passing paper trades. Early results can change sharply.</p>}
                  {r.forward.kept > 0 && <p>{r.forward.wins} wins · Worst filtered drop {bps(-r.forward.drawdown)}</p>}
                  {Object.entries(r.forward.reasons).map(([why,n]) => <div key={why}>{why} · {n}</div>)}
                  <p>Baseline by exit</p>
                  {Object.entries(r.forward.exits).map(([why,n]) => <div key={why}>{why} · {bps(n)}</div>)}
                </>}
              </details>}
              <div className="botmeta small">
                <span>Direction right <b>{pctv(r.accuracy)}</b></span>
                <span>Last 50 <b>{pctv(r.recent_win_rate)}</b></span>
                <span>Avg/trade <b className={(r.avg_bps ?? 0) >= 0 ? "up" : "down"}>{bps(r.avg_bps)}</b></span>
                <span>Profit factor <b>{pfText(r)}</b></span>
                <span>Worst drop <b className="down">{r.trades ? bps(-r.max_dd_bps) : "—"}</b></span>
                <span title="A small neural-network filter learns from every signal it tested, also the ones it skipped">Learned from <b>{r.learned_from}</b> {r.gate_on ? ", AI filter ON" : ", exploring"}</span>
                {a.maker && <span title="Limit orders the price never came back to: no trade, no fee">Not filled <b>{r.unfilled ?? 0}</b></span>}
                {(r.skipping?.length ?? 0) > 0 && (
                  <span title="Its recent results on these coins lose money after fees, so it only practice-trades them until they recover">
                    Skipping <b>{r.skipping!.slice(0, 4).map((x) => x.replace(/USDT$/, "")).join(", ")}{r.skipping!.length > 4 ? ` +${r.skipping!.length - 4}` : ""}</b>
                  </span>
                )}
                {r.risk?.reason && (
                  <span className="down" title="Risk guard: daily loss limit of 300 bps, a pause after 5 losses in a row, at most 3 trades open, no stop over 2.5x its target. Blocked signals are only practice-traded.">
                    Risk guard: <b>{r.risk.reason}</b>
                  </span>
                )}
              </div>
              <div className="sigchips">
                {sigs.length === 0 ? <span className="muted small">No signal right now</span> : sigs.slice(0, 4).map(([sym, s]) => (
                  <span key={sym} className={`chip ${s.side === "LONG" ? "up" : "down"}`} title={s.why}>
                    <CoinIcon base={sym.replace(/USDT$/, "")} size={14} /> {sym.replace(/USDT$/, "")} {word(s.side)}
                  </span>
                ))}
              </div>
              <div className="row between" style={{ marginTop: 10 }}>
                <button className="small" onClick={() => setOpen(open === r.key ? null : r.key)}>{open === r.key ? "Hide trades" : "Last trades"}</button>
                {onFollow && (passes(r) || following === r.key) && (following === r.key
                  ? <span className="small up row"><Icon name="checkcircle" /> {r.copy_paused ? "Copying paused" : "Your bot copies this"}</span>
                  : <button className="small primary" style={{ width: "auto" }} onClick={() => onFollow(r.key)}>Copy this bot</button>)}
              </div>
              {open === r.key && (
                <div className="minitrades">
                  {(a.recent[r.key] ?? []).length === 0 && <div className="muted small">No finished trades yet.</div>}
                  {(a.recent[r.key] ?? []).map((t) => (
                    <div key={t.closed + t.symbol} className="small mtrow" title={t.why}>
                      <span className="muted">{time(t.closed)}</span>
                      <b>{t.symbol.replace(/USDT$/, "")}</b>
                      <span className={t.side === "LONG" ? "up" : "down"}>{word(t.side)}</span>
                      <span className={t.win ? "up" : "down"}>{bps(t.net_bps)}</span>
                      <span className="muted">{t.reason}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </div>
      <p className="muted small explain">
        How the arena works: every bot reads the same live data and suggests trades with its own take-profit, stop-loss and time limit.
        All suggestions are tested with pretend money. Each bot has its own AI filter (a linear model + neural network team): after 30 results it only takes
        the kind of signals that have been winning, and keeps testing the rest in the background so it keeps learning. Trend and
        breakout bots only trade when the market is trending; the fade bot only when it is choppy. Entries are limit orders at the
        best price (lower fee) - if the price runs away, there is no trade. A target fills at the target price, never better, and stops and
        time exits pay slippage like a real market order. When a bot's last 20 results on a coin lose money after fees, it stops taking
        trades there and only practice-trades that coin until its results recover. A bot is ranked only after {min}+ closed trades, and only when its average
        profit per trade after fees is clearly above zero (at least {a.min_t ?? 2} standard errors), so a lucky run is unlikely to be ranked. A bot that did well before can still lose - no bot wins
        every trade.
      </p>
    </section>
  );
}

