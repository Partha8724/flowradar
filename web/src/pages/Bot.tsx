import VolumeBot from "./VolumeBot";
import { useCallback, useEffect, useState } from "react";
import { apiGet, apiPost } from "../api";
import CoinIcon from "../components/CoinIcon";
import ConnectBinance from "../components/ConnectBinance";
import BotArena, { useArena } from "../components/BotArena";
import MasterTraderPanel from "../components/MasterTrader";
import { getAccount } from "../api";
import { ApiError } from "../api";
import { pct, price, time, usd, plural, word } from "../format";
import { useHashTab } from "../hashTab";
import { tok, tokA } from "../theme";

const money = (v: number) => (Math.abs(v) < 1000 ? `${v < 0 ? "−" : v > 0 ? "+" : ""}$${Math.abs(v).toFixed(2)}` : usd(v, true));
const horizon = (s: number) => (s < 120 ? `${s} seconds` : `${Math.round(s / 60)} minutes`);

interface Weight { key: string; label: string; w: number; importance?: number }
interface Signal { p: number; p_long: number; p_short: number; ev_long: number; ev_short: number; tp: number; sl: number; price: number; reasons: string[]; time: number }
interface HeadView {
  learned: number; fast_relearn: boolean; drift_events: number[];
  models: { name: string; weight: number }[];
  calibration: { brier: number | null; buckets: { from: number; n: number; actual: number | null }[] };
}
interface OpenPos { key: string; market: string; symbol: string; side: "LONG" | "SHORT"; qty: number; entry: number; usd: number; opened: number; p: number; reasons: string[]; price: number; move_bps: number; pnl: number }
interface Trade { market?: string; symbol: string; side: string; entry: number; exit: number; usd: number; opened: number; closed: number; p: number; reason: string; move_bps: number; pnl: number; win: boolean; why: string[]; lesson: string }
interface Settings { symbols: string[]; order_usd: number; confidence: number; tp_bps: number; sl_bps: number; max_hold_sec: number; max_open: number; leverage: number; strategy: string; markets: string[] }
interface BotStatus {
  available: boolean;
  owner: boolean;
  market: "spot" | "futures";
  markets?: string[];
  available_markets?: string[];
  state: "no_keys" | "stopped" | "paused" | "learning" | "trading";
  running: boolean;
  has_keys: boolean;
  ready: boolean;
  why_not_ready: string;
  pause_reason: string;
  settings: Settings;
  following: string;
  limits: { max_order_usd: number; max_leverage: number; horizon_sec: number; min_samples: number };
  model: { samples: number; learned_trades: number; accuracy: number | null; accuracy_n: number; confident_accuracy: number | null; confident_n: number; weights: Weight[]; history: [number, number | null, number | null, number][];
    engine?: string; heads?: Record<string, HeadView>; drifts?: { time: number; head: string; symbol: string }[] };
  signals: Record<string, Signal>;
  open: OpenPos[];
  pending?: { symbol: string; side: string; limit: number; usd: number; placed: number }[];
  entry?: string;
  diag?: Record<string, string>;
  trades: Trade[];
  stats: { trades: number; wins: number; pnl: number; today_trades: number; today_pnl: number };
  errors: { time: number; symbol: string; error: string }[];
}

const STATE_TEXT: Record<BotStatus["state"], [string, string]> = {
  no_keys: ["Needs a demo API key", "muted"],
  stopped: ["Stopped - still learning from the market", "muted"],
  paused: ["Paused after losses - learning", "hot"],
  learning: ["Running - learning before the first trade", "hot"],
  trading: ["Running - trading on demo money", "up"],
};

function useBot() {
  const [st, setSt] = useState<BotStatus | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [needKey, setNeedKey] = useState(false);
  const load = useCallback(() => {
    apiGet<BotStatus & { need_key?: boolean }>("/api/bot")
      .then((j) => {
        if (j.need_key) return setNeedKey(true);
        setSt(j); setErr(null); setNeedKey(false);
      })
      .catch((e) => (e instanceof ApiError && e.status === 401 ? setNeedKey(true) : setErr(String(e))));
  }, []);
  useEffect(() => {
    load();
    const iv = window.setInterval(load, 2000);
    window.addEventListener("fr-account", load);
    return () => {
      window.clearInterval(iv);
      window.removeEventListener("fr-account", load);
    };
  }, [load]);
  return { st, setSt, err, load, needKey };
}

function MyBot() {
  const { st, setSt, err, needKey } = useBot();
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const act = async (action: string, body: unknown = {}) => {
    setBusy(true);
    setMsg(null);
    try {
      const j = await apiPost<BotStatus & { ok: boolean; error?: string }>(`/api/bot/${action}`, body);
      if (j.ok === false) setMsg(j.error ?? "Failed");
      else setSt({ ...j, available: true });
    } catch (e) {
      setMsg(String(e).replace(/^Error: /, ""));
    } finally {
      setBusy(false);
    }
  };

  if (needKey && (!st || st.owner)) {
    return (
      <div className="page bot">
        <div className="pagehead">
          <div>
            <h1>AI Bot <span className="demopill">Demo money</span></h1>
            <p>Your own bot, trading demo money while it learns.</p>
          </div>
        </div>
        <ConnectBinance />
      </div>
    );
  }
  if (!st) {
    return (
      <div className="page">
        {err ? <div className="empty">Could not reach the bot: {err}</div> : <div className="skel" style={{ height: 300, borderRadius: 20 }} />}
      </div>
    );
  }
  if (!st.available) return <div className="page"><div className="empty">The AI bot is turned off on this server (BOT_ENABLED=0).</div></div>;

  const [stateText, stateCls] = STATE_TEXT[st.state];
  const winRate = st.stats.trades ? (st.stats.wins / st.stats.trades) * 100 : null;
  const maxW = Math.max(0.05, ...st.model.weights.map((w) => Math.abs(w.w)));

  return (
    <div className="page bot">
      <div className="pagehead">
        <div>
          <h1>AI Bot <span className="demopill">Demo money</span></h1>
          <p>Trades your Binance demo account and learns from every result.</p>
        </div>
        <div className="row">
          {st.running ? (
            <button className="bigbtn stop" disabled={busy} onClick={() => act("stop")}>Stop bot</button>
          ) : (
            <button className="bigbtn go" disabled={busy || !st.has_keys} onClick={() => act("start")}>Start bot</button>
          )}
        </div>
      </div>
      {msg && <div className="softbanner" style={{ margin: "0 0 14px" }}>{msg}</div>}

      <div className={`botstate ${stateCls}`}>
        <span className={`dotlive ${st.running ? "on" : ""}`} />
        <b>{stateText}</b>
        <span className="muted small">
          {st.pause_reason || (st.settings.strategy !== "ai"
            ? (st.following ? `Copies the "${st.following}" bot from the Bot Arena, ${(st.markets ?? [st.market]).join(" + ")} demo` : "Waiting for a bot with 30+ trades and profit to copy")
            : !st.ready ? st.why_not_ready : `Trades when it is ${(st.settings.confidence * 100).toFixed(0)}%+ sure, ${(st.markets ?? [st.market]).join(" + ")} demo`)}
        </span>
      </div>

      {st.owner && !st.has_keys ? <ConnectBinance /> : !st.owner ? <ConnectBinance compact /> : null}

      <div className="stats">
        <div className="card stat">
          <div className="label">Demo profit, all time</div>
          <div className={`value ${st.stats.pnl >= 0 ? "up" : "down"}`}>{money(st.stats.pnl)}</div>
          <div className="foot2">today {money(st.stats.today_pnl)}, {plural(st.stats.today_trades, "trade")}</div>
        </div>
        <div className="card stat">
          <div className="label">Win rate</div>
          <div className="value">{winRate === null ? "—" : `${winRate.toFixed(0)}%`}</div>
          <div className="foot2">{plural(st.stats.wins, "win")} of {plural(st.stats.trades, "trade")}</div>
        </div>
        <div className="card stat">
          <div className="label" title="How often its up/down guess was right. It is not the trade win rate - trades also need to beat the stop and the fees.">Up/down guess accuracy</div>
          <div className="value">{st.model.accuracy === null ? "—" : `${(st.model.accuracy * 100).toFixed(1)}%`}</div>
          <div className="foot2">
            confident: {st.model.confident_accuracy === null ? "—" : `${(st.model.confident_accuracy * 100).toFixed(1)}%`} ({st.model.confident_n}), 50% = coin flip
          </div>
        </div>
        <div className="card stat">
          <div className="label">Learned from</div>
          <div className="value">{st.model.samples.toLocaleString()}</div>
          <div className="foot2">market moments, {st.model.learned_trades} own trades</div>
        </div>
      </div>

      <div className="botgrid">
        <div className="maincol">
          <section className="card">
            <div className="row between"><h3>What the AI thinks now</h3><span className="muted small">chance each trade hits its target first, expected profit after fees</span></div>
            {st.settings.symbols.map((sym) => {
              const s = st.signals[sym];
              const base = sym.replace(/USDT$/, "");
              const conf = st.settings.confidence;
              const canShort = st.market === "futures";
              const long = s ? s.p_long : 0, short = s ? s.p_short : 0;
              const decision = !s ? "WAIT" : s.ev_long > 0 && long >= conf && s.ev_long >= s.ev_short ? "LONG"
                : canShort && s.ev_short > 0 && short >= conf ? "SHORT" : "WAIT";
              return (
                <div key={sym} className="sigrow v2">
                  <span className="coincell"><CoinIcon base={base} size={26} /><b>{base}</b></span>
                  <div className="twobars">
                    <div className="tb"><span className="muted">Long</span><div className="tbar"><span className="up" style={{ width: `${long * 100}%` }} /></div><b>{(long * 100).toFixed(0)}%</b><span className={`small ${s && s.ev_long > 0 ? "up" : "muted"}`}>{s ? `${s.ev_long > 0 ? "+" : ""}${s.ev_long.toFixed(0)}bps` : "—"}</span></div>
                    <div className="tb"><span className="muted">Short</span><div className="tbar"><span className="down" style={{ width: `${short * 100}%` }} /></div><b>{(short * 100).toFixed(0)}%</b><span className={`small ${s && s.ev_short > 0 ? "up" : "muted"}`}>{s ? `${s.ev_short > 0 ? "+" : ""}${s.ev_short.toFixed(0)}bps` : "—"}</span></div>
                  </div>
                  <span className={`decision ${decision.toLowerCase()}`}>{word(decision)}</span>
                  <span className="muted small why">
                    {s ? `target ${(s.tp / 100).toFixed(2)}%, stop ${(s.sl / 100).toFixed(2)}%, ` : ""}{s?.reasons.slice(0, 2).join(", ") || "collecting data…"}
                  </span>
                </div>
              );
            })}
          </section>

          {st.diag && Object.keys(st.diag).length > 0 && (
            <section className="card whyno">
              <h3>What the bot is doing right now</h3>
              {Object.entries(st.diag).map(([k, why]) => (
                <div key={k} className="whyrow small">
                  <span className="coincell"><CoinIcon base={k.split("@")[0].replace(/USDT$/, "")} size={18} /><b>{k.split("@")[0].replace(/USDT$/, "")}</b><span className="pill">{k.includes("@spot") ? "Spot" : "Futures"}</span></span>
                  <span className={why.startsWith("Opening") || why.startsWith("In a trade") || why.startsWith("Copying") ? "up" : "muted"}>{why}</span>
                </div>
              ))}
            </section>
          )}

          <section className="card">
            <div className="row between">
              <h3>Open trades</h3>
              {st.open.length > 0 && <button className="small" disabled={busy} onClick={() => act("close-all")}>Close all</button>}
            </div>
            {(st.pending ?? []).map((p) => (
              <div key={p.symbol} className="small muted" style={{ marginBottom: 6 }}>
                {p.side === "BUY" ? "Buy" : p.side === "SELL" ? "Sell" : p.side} {p.symbol.replace(/USDT$/, "")} ({(p as { market?: string }).market ?? ""}) limit order at {price(p.limit)} waiting to fill (lower fee)…
              </div>
            ))}
            {st.open.length === 0 ? <div className="muted small">No open trades.</div> : (
              <table className="grid mini">
                <thead><tr><th className="left">Coin</th><th className="left">Side</th><th>Entry</th><th>Now</th><th>Move</th><th>P&amp;L</th><th>Open for</th><th /></tr></thead>
                <tbody>
                  {st.open.map((o) => (
                    <tr key={o.key} style={{ cursor: "default" }}>
                      <td className="left"><span className="coincell"><CoinIcon base={o.symbol.replace(/USDT$/, "")} size={20} /><b>{o.symbol.replace(/USDT$/, "")}</b><span className="pill">{o.market === "spot" ? "Spot" : "Futures"}</span></span></td>
                      <td className={`left ${o.side === "LONG" ? "up" : "down"}`}>{word(o.side)}</td>
                      <td>{price(o.entry)}</td>
                      <td>{price(o.price)}</td>
                      <td className={o.move_bps >= 0 ? "up" : "down"}>{pct(o.move_bps / 100)}</td>
                      <td className={o.pnl >= 0 ? "up" : "down"}>{money(o.pnl)}</td>
                      <td className="muted">{Math.round((Date.now() - o.opened) / 1000)}s</td>
                      <td><button className="small" disabled={busy} onClick={() => act("close", { key: o.key })}>Close</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>

          <section className="card">
            <h3>Trade history &amp; lessons</h3>
            {st.trades.length === 0 ? <div className="muted small">No trades yet. The bot first learns from {st.limits.min_samples} market samples (about {Math.ceil((st.limits.min_samples * 5) / 60 / Math.max(1, st.settings.symbols.length)) + Math.ceil(st.limits.horizon_sec / 60)} min).</div> : (
              <div className="tradelist">
                {st.trades.map((t) => (
                  <div key={t.closed + t.symbol} className={`tradeitem ${t.win ? "win" : "loss"}`}>
                    <div className="row between">
                      <span className="coincell">
                        <CoinIcon base={t.symbol.replace(/USDT$/, "")} size={22} />
                        <b>{t.symbol.replace(/USDT$/, "")}</b>
                        <span className={`postag ${t.side === "LONG" ? "up" : "down"}`}>{word(t.side)}</span>
                        {t.market && <span className="pill">{t.market === "spot" ? "Spot" : "Futures"}</span>}
                        <span className="muted small">{t.reason}, {time(t.closed)}</span>
                      </span>
                      <b className={t.win ? "up" : "down"}>{money(t.pnl)} <span className="small">({pct(t.move_bps / 100)})</span></b>
                    </div>
                    <div className="small muted">Entered {price(t.entry)}, exit {price(t.exit)}, {(t.p * 100).toFixed(0)}% sure because {t.why.join(", ") || "—"}</div>
                    <div className={`lesson small ${t.lesson.startsWith("Mistake") ? "hot" : t.win ? "up" : "muted"}`}>{t.lesson}</div>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>

        <div className="sidecol">
          <EngineCard m={st.model} />
          <section className="card">
            <h3>What the AI has learned</h3>
            <div className="muted small" style={{ marginBottom: 10 }}>Bar = how much the neural network uses each reading. Green = pushes towards a winning long, red = against.</div>
            {st.model.weights.slice().sort((a, b) => (b.importance ?? Math.abs(b.w)) - (a.importance ?? Math.abs(a.w))).map((w) => (
              <div key={w.key} className="wrow">
                <span className="small">{w.label}</span>
                <div className="wbar plain">
                  <span className={w.w >= 0 ? "pos" : "neg"} style={{ width: `${Math.max(3, (w.importance ?? Math.abs(w.w) / maxW) * 100)}%`, left: 0 }} />
                </div>
              </div>
            ))}
          </section>
          <AccuracyChart history={st.model.history} />
          <SettingsCard st={st} busy={busy} onSave={(s) => act("settings", s)} onReset={() => confirm("Forget everything the bot learned and start over?") && act("reset")} />
          {st.errors.length > 0 && (
            <section className="card">
              <h3>Recent problems</h3>
              {st.errors.map((e) => <div key={e.time} className="small"><span className="muted">{time(e.time)} {e.symbol}</span> <span className="down">{e.error}</span></div>)}
            </section>
          )}
        </div>
      </div>
      <p className="muted small explain">
        How it learns: every 5 seconds it saves a snapshot of each coin (order book near and far from the price, walls, buy/sell pressure,
        price moves, whales, open interest, top-trader positions) together with its guess. {horizon(st.limits.horizon_sec)} later it checks what really
        happened and corrects itself. Its own losing trades are learned again with 3× weight. It only trades when it has learned enough and its
        confident guesses are right more often than not. Learning does not guarantee profit; this runs on Binance demo money only.
      </p>
    </div>
  );
}

const HEAD_NAME: Record<string, string> = { dir: "Direction (up/down)", long: "Long hits target first", short: "Short hits target first" };

function EngineCard({ m }: { m: BotStatus["model"] }) {
  if (!m.heads) return null;
  const cal = m.heads.long?.calibration;
  return (
    <section className="card engine">
      <h3>AI engine</h3>
      <div className="muted small" style={{ marginBottom: 10 }}>
        A linear model and a neural network predict together. The team gives more say to whichever has been predicting better lately.
      </div>
      {Object.entries(m.heads).map(([k, h]) => (
        <div key={k} className="headrow">
          <div className="row between small"><b>{HEAD_NAME[k] ?? k}</b><span className="muted">{h.learned.toLocaleString()} learned{h.fast_relearn ? ", relearning fast" : ""}</span></div>
          <div className="teambar">
            {h.models.map((md, i) => (
              <span key={md.name} className={i ? "nn" : "lin"} style={{ width: `${md.weight * 100}%` }} title={`${md.name}: ${(md.weight * 100).toFixed(0)}% trust`}>
                {md.weight > 0.18 ? `${md.name.split(" ")[0]} ${(md.weight * 100).toFixed(0)}%` : ""}
              </span>
            ))}
          </div>
        </div>
      ))}
      {cal && cal.brier !== null && (
        <>
          <div className="row between small" style={{ marginTop: 12 }}>
            <b>Is it honest?</b><span className="muted">Brier score {cal.brier} (lower = better, 0.25 = guessing)</span>
          </div>
          <div className="calib">
            {cal.buckets.map((b) => (
              <div key={b.from} className="cb" title={`Said ${(b.from * 100).toFixed(0)}-${(b.from * 100 + 10).toFixed(0)}%: really won ${b.actual === null ? "—" : (b.actual * 100).toFixed(0) + "%"} of ${b.n}`}>
                <span className="said" style={{ height: `${(b.from + 0.05) * 100}%` }} />
                <span className="real" style={{ height: `${(b.actual ?? 0) * 100}%`, opacity: b.n ? 1 : 0 }} />
              </div>
            ))}
          </div>
          <div className="muted small">Grey = what it said, blue = what really happened. Close together = its % can be trusted.</div>
        </>
      )}
      {m.drifts && m.drifts.length > 0 && (
        <div className="small" style={{ marginTop: 10 }}>
          <b>Market changes noticed</b>
          {m.drifts.slice(0, 4).map((d) => <div key={d.time + d.head} className="muted">{time(d.time)}, {d.symbol.replace(/USDT$/, "")}, relearned faster</div>)}
        </div>
      )}
    </section>
  );
}

function AccuracyChart({ history }: { history: BotStatus["model"]["history"] }) {
  const pts = history.filter((h) => h[1] !== null);
  if (pts.length < 2) {
    return <section className="card"><h3>Accuracy over time</h3><div className="muted small">Shows up after the bot has learned for a while (one point every 5 minutes).</div></section>;
  }
  const W = 300, H = 90;
  const xs = (i: number) => (i / (pts.length - 1)) * W;
  const ys = (v: number) => H - ((Math.min(0.7, Math.max(0.3, v)) - 0.3) / 0.4) * H;
  const line = (k: 1 | 2) => pts.filter((p) => p[k] !== null).map((p, i) => `${i ? "L" : "M"}${xs(i).toFixed(1)},${ys(p[k] as number).toFixed(1)}`).join(" ");
  return (
    <section className="card">
      <h3>Accuracy over time</h3>
      <svg viewBox={`0 0 ${W} ${H}`} className="accchart" preserveAspectRatio="none">
        <line x1="0" x2={W} y1={ys(0.5)} y2={ys(0.5)} stroke={tokA("text", 0.2)} strokeDasharray="3 4" />
        <path d={line(1)} fill="none" stroke={tok("accent")} strokeWidth="2" />
        <path d={line(2)} fill="none" stroke={tok("up")} strokeWidth="1.5" opacity=".8" />
      </svg>
      <div className="row small muted" style={{ gap: 14 }}>
        <span><i className="lg" style={{ background: tok("accent") }} />all guesses</span>
        <span><i className="lg" style={{ background: tok("up") }} />confident guesses</span>
        <span>dashed = 50% (coin flip)</span>
      </div>
    </section>
  );
}

function SettingsCard({ st, busy, onSave, onReset }: { st: BotStatus; busy: boolean; onSave: (s: Partial<Settings>) => void; onReset: () => void }) {
  const [s, setS] = useState<Settings>(st.settings);
  const arena = useArena();
  useEffect(() => setS(st.settings), [st.settings.symbols.join(), st.settings.order_usd, st.settings.confidence, st.settings.strategy, (st.settings.markets ?? []).join()]); // eslint-disable-line react-hooks/exhaustive-deps
  const num = (k: keyof Settings, label: string, step = 1, hint = "") => (
    <label className="tfield">
      <span>{label} {hint && <span className="muted">{hint}</span>}</span>
      <input type="number" step={step} value={s[k] as number} onChange={(e) => setS({ ...s, [k]: Number(e.target.value) })} />
    </label>
  );
  return (
    <section className="card trade">
      <h3>Settings</h3>
      <label className="tfield">
        <span>Strategy</span>
        <select aria-label="Strategy" value={s.strategy} onChange={(e) => setS({ ...s, strategy: e.target.value })}>
          <option value="best">Always copy the best bot (auto)</option>
          <option value="ai">AI Learner (own confidence setting)</option>
          {arena?.board.filter((r) => r.key !== "ai").map((r) => (
            <option key={r.key} value={r.key}>Copy {r.name}, win {r.win_rate === null ? "—" : `${(r.win_rate * 100).toFixed(0)}%`}, {r.trades} trades</option>
          ))}
        </select>
      </label>
      <div className="tfield">
        <span>Trade on</span>
        <div className="row wrap" style={{ gap: 14 }}>
          {(["futures", "spot"] as const).map((m) => {
            const avail = (st.available_markets ?? [st.market]).includes(m);
            const cur = s.markets?.length ? s.markets : (st.markets ?? [st.market]);
            return (
              <label key={m} className="chk" style={{ opacity: avail ? 1 : 0.4 }} title={avail ? "" : "Not available on this server"}>
                <input type="checkbox" disabled={!avail} checked={avail && cur.includes(m)}
                  onChange={(e) => {
                    const next = e.target.checked ? Array.from(new Set([...cur, m])) : cur.filter((x) => x !== m);
                    if (next.length) setS({ ...s, markets: next });
                  }} />
                {m === "futures" ? "Futures (long + short)" : "Spot (buy only)"}
              </label>
            );
          })}
        </div>
        {!(st.available_markets ?? [st.market]).includes("futures") && (
          <div className="hot small" style={{ marginTop: 4 }}>
            Futures is not available on this server: Binance blocks futures from this server's location (cloud servers in the USA,
            like Render). Run FlowRadar on your PC and open http://localhost:8080 to trade futures.
          </div>
        )}
      </div>
      <label className="tfield">
        <span>Coins (comma separated)</span>
        <input value={s.symbols.map((x) => x.replace(/USDT$/, "")).join(", ")}
          onChange={(e) => setS({ ...s, symbols: e.target.value.split(",").map((x) => x.trim().toUpperCase()).filter(Boolean).map((x) => (x.endsWith("USDT") ? x : x + "USDT")) })} />
      </label>
      <div className="cards2" style={{ marginBottom: 0, gap: 10 }}>
        {num("order_usd", "Size per trade $", 10, `max ${st.limits.max_order_usd}`)}
        {num("confidence", "Min. chance to win", 0.01, "0.52-0.95")}
        {num("tp_bps", "Take profit", 1, "bps (25 = 0.25%)")}
        {num("sl_bps", "Stop loss", 1, "bps")}
        {num("max_hold_sec", "Max time in trade", 30, "sec")}
        {num("max_open", "Max open trades")}
        {st.market === "futures" && num("leverage", "Leverage", 1, `max ${st.limits.max_leverage}`)}
      </div>
      <button className="primary" disabled={busy} onClick={() => onSave(s)}>Save settings</button>
      {st.owner && <button className="small" disabled={busy} onClick={onReset}>Reset learning</button>}
    </section>
  );
}

export default function BotPage() {
  const [tab, setTab] = useHashTab(["master", "arena", "mine", "volume"] as const, () => (getAccount("demo") ? "mine" : "master"));
  const [following, setFollowing] = useState<string | undefined>();
  const [note, setNote] = useState<string | null>(null);
  useEffect(() => {
    if (!getAccount("demo")) return;
    apiGet<BotStatus>("/api/bot").then((j) => setFollowing(j.settings?.strategy)).catch(() => undefined);
  }, [tab]);
  const follow = async (key: string) => {
    if (!getAccount("demo")) {
      setNote("Connect your Binance demo account first - then your bot copies this one.");
      setTab("mine");
      return;
    }
    try {
      await apiPost("/api/bot/settings", { strategy: key });
      setFollowing(key);
      setNote(null);
    } catch (e) {
      setNote(String((e as Error).message));
    }
  };
  return (
    <>
      <div className="page bottabs">
        <div className="seg" style={{flexWrap:"wrap",maxWidth:"100%"}}>
          <button className={tab === "master" ? "on" : ""} onClick={() => setTab("master")}>Master Trader</button>
          <button className={tab === "arena" ? "on" : ""} onClick={() => setTab("arena")}>Bot Arena</button>
          <button className={tab === "mine" ? "on" : ""} onClick={() => setTab("mine")}>My bot</button>
          <button className={tab === "volume" ? "on" : ""} onClick={() => setTab("volume")}>Volume bot</button>
          <button onClick={() => (location.hash = "#/strategies")}>Strategies</button>
        </div>
        <p><a href="#/signals/bots">Strategy bots · View signals and manage paper trades →</a></p>
        {note && <div className="softbanner" style={{ margin: "12px 0 0" }}>{note}</div>}
      </div>
      {tab === "volume" ? <VolumeBot /> : tab === "master" ? <div className="page" style={{ paddingTop: 8 }}><MasterTraderPanel following={following} onFollow={follow} /></div>
        : tab === "arena" ? <div className="page" style={{ paddingTop: 8 }}><BotArena following={following} onFollow={follow} /></div> : <MyBot />}
    </>
  );
}
