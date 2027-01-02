import { candleInk, axisType, chartGrid } from "../chartStyle";
import StrategyBots from "./StrategyBots";
import ZoneLive from "../components/ZoneLive";
import { useZoneFlow, type ZoneDef } from "../zones";
import { useEffect, useRef, useState } from "react";
import type { IChartApi } from "lightweight-charts";
import { apiGet } from "../api";
import CoinIcon from "../components/CoinIcon";
import SizeCalc from "../components/SizeCalc";
import Star from "../components/Star";
import TestRules from "../components/TestRules";
import { price, usd } from "../format";
import { tok, tokA } from "../theme";

interface Rate { wins: number; losses: number; rate: number | null; avg_r?: number | null }
interface TrialRow {trades:number; wins:number; avg:number|null}
interface Sig {
  confirmed?: boolean;
  symbol: string; side: "LONG" | "SHORT"; kind: string; setup: string; time: number; entry: number; sl: number; tp1: number; tp2: number; rr1: number;
  status: string; price: number; move: number; reasons: string[]; winrate: { coin: Rate | null; all: Rate }; spot_ok: boolean;
  flow: { whale_buys: number; whale_sells: number; whale_buy_usd: number; whale_sell_usd: number; hour_bought?: number; hour_sold?: number };
}
interface SetupRow extends Rate { name: string; paused?: boolean; test_dev_pct?: number; test_held_pct?: number; test_n?: number }
interface Test { signals: number; dev_pct: number; held_pct: number; dev_gross: number; held_gross: number; coins: number; months: number; dev_until: string }
interface View {
  comparison?: {all:TrialRow; filtered:TrialRow};
  updated: number; error: string; lookahead_h: number; coins: number; source?: string; signals: Sig[]; setups: Record<string, SetupRow>;
  paused?: boolean; paused_since?: string; test?: Test;
}
interface Mover { symbol: string; price: number; price_live?: boolean; daily_close?: number; chg_1d: number; chg_7d: number; vol_x: number; breakout: boolean; near_high: number; history: { n: number; hit20: number; hit50: number } }
interface Movers { rows: Mover[]; pooled: { n: number; hit20: number; hit50: number }; rule: string; error: string }
interface CoinData { candles: number[][]; vwap: number | null; resistance: number[]; support: number[]; zones: { kind: string; lo: number; hi: number }[]; gaps: { kind: string; lo: number; hi: number }[] }

const base = (s: string) => s.replace(/USDT$/, "");
const pc = (x: number, d = 1) => `${x > 0 ? "+" : ""}${(x * 100).toFixed(d)}%`;
const ago = (ms: number) => {
  const m = Math.max(0, Math.round((Date.now() - ms) / 60000));
  return m < 60 ? `${m} min ago` : `${Math.round(m / 60)} h ago`;
};
const rTxt = (x: number) => `${x > 0 ? "+" : ""}${x.toFixed(2)}R`;
const pTxt = (x: number) => `${x > 0 ? "+" : ""}${x.toFixed(2)}%`;
const lossTxt = (x: number) => `${Math.abs(x).toFixed(2)}%`;

/** Why the signals are paused, in plain words, from the test the server reports. */
export function pausedText(t: Test): string {
  return `We replayed every setup on ${t.months} months of hourly prices of the ${t.coins} busiest coins: ${t.signals.toLocaleString("en-US")} signals. ` +
    `After a 0.1% fee and 0.05% slippage on entry and on exit, they lost ${lossTxt(t.dev_pct)} per signal on average in the months used to tune them ` +
    `and ${lossTxt(t.held_pct)} in the months held back to check them. Before fees they were close to break-even (${pTxt(t.dev_gross)} and ${pTxt(t.held_gross)}). ` +
    "Removing stablecoins, stock tokens and very tight stops did not change that, and neither did any single setup on its own.";
}
const rateText = (r: Rate | null, who: string) =>
  !r || r.rate === null
    ? `${who}: not enough past cases yet`
    : `${who}: won ${r.wins} of ${r.wins + r.losses} (${Math.round(r.rate * 100)}%)${r.avg_r != null ? `, average ${rTxt(r.avg_r)} per trade` : ""}`;
/** Did this setup make money before? The coin's own history when it has 5+ cases, else all top coins (20+ cases). */
export function madeMoney(w: { coin: Rate | null; all: Rate }): boolean | null {
  const c = w.coin;
  if (c && c.wins + c.losses >= 5 && c.avg_r != null) return c.avg_r > 0;
  if (w.all.wins + w.all.losses >= 20 && w.all.avg_r != null) return w.all.avg_r > 0;
  return null;
}

export default function Signals() {
  const [v, setV] = useState<View | null | "error">(null);
  const [m, setM] = useState<Movers | null>(null);
  const [side, setSide] = useState<"all" | "LONG" | "SHORT">("all");
  const [activeOnly, setActiveOnly] = useState(true);
  const [confirmedOnly, setConfirmedOnly] = useState(true);
  const [goodOnly, setGoodOnly] = useState(false);
  useEffect(() => {
    const load = () => {
      apiGet<View>("/api/signals").then(setV).catch(() => setV((x) => (x && x !== "error" ? x : "error")));
      apiGet<Movers>("/api/signals/movers").then(setM).catch(() => undefined);
    };
    load();
    const iv = window.setInterval(load, 30_000);
    return () => window.clearInterval(iv);
  }, []);
  const d = v && v !== "error" ? v : null;
  const list = (d?.signals ?? []).filter((s) => (!confirmedOnly || s.confirmed !== false) && (side === "all" || s.side === side) && (!activeOnly || s.status === "Active") && (!goodOnly || madeMoney(s.winrate) === true));
  return (
    <div className="page signals">
      <div className="pagehead">
        <div>
          <h1>Signals</h1>
          {d?.paused && <p><b>Paused since {d.paused_since}.</b> None of our original signal setups made money after fees in an {d.test?.months ?? 18}-month test, so we stopped showing new ones. Every signal we showed before stays in the <a href="#/signals/record">public record</a>, results included.</p>}
          {!d?.paused && <p>Trade ideas from support and resistance, demand and supply zones, fair value gaps and real buying and selling, on the top {d?.coins || 30} coins. Every signal shows why, its stop and targets, and how often the same setup won before.</p>}
        </div>
      </div>
      <StrategyBots compact />
      {d?.comparison && <section className="card">
        <h3>Signal filter test · Historical only</h3>
        <p className="small muted">Original setups across the loaded hourly history, including paused ones. The filter requires a 6-hour trend, a matching candle, 55% buying or selling pressure, 1.25× normal volume and reward covering risk after estimated costs.</p>
        <div className="tablewrap"><table className="grid">
          <thead><tr><th>Sample</th><th>Trades</th><th>Net wins</th><th>Win rate</th><th>Mean net / trade</th></tr></thead>
          <tbody>{([d.comparison.all,d.comparison.filtered]).map((r,i)=><tr key={i}>
            <td>{i?"Filtered":"All eligible"}</td><td>{r.trades}</td><td>{r.wins}</td>
            <td>{r.trades?(100*r.wins/r.trades).toFixed(1)+"%":"—"}</td><td>{r.avg==null?"—":pc(r.avg,3)}</td>
          </tr>)}</tbody>
        </table></div>
        <p className="small muted">Next hourly open inside the stop and target, 0.15% costs per side. Requires 48 complete hours. Stop first on ambiguous candles. Timeouts exit at the final close. Trades may overlap. This test cannot enable a paused setup.</p>
      </section>}
      {v === "error" && <p className="muted">Signals could not load. Try again in a minute.</p>}
      {d?.error && <p className="small warnline">{d.error}</p>}
      {d?.paused && d.test && (
        <div className="card sigempty">
          <b>Why the signals are paused</b>
          <p>{pausedText(d.test)}</p>
          <p className="muted">A signal that loses money on average is not worth following, even when some of its trades win. We will switch a setup back on only if it makes money after fees on months it has never seen, and the record will show it.</p>
        </div>
      )}
      {!d?.paused && <div className="toolbar">
        <div className="seg">
          {(["all", "LONG", "SHORT"] as const).map((k) => <button key={k} className={side === k ? "on" : ""} onClick={() => setSide(k)}>{k === "all" ? "All" : k === "LONG" ? "Buy (spot and futures)" : "Sell (futures only)"}</button>)}
        </div>
        <label className="chk small"><input type="checkbox" checked={confirmedOnly} onChange={e=>setConfirmedOnly(e.target.checked)} /> Confirmed setups only</label>
        <label className="chk small"><input type="checkbox" checked={activeOnly} onChange={(e) => setActiveOnly(e.target.checked)} /> Active only</label>
        <label className="chk small"><input type="checkbox" checked={goodOnly} onChange={(e) => setGoodOnly(e.target.checked)} /> Only setups that made money before</label>
        <span className="small muted">{d ? `Checked every hour on closed candles. Updated ${d.updated ? ago(d.updated) : "soon"}.${d.source ? ` Price history: ${d.source}.` : ""}` : ""}</span>
      </div>}

      {!d?.paused && <div className="sigs">
        {!d && v !== "error" && Array.from({ length: 4 }, (_, i) => <div key={i} className="card skel" style={{ height: 260 }} />)}
        {d && d.coins === 0 && !d.error && (
          <div className="card sigempty">
            <b>Getting price history for the top coins…</b>
            <p className="muted">The first signals appear within a few minutes of the server starting. This page refreshes by itself.</p>
          </div>
        )}
        {d && d.coins > 0 && list.length === 0 && (
          <div className="card sigempty">
            <b>No {activeOnly ? "active " : ""}signal right now.</b>
            <p className="muted">Signals only appear when a level breaks with strong buying or selling, or price bounces from a zone. Quiet hours have none, and that is on purpose. {activeOnly ? "Untick “Active only” to see the last 24 hours." : ""}</p>
          </div>
        )}
        {list.map((s) => <SignalCard key={`${s.symbol}-${s.time}-${s.kind}`} s={s} hours={d?.lookahead_h ?? 48} />)}
      </div>}

      <p className="small">Every signal shown here was written down the moment it appeared, with its result after fees: <a href="#/signals/record">see the full public record</a>. Signals are data, not financial advice.</p>

      <p className="small"><b>An honest note.</b> We tested about 245,000 trading rules built on “big money” data and checked each one on months it had never seen. Most lost money after fees, and none was proven to beat chance. No signal here is a sure thing: use a stop, size each trade so a loss costs at most 1% of your account, and judge a setup by its public record, not by one win.</p>

      <p className="small muted">Prefer it automatic? The <a href="#/bot">AI bots</a> trade on their own (demo money first). Signals here are for you to decide: nothing trades by itself.</p>

      {d && (
        <>
          <h2 className="sectionh">How each setup did before (all top coins)</h2>
          <div className="tablewrap">
            <table className="grid">
              <thead><tr><th className="left">Setup</th><th>Won</th><th>Lost</th><th>Win rate</th><th>Average per trade</th><th>{d.test?.months ?? 18}-month test, after fees</th><th className="left">Now</th></tr></thead>
              <tbody>{Object.entries(d.setups).map(([k, x]) => (
                <tr key={k} style={{ cursor: "default" }}><td className="left">{x.name}</td><td className="num up">{x.wins}</td><td className="num down">{x.losses}</td>
                  <td className="num"><b>{x.rate === null ? "—" : `${Math.round(x.rate * 100)}%`}</b></td>
                  <td className={`num ${x.avg_r == null ? "" : x.avg_r > 0 ? "up" : "down"}`}>{x.avg_r == null ? "—" : rTxt(x.avg_r)}</td>
                  <td className={`num ${(x.test_held_pct ?? 0) > 0 ? "up" : "down"}`} title={x.test_dev_pct == null ? "" : `Months used to tune: ${pTxt(x.test_dev_pct)} per signal. Months held back: ${pTxt(x.test_held_pct ?? 0)}.`}>
                    {x.test_held_pct == null ? "—" : `${pTxt(x.test_held_pct)} per signal`}</td>
                  <td className="left small">{x.paused ? <span className="muted">Paused</span> : <b>Live</b>}</td></tr>))}</tbody>
            </table>
          </div>
          <p className="small muted">A win = the first target was reached before the stop within {d.lookahead_h} hours (if both happened in one candle, it counts as a loss). Average per trade is in R: 1R is the distance from entry to the stop, so +0.20R means a trade made a fifth of what it risked, on average, after 0.1% fee and 0.05% slippage on entry and exit. A setup with a low win rate can still lose money even when its targets are bigger than its stops. Measured on the last ~3 weeks of hourly candles of every top coin. The test column is the average result per signal after fees in the 6 months held back in the {d.test?.months ?? 18}-month test (point at it for the months used to tune).{d.source && d.source !== "Binance" ? " Binance is not reachable from this server right now, so history comes from a backup exchange: for hours the server did not measure itself, the buyers-versus-sellers check is skipped." : ""}</p>
        </>
      )}

      <TestRules />

      <h2 className="sectionh">Big movers for spot</h2>
      {m?.error && <p className="small warnline">{m.error}</p>}
      <p className="small muted">{m?.rule} History: across all these coins it happened {m?.pooled.n ?? "—"} times in the last year; {m && m.pooled.n ? `${Math.round((m.pooled.hit20 / m.pooled.n) * 100)}%` : "—"} of those reached +20% within 30 days and {m && m.pooled.n ? `${Math.round((m.pooled.hit50 / m.pooled.n) * 100)}%` : "—"} reached +50%. The rest did not.</p>
      {m && m.rows.length > 0 && <p className="small muted">{moversNote(m.rows)}</p>}
      <div className="tablewrap">
        <table className="grid">
          <thead><tr><th className="left">Coin</th><th>Price</th><th>24h</th><th>7 days</th><th>Volume vs normal</th><th className="left">Now</th><th className="left">This coin before (30-day breakouts)</th></tr></thead>
          <tbody>
            {!m && <tr><td colSpan={7}><div className="skel" style={{ height: 120 }} /></td></tr>}
            {m?.rows.map((r) => (
              <tr key={r.symbol} onClick={() => (location.hash = `#/coin/spot/${r.symbol}`)}>
                <td className="left"><span className="row" style={{ gap: 8 }}><Star base={base(r.symbol)} /><CoinIcon base={base(r.symbol)} size={18} /><b>{base(r.symbol)}</b></span></td>
                <td className="num" title={r.price_live ? "Live price" : "Last daily close: no live price for this coin right now"}>{price(r.price)}{r.price_live ? "" : " *"}</td>
                <td className={`num ${r.chg_1d >= 0 ? "up" : "down"}`}>{pc(r.chg_1d)}</td>
                <td className={`num ${r.chg_7d >= 0 ? "up" : "down"}`}>{pc(r.chg_7d)}</td>
                <td className="num">{r.vol_x.toFixed(1)}x</td>
                <td className="left small">{r.breakout ? <b className="up">30-day breakout on big volume</b> : r.near_high > -0.03 ? "Close to its 30-day high" : <span className="muted">No breakout</span>}</td>
                <td className="left small muted">{r.history.n ? `${r.history.n} times: ${r.history.hit20} reached +20%, ${r.history.hit50} reached +50% within 30 days` : "No past case in the last year"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="small muted disclaimer">Signals and figures come from past and live market data. They are not financial advice and nothing is guaranteed: setups that won before can lose next time. Never risk money you cannot lose.</p>
    </div>
  );
}

function SignalCard({ s, hours }: { s: Sig; hours: number }) {
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const long = s.side === "LONG";
  const pct = (x: number) => pc((x / s.entry - 1) * (long ? 1 : -1), 2);
  const text = `${base(s.symbol)}/USDT ${long ? "BUY" : "SELL (futures)"} - ${s.setup}\nEntry ${price(s.entry)}\nStop-loss ${price(s.sl)}\nTarget 1 ${price(s.tp1)}\nTarget 2 ${price(s.tp2)}\nWhy: ${s.reasons.join("; ")}\nFlowRadar signal, not financial advice.`;
  const copy = () => { navigator.clipboard?.writeText(text); setCopied(true); window.setTimeout(() => setCopied(false), 1500); };
  const verdict = madeMoney(s.winrate);
  const statusCls = s.status === "Active" ? "status-live" : s.status === "TP1 reached" ? "status-live" : s.status === "Stopped out" ? "status-reconnecting" : "status-connecting";
  return (
    <article className={`card sig ${long ? "siglong" : "sigshort"}${open ? " sigopen" : ""}`}>
      <header className="sighead">
        <span className="row" style={{ gap: 8 }}><CoinIcon base={base(s.symbol)} size={22} /><b className="sigcoin">{base(s.symbol)}</b>
          <span className={`badge ${long ? "upbadge" : "downbadge"}`}>{long ? "BUY" : "SELL"}</span>{!s.spot_ok && <span className="badge">Futures only</span>}</span>
        <span className={`status ${statusCls}`}>{s.status}</span>
      </header>
      <div className="sigsetup"><b>{s.setup}</b> {s.confirmed != null && <small>{s.confirmed?"Filter passed":"Outside filter"}</small>} <span className="muted small">{ago(s.time)}</span></div>
      <dl className="siglv">
        <div><dt>Entry</dt><dd>{price(s.entry)}</dd></div>
        <div><dt>Stop-loss</dt><dd className="down">{price(s.sl)} <small>{pct(s.sl)}</small></dd></div>
        <div><dt>Target 1</dt><dd className="up">{price(s.tp1)} <small>{pct(s.tp1)}</small></dd></div>
        <div><dt>Target 2</dt><dd className="up">{price(s.tp2)} <small>{pct(s.tp2)}</small></dd></div>
      </dl>
      <div className="small sigmeta">Reward to risk {s.rr1}:1 to target 1. Now {price(s.price)} ({pc(s.move, 2)} since the signal).</div>
      <SizeCalc entry={s.entry} sl={s.sl} tp1={s.tp1} />
      <div className="sigwhy">
        <div className="label">Why this trade</div>
        <ul>{s.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
      </div>
      <div className="sigflow small">
        {s.flow.whale_buys + s.flow.whale_sells > 0
          ? <span>Whales today: <b className="up">{s.flow.whale_buys} buys ({usd(s.flow.whale_buy_usd)})</b>, <b className="down">{s.flow.whale_sells} sells ({usd(s.flow.whale_sell_usd)})</b></span>
          : <span className="muted">No whale trades on {base(s.symbol)} today so far.</span>}
        {s.flow.hour_bought !== undefined && <span>Last hour: bought {usd(s.flow.hour_bought)}, sold {usd(s.flow.hour_sold ?? 0)}</span>}
      </div>
      <div className="sigrate small">
        <div className="label">How often this setup won before</div>
        <div>{rateText(s.winrate.coin, base(s.symbol))}</div>
        <div className="muted">{rateText(s.winrate.all, "All top coins")}</div>
        <div className="muted">Win = target 1 before the stop within {hours} hours. Costs included.</div>
        {verdict !== null && <div className={verdict ? "up" : "down"}><b>{verdict ? "This setup made money before." : "This setup lost money before. Be careful."}</b></div>}
      </div>
      <div className="row sigbtns">
        <button onClick={copy}>{copied ? "Copied" : "Copy trade"}</button>
        <button onClick={() => setOpen(!open)} aria-expanded={open}>{open ? "Hide chart" : "Chart and levels"}</button>
        <a className="small" href={`#/coin/spot/${s.symbol}`}>Open {base(s.symbol)}</a>
      </div>
      {open && <><SigChart s={s} /><SigZones s={s} /></>}
    </article>
  );
}

/** Live trading around the signal's own prices: entry, stop-loss and the first target. */
function SigZones({ s }: { s: Sig }) {
  const h = Math.max(Math.abs(s.entry - s.sl) * 0.12, s.entry * 0.0003);
  const at = (key: string, label: string, kind: ZoneDef["kind"], p: number): ZoneDef => ({ key, label, kind, lo: p - h, hi: p + h });
  const flow = useZoneFlow(s.symbol, [at("e", "Entry", "plain", s.entry), at("s", "Stop-loss", "down", s.sl), at("t", "Target 1", "up", s.tp1)]);
  return <ZoneLive d={flow.d} zones={flow.zones} title="Live trading at these prices" />;
}

function SigChart({ s }: { s: Sig }) {
  const box = useRef<HTMLDivElement>(null);
  const [d, setD] = useState<CoinData | null | "error">(null);
  useEffect(() => { apiGet<CoinData>(`/api/signals/coin/${s.symbol}`).then(setD).catch(() => setD("error")); }, [s.symbol]);
  useEffect(() => {
    const el = box.current;
    if (!el || !d || d === "error") return;
    let chart: IChartApi | null = null, gone = false;
    import("lightweight-charts").then((lc) => {
      if (gone) return;
      chart = lc.createChart(el, { autoSize: true, layout: { background: { type: lc.ColorType.Solid, color: "transparent" }, ...axisType, attributionLogo: false },
        grid: chartGrid, rightPriceScale: { borderColor: tok("hair") },
        timeScale: { borderColor: tok("hair"), timeVisible: true }, localization: { priceFormatter: (p: number) => price(p) } });
      const lo = Math.min(s.sl, s.tp1, s.tp2, s.entry), hi = Math.max(s.sl, s.tp1, s.tp2, s.entry);
      const c = chart.addCandlestickSeries({
        ...candleInk(),
        // keep entry, stop and both targets on screen
        autoscaleInfoProvider: (base: () => { priceRange: { minValue: number; maxValue: number } } | null) => {
          const r = base();
          return r ? { priceRange: { minValue: Math.min(r.priceRange.minValue, lo), maxValue: Math.max(r.priceRange.maxValue, hi) } } : r;
        },
      });
      c.setData(d.candles.map((x) => ({ time: (x[0] / 1000) as never, open: x[1], high: x[2], low: x[3], close: x[4] })));
      // the trade's own lines get price labels; the context lines (levels, zones, gaps) only a faint line,
      // and only the ones nearest the price, so nothing piles up on the right edge
      const line = (p: number, color: string, title: string, style = 0, label = false) =>
        c.createPriceLine({ price: p, color, lineWidth: label ? 2 : 1, lineStyle: style, axisLabelVisible: label, title });
      const near = (xs: number[], n: number) => [...xs].sort((a, b) => Math.abs(a - s.entry) - Math.abs(b - s.entry)).slice(0, n);
      near(d.resistance, 2).forEach((r) => line(r, tokA("down", 0.55), "Resistance", 1));
      near(d.support, 2).forEach((r) => line(r, tokA("up", 0.55), "Support", 1));
      d.zones.filter((z) => Math.abs((z.lo + z.hi) / 2 - s.entry) <= (hi - lo) * 1.5).slice(0, 2)
        .forEach((z) => { const col = z.kind === "DZ" ? tokA("up", 0.35) : tokA("down", 0.35); line(z.lo, col, z.kind === "DZ" ? "Demand" : "Supply", 2); line(z.hi, col, "", 2); });
      d.gaps.filter((g) => Math.abs((g.lo + g.hi) / 2 - s.entry) <= (hi - lo) * 1.5).slice(0, 1)
        .forEach((g) => { const col = tokA("warn", 0.45); line(g.lo, col, "Gap", 3); line(g.hi, col, "", 3); });
      if (d.vwap) line(d.vwap, tokA("accent", 0.8), "VWAP", 3);
      line(s.entry, tok("text-2"), "Entry", 0, true);
      line(s.sl, tok("down"), "Stop", 0, true);
      line(s.tp1, tok("up"), "Target 1", 0, true);
      line(s.tp2, tok("up"), "Target 2", 2, true);
      chart.timeScale().fitContent();
    });
    return () => { gone = true; chart?.remove(); };
  }, [d, s]);
  if (d === "error") return <p className="small muted">The chart could not load.</p>;
  return <div className="sigchart"><div ref={box} className="sigplot" /><p className="small muted">Hourly candles. Labelled on the right: entry, stop and targets. Faint lines: the nearest support and resistance (dotted), demand and supply zones (dashed), a fair value gap (yellow) and today's fair value (VWAP, blue).</p></div>;
}

/** Says which numbers in the movers table are live and which come from the last closed daily candle. */
export function moversNote(rows: Mover[]): string {
  const closed = rows.find((r) => r.daily_close)?.daily_close;
  const day = closed ? new Date(closed - 1).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" }) : "";
  const stale = rows.filter((r) => !r.price_live).length;
  const live = stale === 0 ? "Price, 24h and 7 days are live." : stale === rows.length
    ? "Live prices are not reachable right now: prices are the last daily close."
    : "Price, 24h and 7 days are live, except coins marked * (last daily close).";
  return `${live} Volume and the breakout check use full days${day ? `, the last one ending ${day} (UTC)` : ""}.`;
}
