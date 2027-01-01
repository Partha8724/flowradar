import { useEffect, useState } from "react";
import { ApiError, apiGet, apiPost, getTradeMode, realTradingOff, setTradeMode, type AccountKind, type TradeStatus } from "../api";
import { price, usd, word } from "../format";
import type { Market, SymbolDetail } from "../types";

/** null = loading, "login" = visitor must log in (public mode), otherwise the status. */
export function useTradeStatus(): TradeStatus | null | "login" {
  const [st, setSt] = useState<TradeStatus | null | "login">(null);
  useEffect(() => {
    const load = () =>
      apiGet<TradeStatus & { login?: boolean }>("/api/trade/status")
        .then((j) => setSt(j.login ? "login" : j))
        .catch((e) => setSt(e instanceof ApiError && e.status === 401 ? "login" : null));
    load();
    window.addEventListener("fr-license", load);
    window.addEventListener("fr-login", load);
    window.addEventListener("fr-logout", load);
    return () => {
      window.removeEventListener("fr-license", load);
      window.removeEventListener("fr-login", load);
      window.removeEventListener("fr-logout", load);
    };
  }, []);
  useEffect(() => {
    if (!st || st === "login" || !st.paid_live_until) return;
    const expires = st.paid_live_until * 1000;
    const timer = setInterval(() => {
      if (Date.now() >= expires) setSt(prev => prev === st ? {...st,paid_live_until:0} : prev);
    }, 1000);
    return () => clearInterval(timer);
  },[st]);
  return st;
}

export function ModeBanner({ st }: { st: TradeStatus }) {
  if (st.mode === "live" && st.account?.kind === "live") {
    return <div className="modebanner live">Real money in your Binance account, max {usd(st.max_order_usd)} per order, every order needs your PIN</div>;
  }

  return st.mode === "live" ? (
    <div className="modebanner live">Live trading with real money, max {usd(st.max_order_usd)} per order</div>
  ) : (
    <div className="modebanner test">Demo: Binance demo account, fake money, max {usd(st.max_order_usd)} per order</div>
  );
}

/** Demo / Real switch (shared with the Trade page). Demo is always selected first; Real is greyed out while the server has it off. */
export function MoneySwitch({ long = false }: { long?: boolean }) {
  const [m, setM] = useState<AccountKind>(getTradeMode());
  const [off, setOff] = useState<boolean | null>(null);
  useEffect(() => {
    const on = () => setM(getTradeMode());
    window.addEventListener("fr-account", on);
    realTradingOff().then((x) => {
      setOff(x);
      if (x && getTradeMode() === "live") setTradeMode("demo");
    });
    return () => window.removeEventListener("fr-account", on);
  }, []);
  return (
    <div className="moneywrap">
      <div className={`seg moneyseg ${long ? "" : "small"}`}>
        <button className={m === "demo" ? "on" : ""} aria-pressed={m === "demo"} onClick={() => setTradeMode("demo")}>{long ? "Demo money" : "Demo"}</button>
        <button className={m === "live" ? "on liveon" : ""} aria-pressed={m === "live"} disabled={off !== false} title={off ? "Real-money trading is off" : undefined}
          onClick={() => setTradeMode("live")}>{long ? "Real money" : "Real"}</button>
      </div>
      {off && <span className="small muted">Real-money trading is off</span>}
    </div>
  );
}

/** Buy / sell box on the coin page. Every order needs a second "Confirm" click. */
export default function TradePanel({ market, symbol, base, d }: { market: Market; symbol: string; base: string; d: SymbolDetail | null }) {
  const st = useTradeStatus();
  const [side, setSide] = useState<"BUY" | "SELL">("BUY");
  const [type, setType] = useState<"MARKET" | "LIMIT">("MARKET");
  const [amount, setAmount] = useState("");
  const [limit, setLimit] = useState("");
  const [reduce, setReduce] = useState(false);
  const [review, setReview] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [pin, setPin] = useState("");

  if (!st) return null;
  if (st === "login" || !st.enabled) {
    const real = getTradeMode() === "live";
    return (
      <section className="card trade">
        <div className="row between"><h3>Trade</h3><MoneySwitch /></div>
        <div className="muted small">
          {real ? "Connect your real Binance account to trade real money here." : "Connect your Binance demo account to buy and sell here (fake money, no password)."}
        </div>
        <a className="primary linkbtn" href="#/account">{real ? "Connect real account" : "Connect Binance"}</a>
      </section>
    );
  }
  const live = st.mode === "live";
  const locked = live && (st.paid_live_until ?? 0) * 1000 <= Date.now() && !(market === "futures" && reduce);
  const pinNeeded = live && st.account?.kind === "live";


  const usdAmt = Number(amount);
  const px = type === "LIMIT" ? Number(limit) : d?.price ?? 0;
  const coins = px > 0 && usdAmt > 0 ? usdAmt / px : 0;
  const tooBig = usdAmt > st.max_order_usd && !reduce;
  const valid = !locked && usdAmt > 0 && (type === "MARKET" || Number(limit) > 0) && !tooBig;

  const send = async () => {
    setBusy(true);
    setMsg(null);
    try {
      const r = await apiPost<{ order: { orderId: number; status: string } }>("/api/trade/order", {
        market, symbol, side, type, usd: usdAmt, price: type === "LIMIT" ? Number(limit) : undefined, reduce_only: reduce, confirm: true,
        pin: pinNeeded ? pin : undefined,
      });
      setPin("");
      setMsg({ ok: true, text: `Order sent (#${r.order.orderId}, ${r.order.status})` });
      setAmount("");
    } catch (e) {
      setMsg({ ok: false, text: String((e as Error).message) });
    } finally {
      setBusy(false);
      setReview(false);
    }
  };

  return (
    <section className="card trade">
      <div className="row between">
        <h3>Trade {base}</h3>
        <MoneySwitch />
      </div>
      <div className="seg full sidePicker" role="group" aria-label="Order side">
        <button aria-pressed={side === "BUY"} data-side="BUY" className={side === "BUY" ? "on buyon" : ""} onClick={() => { setSide("BUY"); setReview(false); }}>Buy</button>
        <button aria-pressed={side === "SELL"} data-side="SELL" className={side === "SELL" ? "on sellon" : ""} onClick={() => { setSide("SELL"); setReview(false); }}>Sell</button>
      </div>
      <div className="seg full small">
        <button className={type === "MARKET" ? "on" : ""} onClick={() => setType("MARKET")}>Market</button>
        <button className={type === "LIMIT" ? "on" : ""} onClick={() => { setType("LIMIT"); if (!limit && d?.price) setLimit(String(d.price)); }}>Limit</button>
      </div>
      {type === "LIMIT" && (
        <label className="tfield">
          <span>Price</span>
          <input inputMode="decimal" value={limit} onChange={(e) => { setLimit(e.target.value); setReview(false); }} />
        </label>
      )}
      <label className="tfield">
        <span>Amount (USDT)</span>
        <input inputMode="decimal" placeholder={`max ${st.max_order_usd}`} value={amount} onChange={(e) => { setAmount(e.target.value); setReview(false); }} />
      </label>
      <div className="quick">
        {[10, 25, 50, 100].filter((v) => v <= st.max_order_usd).map((v) => (
          <button key={v} className="small" onClick={() => { setAmount(String(v)); setReview(false); }}>${v}</button>
        ))}
      </div>
      {market === "futures" && (
        <label className="chk small"><input type="checkbox" checked={reduce} onChange={(e) => setReduce(e.target.checked)} /> Reduce only (only closes a position)</label>
      )}
      <div className="muted small">≈ {coins ? coins.toLocaleString("en-US", { maximumFractionDigits: 6 }) : "0"} {base} at {price(px)}</div>
      {tooBig && <div className="down small">Above your max order size ({usd(st.max_order_usd)}).</div>}
      {locked && <p role="status">New real orders need an active <a href="#/pricing">Lite or Pro subscription</a>. Demo trading remains available. Futures positions can still be reduced or closed.</p>}
      {!review || locked ? (
        <button className={`primary ${side === "SELL" ? "sellbtn" : "buybtn"}`} disabled={!valid || busy} onClick={() => setReview(true)}>
          Review {side === "BUY" ? "buy" : "sell"}
        </button>
      ) : (
        <div className="confirmbox">
          <div>
            <b className={side === "BUY" ? "up" : "down"}>{word(side)}</b> {type.toLowerCase()} {usd(usdAmt)} of {base}
            {type === "LIMIT" ? ` at ${price(Number(limit))}` : " at market price"}, {market === "spot" ? "Spot" : "Futures"}
          </div>
          <div className={`small ${live ? "down" : "muted"}`}>{live ? "This uses REAL money from your Binance account." : "Demo account - fake money."}</div>
          {pinNeeded && (
            <label className="tfield"><span>Your PIN</span>
              <input type="password" inputMode="numeric" autoComplete="off" value={pin} onChange={(e) => setPin(e.target.value.replace(/\D/g, ""))} />
            </label>
          )}
          <div className="row">
            <button onClick={() => setReview(false)} disabled={busy}>Back</button>
            <button className={`primary ${side === "SELL" ? "sellbtn" : "buybtn"}`} onClick={send} disabled={busy || (pinNeeded && pin.length < 6)}>
              {busy ? "Sending…" : `Confirm ${side.toLowerCase()}`}
            </button>
          </div>
        </div>
      )}
      {msg && <div className={`small ${msg.ok ? "up" : "down"}`}>{msg.text}</div>}
      <a className="small" href="#/account">Balances, positions and open orders</a>
    </section>
  );
}
