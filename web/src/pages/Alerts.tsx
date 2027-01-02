import { useState } from "react";
import { addRule, base, cannotAdd, clearLog, deleteRule, describe, DIR_LABEL, KIND_LABEL, normSymbol, ruleLimit, runnable, updateRule, useAlertRules,
  type AlertRule, type Dir, type RuleKind } from "../alertRules";
import { updateSettings, useAlertSettings } from "../alerts";
import { TrialOrPro, useAccess, useBilling } from "../components/Billing";
import { SoundSettings } from "../components/AlertCenter";
import AlertReview, { Review } from "../components/AlertReview";
import TelegramCard from "../components/TelegramCard";
import { price, time } from "../format";
import { inApp } from "../native";
import { useTelegram } from "../telegram";

const KINDS: RuleKind[] = ["above", "below", "move", "whale", "liq", "flow"];
const QUICK = ["BTC", "ETH", "SOL", "XRP", "BNB", "DOGE"];
const DEFAULT_VALUE: Record<RuleKind, string> = { above: "", below: "", move: "2", whale: "1000000", liq: "500000", flow: "" };
const UNIT: Record<RuleKind, string> = { above: "Price (USDT)", below: "Price (USDT)", move: "Move (%)", whale: "Size (USD)", liq: "Size (USD)", flow: "" };

/** Alert rules: price, % moves, whale trades, liquidations and heavy order flow, on any coin (plan limits apply). */
export default function Alerts() {
  const { rules, log, feed, error } = useAlertRules();
  const settings = useAlertSettings();
  const tg = useTelegram();
  const billing = useBilling();
  const access = useAccess();
  const tier = billing && !billing.enabled ? "owner" : access?.tier ?? "free";
  const paid = tier !== "free";
  const freeCoins = billing?.free_coins?.length ? billing.free_coins : ["BTCUSDT", "ETHUSDT"];
  const limit = ruleLimit(tier);
  const running = new Set(runnable(rules, tier, freeCoins, paid).map((r) => r.id));
  const onCount = rules.filter((r) => r.on).length;

  const [coin, setCoin] = useState(() => location.hash.split("/")[2]?.replace(/USDT$/, "").toUpperCase().match(/^[A-Z0-9]{1,18}$/)?.[0] ?? "BTC");
  const [kind, setKind] = useState<RuleKind>("above");
  const [value, setValue] = useState("");
  const [dir, setDir] = useState<Dir>("any");
  const [extra, setExtra] = useState({spike:"",share:"",whales:""});
  const [pressure,setPressure]=useState<"buy"|"sell">("buy");
  const [repeat, setRepeat] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  const sym = normSymbol(coin);
  const now = sym ? feed?.coins[sym]?.price ?? null : null;
  const pickKind = (k: RuleKind) => {
    setKind(k);
    setValue(DEFAULT_VALUE[k]);
    setDir("any");
    setMsg(null);
  };

  const add = () => {
    const why = cannotAdd(rules, tier, sym, freeCoins, paid);
    if (why) return setMsg(why);
    const v = kind === "flow" ? 0 : Number(value.replace(/[, $%]/g, ""));
    if (kind !== "flow" && !(v > 0)) return setMsg(`Type a ${UNIT[kind].toLowerCase()} above zero.`);
    if (kind === "move" && v > 50) return setMsg("Pick a move of 50% or less.");
    const enabled=Object.entries(extra).filter(([,v])=>v!=="");
    if (enabled.some(([k,v])=>!(Number(v)>0 && Number(v)<=(k==="share"?100:1e12)))) return setMsg("Use positive thresholds and a share up to 100%.");
    const confirm=Object.fromEntries(enabled.map(([k,v])=>[k,Number(v)]));
    addRule({ ...(enabled.length?{confirm,pressure}:{}), kind, symbol: sym!, value: v, dir: kind === "above" || kind === "below" ? "any" : dir, repeat });
    const already = now && ((kind === "above" && now >= v) || (kind === "below" && now <= v));
    setMsg(already ? `Added. ${base(sym!)} is already ${kind} ${price(v)}, so it fires the next time price crosses that level.` : "Added. It's on now.");
  };

  return (
    <div className="page alertspage">
      <div className="pagehead">
        <div>
          <h1>Alerts</h1>
          <p>Price levels, fast moves, whale trades, liquidations and heavy buying or selling, on the coins you pick.</p>
        </div>
      </div>

      <div className="card alerthow">
        <b>How they reach you.</b> FlowRadar checks your alerts every few seconds while it is open {inApp() ? "in the app" : "in a browser tab or the app"}.
        When an alert fires you get a pop-up{inApp() ? " and a buzz" : ""}, a sound that rings three times, and a {inApp() ? "" : "desktop "}notification if you turn it on below.{" "}
        {tg?.linked ? "When it is closed, our server checks them and tells you on Telegram. Your alerts are saved in your account."
          : <>If FlowRadar is closed, nothing checks your alerts{tg?.ready ? " unless you connect Telegram" : ""}. Your alerts are saved in this {inApp() ? "app" : "browser"} only.</>}
      </div>
      <TelegramCard />
      {paid && access?.id && <AlertReview key={access.id} />}

      <section className="card alertform">
        <div className="row between wrap">
          <h3>New alert</h3>
          <span className={`small ${onCount >= limit ? "warnline" : "muted"}`}>
            {onCount} of {limit} on · {tier === "free" ? `Free: 1 alert on ${freeCoins.map(base).join(" or ")}` : tier === "lite" ? "Lite: 5 alerts, any coin" : "20 alerts, any coin"}
          </span>
        </div>
        <div className="alertgrid">
          <label className="field">
            <span>Coin</span>
            <input value={coin} onChange={(e) => { setCoin(e.target.value); setMsg(null); }} placeholder="e.g. BTC" aria-label="Coin" />
            <span className="quick">
              {QUICK.map((q) => <button key={q} type="button" className={`small ${base(sym ?? "") === q ? "on" : ""}`} onClick={() => setCoin(q)}>{q}</button>)}
            </span>
          </label>
          <label className="field">
            <span>When</span>
            <select value={kind} onChange={(e) => pickKind(e.target.value as RuleKind)} aria-label="Alert type">
              {KINDS.map((k) => <option key={k} value={k}>{KIND_LABEL[k]}</option>)}
            </select>
          </label>
          {kind !== "flow" && (
            <label className="field">
              <span>{UNIT[kind]}{(kind === "above" || kind === "below") && now ? <em className="muted">, now {price(now)}</em> : null}</span>
              <input inputMode="decimal" value={value} onChange={(e) => setValue(e.target.value)} placeholder={kind === "above" || kind === "below" ? (now ? price(now) : "e.g. 100000") : ""} aria-label={UNIT[kind]} />
            </label>
          )}
          {kind !== "above" && kind !== "below" && (
            <label className="field">
              <span>Direction</span>
              <select value={dir} onChange={(e) => setDir(e.target.value as Dir)} aria-label="Direction">
                {(["any", "up", "down"] as Dir[]).map((d) => <option key={d} value={d}>{DIR_LABEL[kind][d]}</option>)}
              </select>
            </label>
          )}
        </div>
        <details style={{marginTop:12}}>
          <summary>Require additional confirmations · {Object.values(extra).filter(Boolean).length} selected</summary>
          <p className="muted small">All filled conditions must match when the trigger occurs. Uses the last five minutes of futures data, or spot when futures are unavailable. Missing or stale flow blocks the alert.</p>
          <div className="row wrap" style={{gap:10}}>
            <select aria-label="Pressure side" value={pressure} onChange={e=>setPressure(e.target.value as "buy"|"sell")}><option value="buy">Buy share</option><option value="sell">Sell share</option></select>
            {(["share","spike","whales"] as const).map(k=><label className="field" key={k}>
              <span>{k==="share"?"Minimum share (%)":k==="spike"?"Volume multiple":"Total large trades (USD)"}</span>
              <input type="number" step="any" min={0} placeholder="Optional" value={extra[k]} onChange={e=>setExtra({...extra,[k]:e.target.value})}/>
            </label>)}
          </div>
        </details>
        <div className="row wrap" style={{ gap: 14, marginTop: 10 }}>
          <label className="chk small"><input type="checkbox" checked={repeat} onChange={(e) => setRepeat(e.target.checked)} /> Keep it on after it fires</label>
          <button className="primary" style={{ width: "auto" }} onClick={add}>Add alert</button>
          {msg && <span className="small">{msg}</span>}
          {msg && onCount >= limit && limit < 20 && <TrialOrPro small />}
        </div>
        {kind === "liq" && <p className="muted small">Liquidations come from Binance's and OKX's public feeds. Both exchanges send a sample (at most about one per coin per second), so small ones can be missed.</p>}
        {kind === "flow" && <p className="muted small">Fires when the last 5 minutes of trades turn strongly one-sided (the HEAVY BUY / HEAVY SELL tag on the scanner). At most once every 15 minutes per alert.</p>}
      </section>

      <section className="card">
        <div className="row between"><h3>Your alerts</h3>{error && <span className="small warnline">{error}</span>}</div>
        {rules.length === 0 ? <p className="muted">No alerts yet. Add one above.</p> : (
          <ul className="rulelist">
            {rules.map((r) => <RuleRow key={r.id} r={r} running={running.has(r.id)} paidCoin={paid || freeCoins.includes(r.symbol)} full={onCount >= limit} onFull={() => setMsg(cannotAdd(rules, tier, r.symbol, freeCoins, paid))} />)}
          </ul>
        )}
      </section>

      <section className="card">
        <h3>How to tell you</h3>
        <label className="chk"><input type="checkbox" checked={settings.sound} onChange={(e) => updateSettings({ sound: e.target.checked })} /> Sound for market pop-ups (whales, big orders)</label>
        <SoundSettings />
        {!inApp() && <label className="chk"><input type="checkbox" checked={settings.desktop} onChange={(e) => updateSettings({ desktop: e.target.checked })} /> Notification when this tab is in the background</label>}
        <p className="muted small">Whale trades, big orders and big-trader moves on every coin are under the bell at the top ({paid ? "on" : "Lite and Pro"}).</p>
      </section>

      <section className="card">
        <div className="row between"><h3>Fired</h3>{log.length > 0 && <button className="small" onClick={clearLog}>Clear</button>}</div>
        {log.length === 0 ? <p className="muted">Nothing has fired yet.</p> : (
          <ul className="firedlist">
            {log.map((f) => (
              <li key={f.id} className={`fired ${f.kind}`}>
                <a href={f.href}><b>{f.title}</b> <span className="muted small">{time(f.time)}</span><br /><span className="small">{f.body}</span></a>
                {paid && <Review href={f.href} time={f.time}/>}
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

function RuleRow({ r, running, paidCoin, full, onFull }: { r: AlertRule; running: boolean; paidCoin: boolean; full: boolean; onFull: () => void }) {
  const status = !r.on ? (r.fired ? `Fired ${time(r.fired)}, now off` : "Off")
    : !paidCoin ? "Paused: this coin needs Lite or Pro"
    : !running ? "Paused: over your plan's limit"
    : r.fired ? `On, last fired ${time(r.fired)}` : "On, waiting";
  return (
    <li className={`rulerow ${r.on && running ? "live" : ""}`}>
      <span className="ruletext"><b>{describe(r)}</b><small className="muted">{status}{r.repeat ? " · repeats" : ""}</small></span>
      <span className="row" style={{ gap: 6 }}>
        <label className="chk small"><input type="checkbox" checked={r.on} onChange={(e) => (e.target.checked && full ? onFull() : updateRule(r.id, { on: e.target.checked }))} aria-label={`Turn ${describe(r)} ${r.on ? "off" : "on"}`} /> On</label>
        <button className="small" onClick={() => deleteRule(r.id)} aria-label={`Delete ${describe(r)}`}>Delete</button>
      </span>
    </li>
  );
}

