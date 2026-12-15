import { useEffect, useState } from "react";
import { ApiError, apiGet, apiPost, type TradeStatus } from "../api";
import { price, usd } from "../format";
import type { Market, SymbolDetail } from "../types";

/** null = loading, "login" = visitor must log in (public mode), otherwise the status. */
export function useTradeStatus(): TradeStatus | null | "login" {
  const [st, setSt] = useState<TradeStatus | null | "login">(null);
  useEffect(() => {
    const load = () =>
      apiGet<TradeStatus>("/api/trade/status")
        .then(setSt)
        .catch((e) => setSt(e instanceof ApiError && e.status === 401 ? "login" : null));
    load();
    window.addEventListener("fr-login", load);
    window.addEventListener("fr-logout", load);
    return () => {
      window.removeEventListener("fr-login", load);
      window.removeEventListener("fr-logout", load);
    };
  }, []);
  return st;
}

export function ModeBanner({ st }: { st: TradeStatus }) {

  return st.mode === "live" ? (
    <div className="modebanner live">LIVE TRADING — REAL MONEY · max {usd(st.max_order_usd)} per order</div>
  ) : (
    <div className="modebanner test">TEST MODE — Binance test network, fake money · max {usd(st.max_order_usd)} per order</div>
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

  if (!st) return null;
  if (st === "login") {
    return (
      <section className="card trade">
        <h3>Trade</h3>
        <div className="muted small">Trading is for the owner only. <a href="#/account">Owner login →</a></div>
      </section>
    );
  }
  if (!st.enabled) {
    return (
      <section className="card trade">
        <h3>Trade</h3>
        <div className="muted small">
          {st.problem ?? "Trading is off."} To turn it on, add your Binance API key and set TRADING_ENABLED=1 on the server
          (see the guide in README → "Binance trading").
        </div>
      </section>
    );
  }

  const usdAmt = Number(amount);
  const px = type === "LIMIT" ? Number(limit) : d?.price ?? 0;
  const coins = px > 0 && usdAmt > 0 ? usdAmt / px : 0;
  const tooBig = usdAmt > st.max_order_usd && !reduce;
  const valid = usdAmt > 0 && (type === "MARKET" || Number(limit) > 0) && !tooBig;

  const send = async () => {
    setBusy(true);
    setMsg(null);
    try {
      const r = await apiPost<{ order: { orderId: number; status: string } }>("/api/trade/order", {
        market, symbol, side, type, usd: usdAmt, price: type === "LIMIT" ? Number(limit) : undefined, reduce_only: reduce, confirm: true,
      });
      setMsg({ ok: true, text: `Order sent ✓ (#${r.order.orderId}, ${r.order.status})` });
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
        <span className={`pill ${st.mode === "live" ? "livepill" : ""}`}>{st.mode === "live" ? "LIVE" : "TEST"}</span>
      </div>
      <div className="seg full">
        <button className={side === "BUY" ? "on buyon" : ""} onClick={() => { setSide("BUY"); setReview(false); }}>Buy</button>
        <button className={side === "SELL" ? "on sellon" : ""} onClick={() => { setSide("SELL"); setReview(false); }}>Sell</button>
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
      {!review ? (
        <button className={`primary ${side === "SELL" ? "sellbtn" : "buybtn"}`} disabled={!valid || busy} onClick={() => setReview(true)}>
          Review {side === "BUY" ? "buy" : "sell"}
        </button>
      ) : (
        <div className="confirmbox">
          <div>
            <b className={side === "BUY" ? "up" : "down"}>{side}</b> {type.toLowerCase()} {usd(usdAmt)} of {base}
            {type === "LIMIT" ? ` at ${price(Number(limit))}` : " at market price"} · {market === "spot" ? "Spot" : "Futures"}
          </div>
          <div className="small muted">{st.mode === "live" ? "This uses REAL money." : "Test network - fake money."}</div>
          <div className="row">
            <button onClick={() => setReview(false)} disabled={busy}>Back</button>
            <button className={`primary ${side === "SELL" ? "sellbtn" : "buybtn"}`} onClick={send} disabled={busy}>
              {busy ? "Sending…" : `Confirm ${side.toLowerCase()}`}
            </button>
          </div>
        </div>
      )}
      {msg && <div className={`small ${msg.ok ? "up" : "down"}`}>{msg.text}</div>}
      <a className="small" href="#/account">Balances, positions & open orders →</a>
    </section>
  );
}
