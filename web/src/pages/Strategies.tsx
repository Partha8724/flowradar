import { useEffect, useRef, useState } from "react";
import type { IChartApi } from "lightweight-charts";
import { apiGet, apiPost } from "../api";
import { useAccess } from "../components/Billing";
import { price } from "../format";
import { tok } from "../theme";

interface Stats { trades: number; win_rate: number | null; dollar_became: number | null; max_drawdown: number; profit_factor: number | null;
  hold_became: number | null; hold_max_drawdown: number; from: number | null; to: number | null }
interface Signal { time: number; kind: "BUY" | "SELL"; reason: string; price: number }
interface Status { in_trade: boolean; last_close: number | null; last_time: number | null; entry_time?: number; entry_price?: number; profit?: number;
  take_profit?: number; stop_loss?: number; locked?: boolean; lock_pct?: number; stop_level?: number; channel_exit?: number | null; latest_signal: Signal | null }
interface Strat { key: string; name: string; group: string; tf: "1d" | "4h"; type: string; type_name: string; params: Record<string, number>; stats: Stats | null; status: Status | null }
interface View { symbol: string; error: string; updated: number; data: Record<string, { candles: number; from: number | null; to: number | null }>; strategies: Strat[] }
interface Trade { entry_time: number; entry_price: number; exit_time: number; exit_price: number; profit: number; reason: string }
interface Detail extends Strat { ranges: Record<string, [number, number]>; defaults: Record<string, number>; equity: [number, number][]; hold: [number, number][]; trades: Trade[]; error: string }

const GROUPS = ["High win rate", "Balanced", "Big profit"];
const DISCLAIMER = "Backtest results, not financial advice. Past results do not guarantee future profit.";
const day = (ms?: number | null) => (ms ? new Date(ms).toISOString().slice(0, 10) : "—");
const when = (ms: number, tf: string) => (tf === "4h" ? new Date(ms).toISOString().slice(0, 16).replace("T", " ") + " UTC" : day(ms));
const pc = (x: number | null | undefined, d = 1) => (x === null || x === undefined ? "—" : `${x > 0 ? "+" : ""}${(x * 100).toFixed(d)}%`);
const money = (x: number | null | undefined) => (x === null || x === undefined ? "—" : `$${x >= 100 ? x.toFixed(0) : x.toFixed(2)}`);
const tfName = (tf: string) => (tf === "4h" ? "4-hour candles" : "daily candles");

function StatusText({ s, tf }: { s: Status | null; tf: string }) {
  if (!s) return <span className="muted">Waiting for data</span>;
  if (!s.in_trade) return <span className="muted">Flat (in cash)</span>;
  return <span><b className="up">In trade</b> since {when(s.entry_time as number, tf)} at {price(s.entry_price as number)}, <b className={(s.profit ?? 0) >= 0 ? "up" : "down"}>{pc(s.profit)}</b></span>;
}

function SignalText({ sig, tf }: { sig: Signal | null; tf: string }) {
  if (!sig) return <span className="muted">No signal yet</span>;
  return <span><b className={sig.kind === "BUY" ? "up" : "down"}>{sig.kind === "BUY" ? "Buy" : sig.reason}</b> at {price(sig.price)}, {when(sig.time, tf)}</span>;
}

/** #/strategies: all 10 side by side. #/strategies/<key>: one strategy. */
export default function Strategies({ id }: { id?: string }) {
  return id ? <StrategyPage id={id} /> : <Compare />;
}

function Compare() {
  const [v, setV] = useState<View | null | "error">(null);
  useEffect(() => {
    const load = () => apiGet<View>("/api/btc").then(setV).catch(() => setV((x) => (x && x !== "error" ? x : "error")));
    load();
    const iv = window.setInterval(load, 60_000);
    return () => window.clearInterval(iv);
  }, []);
  const d = v && v !== "error" ? v : null;
  const hold = d?.strategies.find((s) => s.tf === "1d" && s.stats)?.stats;
  return (
    <div className="page strategies">
      <div className="pagehead">
        <div>
          <h1>BTC strategies</h1>
          <p>Ten rule-based Bitcoin strategies, long only, on closed {d ? "daily and 4-hour" : ""} candles, with their live status and full backtest.</p>
        </div>
      </div>
      {v === "error" && <p className="muted">Could not load the strategies. Try again in a minute.</p>}
      {d?.error && <p className="small warnline">{d.error}</p>}
      {d && (
        <p className="small muted">BTCUSDT from Binance. Daily: {d.data["1d"].candles} candles from {day(d.data["1d"].from)}; 4-hour: {d.data["4h"].candles} candles. Costs in every backtest: 0.1% fee + 0.05% slippage on each buy and sell.</p>
      )}
      <div className="tablewrap">
        <table className="grid stratgrid">
          <thead><tr><th className="left">Strategy</th><th>Win rate</th><th>Trades</th><th>$1 became</th><th>Max drawdown</th><th>Profit factor</th><th className="left">Now</th><th className="left">Latest signal</th></tr></thead>
          <tbody>
            {!d && Array.from({ length: 10 }, (_, i) => <tr key={i}><td colSpan={8}><div className="skel" style={{ height: 20 }} /></td></tr>)}
            {d && GROUPS.map((g) => [
              <tr key={g} className="grouprow"><td colSpan={8} className="left"><b>{g}</b></td></tr>,
              ...d.strategies.filter((s) => s.group === g).map((s) => (
                <tr key={s.key} onClick={() => (location.hash = `#/strategies/${s.key}`)}>
                  <td className="left"><a href={`#/strategies/${s.key}`}><b>{s.name}</b></a><span className="muted small"> {s.tf === "4h" ? "4H" : "1D"}</span></td>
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
                <td className="left"><b>Buy and hold BTC</b><span className="muted small"> same period</span></td>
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

function StrategyPage({ id }: { id: string }) {
  const [d, setD] = useState<Detail | null | "error">(null);
  const owner = useAccess()?.tier === "owner";
  const load = () => apiGet<Detail>(`/api/btc/${id}`).then(setD).catch(() => setD("error"));
  useEffect(() => {
    load();
    const iv = window.setInterval(load, 60_000);
    return () => window.clearInterval(iv);
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (d === "error") return <div className="page"><p className="muted">This strategy could not load. <a href="#/strategies">All strategies</a></p></div>;
  if (!d) return <div className="page"><div className="skel" style={{ height: 420 }} /></div>;
  const s = d.status, st = d.stats;
  return (
    <div className="page strategies">
      <p className="small"><a href="#/strategies">All BTC strategies</a></p>
      <div className="pagehead">
        <div>
          <h1>{d.name}</h1>
          <p><span className="badge">{d.group}</span> {tfName(d.tf)}, {d.type_name}</p>
        </div>
      </div>
      {d.error && <p className="small warnline">{d.error}</p>}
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
        </dl>
      )}
      {st && <p className="small muted">Backtest from {day(st.from)} to {day(st.to)}, with 0.1% fee + 0.05% slippage on every buy and sell.</p>}

      <h2 className="sectionh">Equity: strategy vs buy and hold</h2>
      <EquityChart eq={d.equity} hold={d.hold} />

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

function EquityChart({ eq, hold }: { eq: [number, number][]; hold: [number, number][] }) {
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
  return <div className="card eqchart"><div ref={box} className="eqplot" /><p className="small muted">$1 at the start, log scale. Green: this strategy. Grey: buy and hold BTC.</p></div>;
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
      await apiPost(`/api/btc/${d.key}/params`, reset ? { reset: true } : { params });
      setVals({});
      setMsg(reset ? "Back to the default settings. Backtest recalculated." : "Saved. Backtest recalculated.");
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
