import { useEffect, useRef, useState } from "react";
import { ApiError, apiPost } from "../api";
import { Paywall } from "../components/Billing";
import { price } from "../format";
import { base, day, EquityChart, HonestCheck, money, pc, when, type Stats, type Trade } from "./Strategies";

export type Entry = "cross" | "high" | "dip";
export interface Form { coin: string; tf: "1d" | "4h"; entry: Entry; fast: string; slow: string; look: string; level: string; above: boolean; flip: boolean; tp: string; sl: string; hold: string }
interface Answer { symbol: string; loading?: boolean; stats: Stats; equity: [number, number][]; hold: [number, number][]; trades: Trade[]; open: { entry_time: number; entry_price: number; profit: number } | null }
interface Tried { form: Form; name: string; became: number; holding: number; trades: number }

export const START: Form = { coin: "BTC", tf: "1d", entry: "cross", fast: "20", slow: "50", look: "20", level: "30", above: false, flip: true, tp: "", sl: "10", hold: "" };
const RULES: [Entry, string, string][] = [
  ["cross", "Follow the trend", "Buy when the fast average price goes above the slow one."],
  ["high", "Buy the breakout", "Buy when the price closes above its recent high."],
  ["dip", "Buy the dip", "Buy when a fall is over: RSI comes back up from a low level."]];
const KEY = "fr.stratTest.v1";
const MAX_TRIED = 10;

/** The rule as one plain sentence. */
export function sentence(f: Form): string {
  const c = f.tf === "4h" ? "4-hour candles" : "days";
  const buy = f.entry === "cross" ? `the ${f.fast}-candle average goes above the ${f.slow}-candle average`
    : f.entry === "high" ? `the price closes above the high of the last ${f.look} ${c}` : `RSI comes back above ${f.level}`;
  const sell = [`it falls ${f.sl}%`, f.tp && `it rises ${f.tp}%`, f.entry === "cross" && f.flip && "the trend turns down", f.hold && `${f.hold} ${c} have passed`].filter(Boolean) as string[];
  return `Buy ${f.coin.toUpperCase() || "a coin"} when ${buy}${f.above ? ", only above the 200-candle average" : ""}. Sell when ${sell.length > 1 ? `${sell.slice(0, -1).join(", ")} or ${sell[sell.length - 1]}` : sell[0]}.`;
}

/** The answer in one line, and never kinder than the numbers. */
export function verdict(s: Stats): { tone: "up" | "down" | "warn"; text: string } {
  const me = s.dollar_became ?? 1, hold = s.hold_became ?? 1, r = s.split?.recent;
  if (!s.trades) return { tone: "warn", text: "This rule finished no trades, so there is nothing to judge." };
  if (me < 1) return { tone: "down", text: "This rule lost money." };
  if (me < hold) return { tone: "warn", text: "It made money, but just holding made more." };
  if (r && (r.change ?? 0) < 0) return { tone: "warn", text: "It beat holding over the whole test, but lost money in the last 2 years." };
  if (s.trades < 30) return { tone: "warn", text: `It beat holding, but with only ${s.trades} trades that can easily be luck.` };
  return { tone: "up", text: "It beat holding in this test. Try it on other coins before you believe it." };
}

function load(): { form: Form; tried: Tried[] } {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) || "null");
    if (v?.form) return { form: { ...START, ...v.form }, tried: Array.isArray(v.tried) ? v.tried : [] };
  } catch { /* storage blocked */ }
  return { form: START, tried: [] };
}

/** #/strategies/test: the visitor's own rule on real past prices. */
export default function StrategyTest() {
  const [first] = useState(load);
  const [f, setF] = useState<Form>(first.form);
  const [tried, setTried] = useState<Tried[]>(first.tried);
  const [res, setRes] = useState<{ a: Answer; form: Form } | null>(null);
  const [state, setState] = useState<"" | "busy" | "loading" | "locked">("");
  const [err, setErr] = useState("");
  const run = useRef(0), out = useRef<HTMLDivElement>(null);
  useEffect(() => () => { run.current = -1; }, []);
  useEffect(() => { try { localStorage.setItem(KEY, JSON.stringify({ form: f, tried })); } catch { /* storage blocked */ } }, [f, tried]);
  useEffect(() => { if (res) out.current?.scrollIntoView?.({ behavior: "smooth", block: "start" }); }, [res]);

  const put = (p: Partial<Form>) => { setF((x) => ({ ...x, ...p })); setErr(""); };
  const test = async (form = f) => {
    const id = ++run.current;
    setErr(""); setState("busy");
    try {
      for (let i = 0; i < 40; i++) { // a coin nobody opened yet downloads its history first
        const a = await apiPost<Answer>("/api/strats/test", { ...form, symbol: form.coin });
        if (run.current !== id) return;
        if (!a.loading) {
          setRes({ a, form });
          setState("");
          const name = sentence(form);
          setTried((t) => [{ form, name, became: a.stats.dollar_became ?? 1, holding: a.stats.hold_became ?? 1, trades: a.stats.trades }, ...t.filter((x) => x.name !== name || x.form.tf !== form.tf)].slice(0, MAX_TRIED));
          return;
        }
        setState("loading");
        await new Promise((r) => window.setTimeout(r, 3000));
        if (run.current !== id) return;
      }
      setErr("The price history is taking too long. Try again in a minute."); setState("");
    } catch (e) {
      if (run.current !== id) return;
      if (e instanceof ApiError && e.status === 402) setState("locked");
      else { setErr(e instanceof ApiError ? e.message : "Can't reach the server. Try again in a minute."); setState(""); }
    }
  };
  const num = (k: "fast" | "slow" | "look" | "level" | "tp" | "sl" | "hold", label: string, unit: string, hint = "") => (
    <label className="field"><span>{label}</span>
      <span className="stunit"><input inputMode="decimal" value={f[k]} placeholder={hint} aria-label={label} onChange={(e) => put({ [k]: e.target.value.replace(",", ".").replace(/[^0-9.]/g, "") })} /><em>{unit}</em></span>
    </label>
  );
  const s = res?.a.stats, v = s && verdict(s);

  return (
    <div className="page strategies sttest">
      <p className="small"><a href="#/strategies">All strategies</a></p>
      <div className="pagehead"><div>
        <h1>Test your own strategy</h1>
        <p>Choose when to buy and when to sell. See what it would have done on real past prices. No money is used.</p>
      </div></div>

      <form className="card stform" onSubmit={(e) => { e.preventDefault(); void test(); }}>
        <fieldset>
          <legend>1. Coin</legend>
          <div className="stgrid">
            <label className="field"><span>Coin</span><input value={f.coin} aria-label="Coin" autoCapitalize="characters" maxLength={20} onChange={(e) => { put({ coin: e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, "") }); if (state === "locked") setState(""); }} /></label>
            <div className="field"><span>Candles</span>
              <span className="seg">{([["1d", "Daily"], ["4h", "4-hour"]] as ["1d" | "4h", string][]).map(([k, l]) => <button type="button" key={k} className={f.tf === k ? "on" : ""} aria-pressed={f.tf === k} onClick={() => put({ tf: k })}>{l}</button>)}</span>
            </div>
          </div>
        </fieldset>
        <fieldset>
          <legend>2. When to buy</legend>
          <div className="strules">
            {RULES.map(([k, name, text]) => <button type="button" key={k} className={f.entry === k ? "on" : ""} aria-pressed={f.entry === k} onClick={() => put({ entry: k })}><b>{name}</b><small>{text}</small></button>)}
          </div>
          <div className="stgrid">
            {f.entry === "cross" && <>{num("fast", "Fast average", "candles")}{num("slow", "Slow average", "candles")}</>}
            {f.entry === "high" && num("look", "Recent high of the last", "candles")}
            {f.entry === "dip" && num("level", "RSI comes back above", "of 100")}
          </div>
          <label className="chk"><input type="checkbox" checked={f.above} onChange={(e) => put({ above: e.target.checked })} /> Only buy when the price is above its 200-candle average (a long uptrend)</label>
        </fieldset>
        <fieldset>
          <legend>3. When to sell</legend>
          <div className="stgrid">
            {num("sl", "Stop-loss: sell if it falls", "%")}
            {num("tp", "Profit target: sell if it rises", "%", "none")}
            {num("hold", "Sell after at most", "candles", "no limit")}
          </div>
          {f.entry === "cross" && <label className="chk"><input type="checkbox" checked={f.flip} onChange={(e) => put({ flip: e.target.checked })} /> Also sell when the trend turns down</label>}
        </fieldset>
        <p className="stsay">{sentence(f)}</p>
        <div className="row wrap" style={{ gap: 12 }}>
          <button className="primary stgo" type="submit" disabled={state === "busy" || state === "loading" || !f.coin}>{state === "busy" || state === "loading" ? "Testing…" : "Test it"}</button>
          {state === "loading" && <span className="small muted" role="status">Downloading the price history. The first time can take up to a minute.</span>}
          {err && <span className="small warnline" role="alert">{err}</span>}
        </div>
      </form>
      {state === "locked" && <div style={{ marginTop: 14 }}><Paywall feature="data" title={`Test your strategy on ${f.coin} and every coin`} compact /></div>}

      {res && s && v && (
        <div ref={out} className="stout">
          <section className="card stverdict">
            <h2 className={v.tone === "warn" ? "warntext" : v.tone}>{v.text}</h2>
            <p className="muted small">{sentence(res.form)} Tested on {res.form.tf === "4h" ? "4-hour" : "daily"} candles from {day(s.from)} to {day(s.to)}.</p>
            <div className="stbig">
              <div><span>$100 would have become</span><b className={(s.dollar_became ?? 1) >= 1 ? "up" : "down"}>{money((s.dollar_became ?? 1) * 100)}</b></div>
              <div><span>Just holding {base(res.a.symbol)}</span><b>{money((s.hold_became ?? 1) * 100)}</b></div>
            </div>
          </section>
          <dl className="stratstats">
            <div><dt>Finished trades</dt><dd>{s.trades}</dd></div>
            <div><dt>Trades that made money</dt><dd>{s.win_rate === null ? "none yet" : `${Math.round(s.win_rate * 100)}%`}</dd></div>
            <div><dt>Average win</dt><dd className="up">{s.avg_win == null ? "no wins" : pc(s.avg_win)}</dd></div>
            <div><dt>Average loss</dt><dd className="down">{s.avg_loss == null ? "no losses" : pc(-s.avg_loss)}</dd></div>
            <div><dt>Biggest fall on the way</dt><dd className="down">{pc(s.max_drawdown, 0)}</dd></div>
            <div><dt>Biggest fall when holding</dt><dd className="down">{pc(s.hold_max_drawdown, 0)}</dd></div>
          </dl>
          {res.a.open && <p className="small">One trade is still open: bought at {price(res.a.open.entry_price)} on {when(res.a.open.entry_time, res.form.tf)}, now <b className={res.a.open.profit >= 0 ? "up" : "down"}>{pc(res.a.open.profit)}</b>. It is in the money above, not in the trade count.</p>}
          {s.trades > 0 && <HonestCheck st={s} intro="A rule that worked long ago can stop working. The last 2 years show how it did lately." extra={s.trades < 30 ? [`Only ${s.trades} finished trade${s.trades === 1 ? "" : "s"}. With fewer than about 30, luck decides a lot.`] : []} />}
          <h2 className="sectionh">Your rule and just holding</h2>
          <EquityChart eq={res.a.equity} hold={res.a.hold} coin={base(res.a.symbol)} />
          {res.a.trades.length > 0 && <>
            <h2 className="sectionh">Trades{s.trades > res.a.trades.length ? ` (newest ${res.a.trades.length} of ${s.trades})` : ""}</h2>
            <div className="tablewrap sttrades"><table className="grid">
              <thead><tr><th className="left">Bought</th><th>Price</th><th className="left">Sold</th><th>Price</th><th>Profit</th><th className="left">Why sold</th></tr></thead>
              <tbody>{res.a.trades.map((t) => (
                <tr key={t.entry_time} style={{ cursor: "default" }}><td className="left">{when(t.entry_time, res.form.tf)}</td><td className="num">{price(t.entry_price)}</td><td className="left">{when(t.exit_time, res.form.tf)}</td><td className="num">{price(t.exit_price)}</td>
                  <td className={`num ${t.profit >= 0 ? "up" : "down"}`}>{pc(t.profit, 2)}</td><td className="left">{t.reason}</td></tr>))}</tbody>
            </table></div>
          </>}
        </div>
      )}

      {tried.length > 0 && (
        <section className="card" style={{ marginTop: 18 }}>
          <div className="row between"><h3>Rules you tried</h3><button className="small" onClick={() => setTried([])}>Clear</button></div>
          {tried.length >= 4 && <p className="small muted">The more versions you try, the more likely the best one is only luck. Check your favourite on a coin you have not looked at yet.</p>}
          <ul className="sttried">{tried.map((t) => (
            <li key={t.name + t.form.tf}><button type="button" onClick={() => { setF(t.form); void test(t.form); }}>
              <span>{t.name} <small className="muted">{t.form.tf === "4h" ? "4-hour" : "Daily"}, {t.trades} trades</small></span>
              <span className="num"><b className={t.became >= 1 ? "up" : "down"}>{money(t.became * 100)}</b><small className="muted">holding {money(t.holding * 100)}</small></span>
            </button></li>))}</ul>
        </section>
      )}
      <details className="card sthow"><summary>How the test works</summary>
        <ul>
          <li>The rule is checked when a candle closes. It buys at the start of the next candle, so it never uses the future.</li>
          <li>If one candle touches both your stop-loss and your target, we count the loss.</li>
          <li>If the price jumps past your stop-loss, we use the worse price.</li>
          <li>Every buy and every sell pays a 0.1% fee and 0.05% for a slightly worse price.</li>
          <li>It uses all the money, one trade at a time, with no leverage, and only buys (no shorts).</li>
        </ul>
      </details>
      <p className="small muted disclaimer">For learning, not financial advice. Past results do not promise future profit.</p>
    </div>
  );
}
