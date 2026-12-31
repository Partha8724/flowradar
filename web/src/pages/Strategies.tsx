import { lazy, Suspense, useEffect, useRef, useState } from "react";
import type { IChartApi } from "lightweight-charts";
import { apiGet, apiPost } from "../api";
import { useAccess } from "../components/Billing";
import { price } from "../format";
import { tok } from "../theme";

const StrategyTest = lazy(() => import("./StrategyTest"));

export interface Stats { trades: number; win_rate: number | null; dollar_became: number | null; max_drawdown: number; profit_factor: number | null;
  hold_became: number | null; hold_max_drawdown: number; from: number | null; to: number | null;
  avg_win?: number | null; avg_loss?: number | null; avg_trade?: number | null; split?: Split | null }
interface Part { trades: number; win_rate: number | null; avg_trade: number | null; change: number | null; hold_change: number | null }
interface Split { cut: number; older: Part; recent: Part }
interface Signal { time: number; kind: "BUY" | "SELL"; reason: string; price: number }
interface Status { in_trade: boolean; last_close: number | null; last_time: number | null; entry_time?: number; entry_price?: number; profit?: number;
  take_profit?: number; stop_loss?: number; locked?: boolean; lock_pct?: number; stop_level?: number; channel_exit?: number | null; latest_signal: Signal | null }
interface Strat { key: string; name: string; group: string; tf: "1d" | "4h"; type: string; type_name: string; params: Record<string, number>; stats: Stats | null; status: Status | null }
interface View { symbol: string; loading?: boolean; error: string; source?: string; updated: number; data: Record<string, { candles: number; from: number | null; to: number | null }>; strategies: Strat[] }
export interface Trade { entry_time: number; entry_price: number; exit_time: number; exit_price: number; profit: number; reason: string }
interface Detail extends Strat { loading?: boolean; ranges: Record<string, [number, number]>; defaults: Record<string, number>; equity: [number, number][]; hold: [number, number][]; trades: Trade[]; error: string }

const GROUPS = ["High win rate", "Balanced", "Big profit"];
const DISCLAIMER = "Backtest results, not financial advice. Past results do not guarantee future profit.";
export const day = (ms?: number | null) => (ms ? new Date(ms).toISOString().slice(0, 10) : "—");
export const when = (ms: number, tf: string) => (tf === "4h" ? new Date(ms).toISOString().slice(0, 16).replace("T", " ") + " UTC" : day(ms));
export const pc = (x: number | null | undefined, d = 1) => (x === null || x === undefined ? "—" : `${x > 0 ? "+" : ""}${(x * 100).toFixed(d)}%`);
export const money = (x: number | null | undefined) => (x === null || x === undefined ? "—" : `$${x >= 100 ? x.toFixed(0) : x.toFixed(2)}`);
const tfName = (tf: string) => (tf === "4h" ? "4-hour candles" : "daily candles");

function StatusText({ s, tf }: { s: Status | null; tf: string }) {
  if (!s) return <span className="muted">Waiting for data</span>;
  if (!s.in_trade) return <span className="muted">Flat (in cash)</span>;
  return <span><b className="up">In trade</b> since {when(s.entry_time as number, tf)} at {price(s.entry_price as number)}, <b className={(s.profit ?? 0) >= 0 ? "up" : "down"}>{pc(s.profit)}</b></span>;
}

function SignalText({ sig, tf }: { sig: Signal | null; tf: string }) {
  if (!sig) return <span className="muted">No signal yet</span>;
  const cls = sig.kind === "BUY" || sig.reason === "Take profit" ? "up" : sig.reason === "Stop loss" ? "down" : "";
  return <span><b className={cls}>{sig.kind === "BUY" ? "Buy" : sig.reason}</b> at {price(sig.price)}, {when(sig.time, tf)}</span>;
}

/** #/strategies: signals board of the top coins. #/strategies/<COIN>: all 10 on one coin. #/strategies/<COIN>/<key>: one strategy.
 *  (#/strategies/b7 still works and means BTC.) */
export default function Strategies({ parts }: { parts: string[] }) {
  const [a, b] = parts;
  if (a === "test") return <Suspense fallback={<div className="page"><div className="skel" style={{ height: 420 }} /></div>}><StrategyTest /></Suspense>;
  if (a && /^b\d+$/.test(a)) return <StrategyPage id={a} symbol="BTCUSDT" />;
  if (a && b) return <StrategyPage id={b} symbol={a.toUpperCase()} />;
  if (a) return <Compare symbol={a.toUpperCase()} />;
  return <Board />;
}

export const base = (sym: string) => sym.replace(/USDT$/, "");

function CoinPicker({ current }: { current?: string }) {
  const [coins, setCoins] = useState<{ symbol: string; base: string }[]>([]);
  const [q, setQ] = useState("");
  useEffect(() => { apiGet<{ coins: { symbol: string; base: string }[] }>("/api/strats/coins").then((j) => setCoins(j.coins)).catch(() => undefined); }, []);
  const go = (e?: React.FormEvent) => {
    e?.preventDefault();
    const v = q.trim().toUpperCase().replace(/[^A-Z0-9]/g, "");
    if (!v) return;
    location.hash = `#/strategies/${v.endsWith("USDT") ? v : v + "USDT"}`;
  };
  return (
    <form className="coinpick" onSubmit={go}>
      <label className="small muted" htmlFor="coinq">Any coin</label>
      <input id="coinq" list="coinlist" placeholder={current ? base(current) : "ETH, SOL, DOGE…"} value={q} onChange={(e) => setQ(e.target.value)} />
      <datalist id="coinlist">{coins.map((c) => <option key={c.symbol} value={c.base || base(c.symbol)} />)}</datalist>
      <button type="submit">Show strategies</button>
    </form>
  );
}

interface BoardCell { in_trade: boolean; profit?: number; signal: Signal | null; win_rate: number | null; became: number | null; trades: number }
interface Reach { coins: number; profit: number; beat_hold: number }
interface BoardView { strategies: { key: string; name: string; group: string; tf: string; reach?: Reach }[]; coins: { symbol: string; loading: boolean; cells?: Record<string, BoardCell> }[]; error: string }

/** The plain truth next to the backtest: how big the losses are, and whether it still worked in the last 2 years. */
export function HonestCheck({ st, intro, extra = [] }: { st: Stats; intro?: string; extra?: string[] }) {
  const notes: string[] = [...extra];
  if (st.avg_win && st.avg_loss && st.avg_loss > st.avg_win * 1.5) {
    notes.push(`Wins are small and losses are big: one average loss takes away about ${Math.round(st.avg_loss / st.avg_win)} average wins. A high win rate alone does not mean profit.`);
  }
  if ((st.dollar_became ?? 0) < (st.hold_became ?? 0)) notes.push("Over the whole test, just holding the coin made more money than this strategy.");
  const sp = st.split;
  if (sp && sp.recent.change !== null && sp.recent.hold_change !== null && sp.recent.change < sp.recent.hold_change) notes.push("In the last 2 years, just holding did better.");
  if (sp && (sp.recent.avg_trade ?? 0) < 0) notes.push("In the last 2 years the average trade lost money.");
  if (sp && sp.recent.trades < 5) notes.push(`Only ${sp.recent.trades} trade${sp.recent.trades === 1 ? "" : "s"} in the last 2 years: too few to judge.`);
  return (
    <section className="card honestcheck">
      <h2 className="sectionh" style={{ marginTop: 0 }}>Honest check</h2>
      <p className="small muted">{intro ?? "The settings were chosen by looking at the whole history, which flatters any backtest. The last 2 years show how it did lately."}</p>
      {sp && (
        <div className="tablewrap" style={{ margin: "10px 0" }}>
          <table className="grid mini">
            <thead><tr><th className="left">Part of the test</th><th>Trades</th><th>Win rate</th><th>Per trade</th><th>Strategy</th><th>Just holding</th></tr></thead>
            <tbody>
              {([["Older years", sp.older, `to ${day(sp.cut)}`], ["Last 2 years", sp.recent, `from ${day(sp.cut)}`]] as [string, Part, string][]).map(([name, x, when]) => (
                <tr key={name} style={{ cursor: "default" }}>
                  <td className="left"><b>{name}</b> <span className="muted small">{when}</span></td>
                  <td className="num">{x.trades}</td>
                  <td className="num">{x.win_rate === null ? "—" : `${Math.round(x.win_rate * 100)}%`}</td>
                  <td className={`num ${(x.avg_trade ?? 0) >= 0 ? "up" : "down"}`}>{pc(x.avg_trade, 2)}</td>
                  <td className={`num ${(x.change ?? 0) >= 0 ? "up" : "down"}`}><b>{pc(x.change, 0)}</b></td>
                  <td className="num">{pc(x.hold_change, 0)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {notes.length > 0 ? <ul className="small honestnotes">{notes.map((n) => <li key={n}>{n}</li>)}</ul>
        : <p className="small">No warning signs in this test. Past results still do not promise future ones.</p>}
    </section>
  );
}

function Board() {
  const [b, setB] = useState<BoardView | null | "error">(null);
  useEffect(() => {
    const load = () => apiGet<BoardView>("/api/strats/board").then(setB).catch(() => setB((x) => (x && x !== "error" ? x : "error")));
    load();
    const iv = window.setInterval(load, 30_000);
    return () => window.clearInterval(iv);
  }, []);
  const d = b && b !== "error" ? b : null;
  return (
    <div className="page strategies">
      <div className="pagehead">
        <div>
          <h1>Strategies on every coin</h1>
          <p>Ten rule-based strategies, long only, on closed daily and 4-hour candles. The board shows the top coins right now; pick any other coin below.</p>
        </div>
      </div>
      <a className="card stcta" href="#/signals/bots"><span><b>Strategy bots</b><small>Compare market tests, signals and automatic paper fills</small></span><span className="btn-white">Explore</span></a>
      <a className="card stcta" href="#/strategies/test"><span><b>Test your own strategy</b><small className="muted">Pick when to buy and sell, and see what it would have done on real past prices.</small></span><span className="btn-white">Start</span></a>
      <p className="small"><a href="#/bot/arena">AI bots tested live</a></p>
      <CoinPicker />
      {b === "error" && <p className="muted">Could not load the board. Try again in a minute.</p>}
      {d?.error && <p className="small warnline">{d.error}</p>}
      <div className="tablewrap">
        <table className="grid boardgrid">
          <thead>
            <tr>
              <th className="left">Coin</th>
              {(d?.strategies ?? []).map((s, i) => <th key={s.key} title={`${s.name} (${s.group}, ${s.tf === "4h" ? "4-hour" : "daily"})`}>{i + 1}</th>)}
              <th>In trade</th>
            </tr>
          </thead>
          <tbody>
            {!d && Array.from({ length: 8 }, (_, i) => <tr key={i}><td colSpan={12}><div className="skel" style={{ height: 20 }} /></td></tr>)}
            {d?.coins.map((c) => {
              const n = c.cells ? Object.values(c.cells).filter((x) => x.in_trade).length : 0;
              return (
                <tr key={c.symbol} onClick={() => (location.hash = `#/strategies/${c.symbol}`)}>
                  <td className="left"><a href={`#/strategies/${c.symbol}`}><b>{base(c.symbol)}</b></a></td>
                  {d.strategies.map((s) => {
                    const x = c.cells?.[s.key];
                    if (c.loading || !x) return <td key={s.key} className="num muted small">{c.loading ? "…" : "—"}</td>;
                    const tip = `${s.name}: ${x.in_trade ? `in trade ${pc(x.profit)}` : "flat"}. Backtest: ${x.trades} trades, ${x.win_rate === null ? "—" : Math.round(x.win_rate * 100) + "% wins"}, $1 became ${money(x.became)}`;
                    return <td key={s.key} className={`num small ${x.in_trade ? ((x.profit ?? 0) >= 0 ? "up" : "down") : "muted"}`} title={tip}>{x.in_trade ? pc(x.profit) : "Flat"}</td>;
                  })}
                  <td className="num"><b>{c.loading ? "…" : `${n} of 10`}</b></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {d && (
        <ol className="stratkey small">
          {d.strategies.map((s) => (
            <li key={s.key}>{s.name} <span className="muted">({s.group}, {s.tf === "4h" ? "4H" : "1D"})</span>
              {s.reach && s.reach.coins > 0 && <span className="muted">: made money on <b className="plain">{s.reach.profit} of {s.reach.coins}</b> coins, beat just holding on <b className="plain">{s.reach.beat_hold}</b></span>}
            </li>
          ))}
        </ol>
      )}
      <p className="small muted">The settings were chosen on Bitcoin's history. "Made money on" counts the board coins where the same settings ended with more than $1, a fairer test than one coin. Each cell: in a trade (with its profit so far) or flat. Hover a cell for the backtest. Costs: 0.1% fee + 0.05% slippage on every buy and sell.</p>
      <p className="small muted disclaimer">{DISCLAIMER}</p>
    </div>
  );
}

function Compare({ symbol }: { symbol: string }) {
  const [v, setV] = useState<View | null | "error">(null);
  useEffect(() => {
    setV(null);
    let iv = 0;
    const load = () => apiGet<View & { loading?: boolean }>(`/api/strats?symbol=${symbol}`).then((j) => {
      setV(j);
      window.clearInterval(iv);
      iv = window.setInterval(load, j.loading ? 3000 : 60_000);  // poll fast while the history downloads
    }).catch(() => setV((x) => (x && x !== "error" ? x : "error")));
    load();
    return () => window.clearInterval(iv);
  }, [symbol]);
  const d = v && v !== "error" ? v : null;
  const hold = d?.strategies.find((s) => s.tf === "1d" && s.stats)?.stats;
  return (
    <div className="page strategies">
      <div className="pagehead">
        <div>
          <h1>{base(symbol)} strategies</h1>
          <p>All ten strategies on {base(symbol)}/USDT, long only, on closed daily and 4-hour candles, with their live status and full backtest.</p>
        </div>
      </div>
      <p className="small"><a href="#/strategies">Signals board, all top coins</a></p>
      <CoinPicker current={symbol} />
      {v === "error" && <p className="muted">Could not load {base(symbol)}. Check the coin name, or try again in a minute.</p>}
      {d?.loading && !d.error && <p className="small warnline">Downloading {base(symbol)} price history since 2017 and running the backtests. This takes a few seconds the first time.</p>}
      {d?.error && <p className="small warnline">{d.error}</p>}
      {d && (
        d.data["1d"] && <p className="small muted">{symbol} price history{d.source && d.source !== "binance" ? `: newest candles from ${({ okx: "OKX", gate: "Gate.io", coinbase: "Coinbase (USD)" } as Record<string, string>)[d.source] ?? d.source} (a backup: Binance is not reachable from this server right now)` : " from Binance"}. Daily: {d.data["1d"].candles} candles from {day(d.data["1d"].from)}; 4-hour: {d.data["4h"]?.candles ?? 0} candles. Costs in every backtest: 0.1% fee + 0.05% slippage on each buy and sell. Coins with a short history have fewer (or no) trades: the 200-candle averages need 200 candles first.</p>
      )}
      <div className="tablewrap">
        <table className="grid stratgrid">
          <thead><tr><th className="left">Strategy</th><th>Win rate</th><th>Trades</th><th>$1 became</th><th>Max drawdown</th><th>Profit factor</th><th className="left">Now</th><th className="left">Latest signal</th></tr></thead>
          <tbody>
            {!d && Array.from({ length: 10 }, (_, i) => <tr key={i}><td colSpan={8}><div className="skel" style={{ height: 20 }} /></td></tr>)}
            {d && GROUPS.map((g) => [
              <tr key={g} className="grouprow"><td colSpan={8} className="left"><b>{g}</b></td></tr>,
              ...d.strategies.filter((s) => s.group === g).map((s) => (
                <tr key={s.key} onClick={() => (location.hash = `#/strategies/${symbol}/${s.key}`)}>
                  <td className="left"><a href={`#/strategies/${symbol}/${s.key}`}><b>{s.name}</b></a><span className="muted small"> {s.tf === "4h" ? "4H" : "1D"}</span></td>
                  <td className="num">{s.stats?.win_rate === null || !s.stats ? "—" : `${Math.round((s.stats.win_rate ?? 0) * 100)}%`}</td>
                  <td className="num">{s.stats?.trades ?? "—"}</td>
                  <td className="num"><b>{money(s.stats?.dollar_became)}</b></td>
                  <td className="num down">{s.stats ? pc(s.stats.max_drawdown, 0) : "—"}</td>
                  <td className="num">{s.stats?.profit_factor ?? "—"}</td>
                  <td className="left small"><StatusText s={s.status} tf={s.tf} /></td>
                  <td className="left small"><SignalText sig={s.status?.latest_signal ?? null} tf={s.tf} /></td>
                </tr>
              )),
            ])}
            {hold && (
              <tr className="holdrow" style={{ cursor: "default" }}>
                <td className="left"><b>Buy and hold {base(symbol)}</b><span className="muted small"> same period</span></td>
                <td className="num">—</td><td className="num">1</td><td className="num"><b>{money(hold.hold_became)}</b></td><td className="num down">{pc(hold.hold_max_drawdown, 0)}</td><td className="num">—</td><td colSpan={2} />
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <p className="small muted disclaimer">{DISCLAIMER}</p>
    </div>
  );
}

function StrategyPage({ id, symbol }: { id: string; symbol: string }) {
  const [d, setD] = useState<Detail | null | "error">(null);
  const owner = useAccess()?.tier === "owner";
  const load = () => apiGet<Detail>(`/api/strats/${id}?symbol=${symbol}`).then(setD).catch(() => setD("error"));
  useEffect(() => {
    load();
    const iv = window.setInterval(load, d && d !== "error" && d.loading ? 3000 : 60_000);
    return () => window.clearInterval(iv);
  }, [id, symbol, d && d !== "error" && d.loading]); // eslint-disable-line react-hooks/exhaustive-deps
  if (d === "error") return <div className="page"><p className="muted">This strategy could not load. <a href="#/strategies">All strategies</a></p></div>;
  if (!d) return <div className="page"><div className="skel" style={{ height: 420 }} /></div>;
  const s = d.status, st = d.stats;
  return (
    <div className="page strategies">
      <p className="small"><a href={`#/strategies/${symbol}`}>All {base(symbol)} strategies</a> · <a href="#/strategies">Signals board</a></p>
      <div className="pagehead">
        <div>
          <h1>{base(symbol)}: {d.name}</h1>
          <p><span className="badge">{d.group}</span> {tfName(d.tf)}, {d.type_name}</p>
        </div>
      </div>
      {d.error && <p className="small warnline">{d.error}</p>}
      {(d as Detail & { loading?: boolean }).loading && !d.error && <p className="small warnline">Downloading {base(symbol)} price history and running the backtest. This takes a few seconds the first time.</p>}
      <div className="stratcards">
        <section className="card">
          <div className="label">Now</div>
          <div className="stratnow"><StatusText s={s} tf={d.tf} /></div>
          {s?.in_trade && (
            <dl className="stratlv">
              {s.take_profit !== undefined && <div><dt>Take profit</dt><dd className="up">{price(s.take_profit)}</dd></div>}
              {s.stop_loss !== undefined && <div><dt>Stop loss</dt><dd className="down">{price(s.stop_loss)}</dd></div>}
              {s.locked && <div><dt>Locked at +{((s.lock_pct ?? 0) * 100).toFixed(0)}%, trailing stop</dt><dd className="down">{price(s.stop_level as number)}</dd></div>}
              {s.channel_exit !== undefined && s.channel_exit !== null && <div><dt>Channel exit below</dt><dd className="down">{price(s.channel_exit)}</dd></div>}
            </dl>
          )}
          <div className="small muted">Last closed candle: {s?.last_time ? when(s.last_time, d.tf) : "—"}, close {s?.last_close ? price(s.last_close) : "—"}</div>
        </section>
        <section className="card">
          <div className="label">Latest signal</div>
          <div className="stratnow"><SignalText sig={s?.latest_signal ?? null} tf={d.tf} /></div>
        </section>
      </div>

      {st && (
        <dl className="stratstats">
          <div><dt>Win rate</dt><dd>{st.win_rate === null ? "—" : `${Math.round(st.win_rate * 100)}%`}</dd></div>
          <div><dt>Trades</dt><dd>{st.trades}</dd></div>
          <div><dt>$1 became</dt><dd>{money(st.dollar_became)}</dd></div>
          <div><dt>Max drawdown</dt><dd className="down">{pc(st.max_drawdown, 0)}</dd></div>
          <div><dt>Profit factor</dt><dd>{st.profit_factor ?? "—"}</dd></div>
          <div><dt>Buy and hold: $1 became</dt><dd>{money(st.hold_became)} <span className="small muted">({pc(st.hold_max_drawdown, 0)} max drawdown)</span></dd></div>
          <div><dt>Average win</dt><dd className="up">{pc(st.avg_win ?? null)}</dd></div>
          <div><dt>Average loss</dt><dd className="down">{st.avg_loss == null ? "—" : pc(-st.avg_loss)}</dd></div>
          <div><dt>Average per trade</dt><dd className={(st.avg_trade ?? 0) >= 0 ? "up" : "down"}>{pc(st.avg_trade ?? null, 2)}</dd></div>
        </dl>
      )}
      {st && <p className="small muted">Backtest from {day(st.from)} to {day(st.to)}, with 0.1% fee + 0.05% slippage on every buy and sell.</p>}
      {st && <HonestCheck st={st} />}

      <h2 className="sectionh">Equity: strategy vs buy and hold</h2>
      <EquityChart eq={d.equity} hold={d.hold} coin={base(symbol)} />

      <h2 className="sectionh">Settings</h2>
      <Settings d={d} owner={owner} onSaved={load} />

      <h2 className="sectionh">Trades ({d.trades.length})</h2>
      <div className="tablewrap">
        <table className="grid">
          <thead><tr><th className="left">Entry</th><th>Entry price</th><th className="left">Exit</th><th>Exit price</th><th>Profit</th><th className="left">Reason</th></tr></thead>
          <tbody>
            {d.trades.length === 0 && <tr><td colSpan={6} className="left muted">No closed trades yet.</td></tr>}
            {d.trades.map((t) => (
              <tr key={t.entry_time} style={{ cursor: "default" }}>
                <td className="left">{when(t.entry_time, d.tf)}</td><td className="num">{price(t.entry_price)}</td>
                <td className="left">{when(t.exit_time, d.tf)}</td><td className="num">{price(t.exit_price)}</td>
                <td className={`num ${t.profit >= 0 ? "up" : "down"}`}>{pc(t.profit, 2)}</td><td className="left">{t.reason}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="small muted disclaimer">{DISCLAIMER}</p>
    </div>
  );
}

export function EquityChart({ eq, hold, coin = "BTC" }: { eq: [number, number][]; hold: [number, number][]; coin?: string }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = box.current;
    if (!el || !eq.length) return;
    let chart: IChartApi | null = null, gone = false;
    import("lightweight-charts").then((lc) => {
      if (gone) return;
      chart = lc.createChart(el, {
        autoSize: true, layout: { background: { type: lc.ColorType.Solid, color: "transparent" }, textColor: tok("text-3"), attributionLogo: false },
        grid: { vertLines: { visible: false }, horzLines: { color: tok("hair") } }, rightPriceScale: { mode: lc.PriceScaleMode.Logarithmic, borderColor: tok("hair") },
        timeScale: { borderColor: tok("hair") }, handleScroll: false, handleScale: false,
        localization: { priceFormatter: (p: number) => `$${p >= 100 ? p.toFixed(0) : p.toFixed(2)}` },
      });
      const toLine = (c: [number, number][]) => c.map(([t, v]) => ({ time: (t / 1000) as never, value: v }));
      chart.addLineSeries({ color: tok("text-3"), lineWidth: 1, title: "Buy and hold", priceLineVisible: false, lastValueVisible: true }).setData(toLine(hold));
      chart.addLineSeries({ color: tok("up"), lineWidth: 2, title: "Strategy", priceLineVisible: false }).setData(toLine(eq));
      chart.timeScale().fitContent();
    });
    return () => { gone = true; chart?.remove(); };
  }, [eq, hold]);
  return <div className="card eqchart"><div ref={box} className="eqplot" /><p className="small muted">$1 at the start, log scale. Green: this strategy. Grey: buy and hold {coin}.</p></div>;
}

function Settings({ d, owner, onSaved }: { d: Detail; owner: boolean; onSaved: () => void }) {
  const [vals, setVals] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState("");
  const pctKeys = ["TP", "SL", "LOCK", "TRAIL"];
  const show = (k: string, v: number) => (pctKeys.includes(k) ? `${+(v * 100).toFixed(2)}%` : String(v));
  const save = async (reset = false) => {
    setMsg("");
    const params: Record<string, number> = {};
    for (const [k, v] of Object.entries(vals)) {
      if (v === "") continue;
      params[k] = pctKeys.includes(k) ? Number(v) / 100 : Number(v);
    }
    try {
      await apiPost(`/api/strats/${d.key}/params`, reset ? { reset: true } : { params });
      setVals({});
      setMsg(reset ? "Back to the default settings, for every coin. Recalculating." : "Saved for every coin. Recalculating.");
      onSaved();
    } catch (e) {
      setMsg((e as Error).message);
    }
  };
  return (
    <div className="card stratset">
      <dl className="stratlv">
        {Object.entries(d.params).map(([k, v]) => (
          <div key={k}>
            <dt>{k}{d.defaults[k] !== v ? <span className="small muted"> (default {show(k, d.defaults[k])})</span> : null}</dt>
            {owner ? (
              <dd><input aria-label={k} inputMode="decimal" placeholder={pctKeys.includes(k) ? String(+(v * 100).toFixed(2)) : String(v)} value={vals[k] ?? ""}
                onChange={(e) => setVals({ ...vals, [k]: e.target.value })} />{pctKeys.includes(k) ? " %" : ""}</dd>
            ) : <dd>{show(k, v)}</dd>}
          </div>
        ))}
      </dl>
      {owner && (
        <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
          <button onClick={() => save(false)} disabled={!Object.values(vals).some((x) => x !== "")}>Save settings</button>
          <button onClick={() => save(true)}>Reset to defaults</button>
          {msg && <span className="small">{msg}</span>}
        </div>
      )}
    </div>
  );
}
