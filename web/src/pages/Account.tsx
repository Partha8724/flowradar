import { useCallback, useEffect, useState } from "react";
import { apiGet, apiPost } from "../api";
import { ModeBanner, MoneySwitch, useTradeStatus } from "../components/TradePanel";
import ConnectBinance from "../components/ConnectBinance";
import ConnectReal from "../components/ConnectReal";
import Journal from "../components/Journal";
import LossGuard from "../components/LossGuard";
import { getTradeMode, type AccountKind } from "../api";
import { price, qty, time, usd, word } from "../format";
import type { Market } from "../types";

interface SpotAcc { balances: { asset: string; free: number; locked: number; usd: number | null }[]; total_usd: number }
interface FutAcc {
  wallet: number; available: number; unrealized: number;
  positions: { symbol: string; side: "LONG" | "SHORT"; qty: number; entry: number; mark: number; pnl: number; notional: number; leverage: number | null; liq: number | null }[];
}
interface Order { orderId: number; symbol: string; side: string; type: string; price: number; qty: number; filled: number; time: number }

export default function Account() {
  const st = useTradeStatus();
  const [closePin,setClosePin] = useState("");
  const requiresPin = !!st && st !== "login" && st.mode === "live" && st.account?.kind === "live";
  const [mode, setModeState] = useState<AccountKind>(getTradeMode());
  useEffect(() => {
    const on = () => { setModeState(getTradeMode()); setClosePin(""); };
    window.addEventListener("fr-account", on);
    return () => window.removeEventListener("fr-account", on);
  }, []);
  const switcher = <MoneySwitch long />;
  const [spot, setSpot] = useState<SpotAcc | null>(null);
  const [fut, setFut] = useState<FutAcc | null>(null);
  const [orders, setOrders] = useState<Record<Market, Order[]>>({ spot: [], futures: [] });
  const [err, setErr] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    const e: Record<string, string> = {};
    await Promise.all([
      apiGet<SpotAcc>("/api/trade/account?market=spot").then(setSpot).catch((x) => (e.spot = x.message)),
      apiGet<FutAcc>("/api/trade/account?market=futures").then(setFut).catch((x) => (e.futures = x.message)),
      apiGet<{ orders: Order[] }>("/api/trade/orders?market=spot").then((r) => setOrders((o) => ({ ...o, spot: r.orders }))).catch(() => undefined),
      apiGet<{ orders: Order[] }>("/api/trade/orders?market=futures").then((r) => setOrders((o) => ({ ...o, futures: r.orders }))).catch(() => undefined),
    ]);
    setErr(e);
  }, []);

  const enabled = !!st && st !== "login" && st.enabled;
  useEffect(() => {
    if (!enabled) return;
    load();
    const iv = setInterval(load, 5000);
    return () => clearInterval(iv);
  }, [enabled, load]);

  const act = async (path: string, body: unknown, ok: string) => {
    setMsg(null);
    try {
      await apiPost(path, body);
      setMsg(ok);
      load();
    } catch (e) {
      setMsg(String((e as Error).message));
    }
  };

  if (!st) return <div className="page"><div className="skel" style={{ height: 48, marginBottom: 14 }} /><div className="skel" style={{ height: 260, borderRadius: 20 }} /></div>;
  if (mode === "live" && (st === "login" || !st.enabled || st.mode !== "live")) {
    return (
      <div className="page">
        <div className="pagehead">
          <div>
            <h1>Trade</h1>
            <p>{st === "login" || !st.enabled
              ? "Real money is only for the owner of this site. You can trade with Binance demo money for free."
              : "Trade with the money in your real Binance account. Every order needs Confirm + your PIN."}</p>
          </div>
          {switcher}
        </div>
        <ConnectReal />
      </div>
    );
  }
  if (st === "login" || !st.enabled) {
    return (
      <div className="page">
        <div className="pagehead">
          <div>
            <h1>Trade</h1>
            <p>Trade with your Binance demo account. No Binance password needed.</p>
          </div>
          {switcher}
        </div>
        <ConnectBinance />
        {st !== "login" && (
          <details className="card ownerbox">
            <summary>Server owner: use the keys from the server's .env instead</summary>
            <OwnerGuide problem={st.problem} />
          </details>
        )}
      </div>
    );
  }
  return (
    <div className="page">
      <div className="pagehead">
        <div>
          <h1>Trade</h1>
          <p>Balances, orders and positions. Every order asks you to confirm.</p>
        </div>
        {switcher}
      </div>
      {mode === "live" ? <ConnectReal /> : <ConnectBinance compact />}
      <ModeBanner st={st} />
      {st.mode==="live" && (st.paid_live_until??0)*1000 <= Date.now() && <p>New real orders require <a href="#/pricing">Lite or Pro</a>. You can still cancel orders and close futures positions. Manage existing spot holdings directly on Binance.</p>}
      <div className="muted small" style={{ margin: "8px 0 12px" }}>Orders today: {st.orders_today} / {st.max_orders_per_day}, max leverage {st.max_leverage}x, updates every 5s</div>
      {msg && <div className="card small" style={{ marginBottom: 12 }}>{msg}</div>}
      {st.enabled && <LossGuard key={mode} />}
      <div className="cards2">
        <section className="card">
          <h3>Spot balances {spot && <span className="muted small">≈ {usd(spot.total_usd)}</span>}</h3>
          {err.spot ? <div className="down small">{err.spot}</div> : !spot ? <div className="muted small">Loading…</div> : spot.balances.length === 0 ? <div className="muted small">No balances.</div> : (
            <table className="grid mini"><tbody>
              {spot.balances.map((b) => (
                <tr key={b.asset}><td className="left"><b>{b.asset}</b></td><td className="num">{qty(b.free + b.locked)}</td><td className="num muted">{b.locked ? `${qty(b.locked)} in orders` : ""}</td><td className="num">{b.usd !== null ? usd(b.usd) : "—"}</td></tr>
              ))}
            </tbody></table>
          )}
        </section>
        <section className="card">
          <h3>Futures</h3>
          {err.futures ? <div className="down small">{err.futures}</div> : !fut ? <div className="muted small">Loading…</div> : (
            <>
              <div className="small">Wallet <b>{usd(fut.wallet)}</b>, Available <b>{usd(fut.available)}</b>, Open P&L <b className={fut.unrealized >= 0 ? "up" : "down"}>{usd(fut.unrealized, true)}</b></div>
              {requiresPin && fut.positions.length>0 && <label className="tfield">PIN for closing a real position<input type="password" autoComplete="off" inputMode="numeric" value={closePin} onChange={e=>setClosePin(e.target.value.replace(/\D/g,""))}/></label>}
              {fut.positions.length === 0 ? <div className="muted small" style={{ marginTop: 8 }}>No open positions.</div> : (
                <table className="grid mini"><thead><tr><th className="left">Coin</th><th>Side</th><th>Size</th><th>Entry</th><th>Now</th><th>P&L</th><th></th></tr></thead><tbody>
                  {fut.positions.map((p) => (
                    <tr key={p.symbol}>
                      <td className="left"><a href={`#/coin/futures/${p.symbol}`}><b>{p.symbol.replace(/USDT$/, "")}</b></a>{p.leverage ? <span className="pill">{p.leverage}x</span> : null}</td>
                      <td className={p.side === "LONG" ? "up" : "down"}>{word(p.side)}</td>
                      <td className="num">{qty(p.qty)}<div className="sub">{usd(p.notional)}</div></td>
                      <td className="num">{price(p.entry)}</td>
                      <td className="num">{price(p.mark)}{p.liq ? <div className="sub">liq {price(p.liq)}</div> : null}</td>
                      <td className={`num ${p.pnl >= 0 ? "up" : "down"}`}>{usd(p.pnl, true)}</td>
                      <td><button className="small" disabled={requiresPin && closePin.length<6} onClick={() => {
                        if(!confirm(`Close the whole ${p.symbol} ${p.side} position at market price?`))return;
                        setClosePin("");
                        void act("/api/trade/close", {symbol:p.symbol,confirm:true,pin:requiresPin?closePin:undefined}, `Closing ${p.symbol}…`);
                      }}>Close</button></td>
                    </tr>
                  ))}
                </tbody></table>
              )}
            </>
          )}
        </section>
      </div>
      <section className="card" style={{ marginTop: 12 }}>
        <h3>Open orders</h3>
        {orders.spot.length + orders.futures.length === 0 ? <div className="muted small">No open orders.</div> : (
          <table className="grid mini"><thead><tr><th className="left">Time</th><th className="left">Coin</th><th>Market</th><th>Side</th><th>Type</th><th>Price</th><th>Amount</th><th>Filled</th><th></th></tr></thead><tbody>
            {(["spot", "futures"] as Market[]).flatMap((m) => orders[m].map((o) => (
              <tr key={m + o.orderId}>
                <td className="left muted">{o.time ? time(o.time) : ""}</td>
                <td className="left"><b>{o.symbol.replace(/USDT$/, "")}</b></td>
                <td>{m === "spot" ? "Spot" : "Futures"}</td>
                <td className={o.side === "BUY" ? "up" : "down"}>{word(o.side)}</td>
                <td>{o.type}</td>
                <td className="num">{price(o.price)}</td>
                <td className="num">{qty(o.qty)}</td>
                <td className="num">{qty(o.filled)}</td>
                <td><button className="small" onClick={() => act("/api/trade/cancel", { market: m, symbol: o.symbol, order_id: o.orderId }, "Order cancelled")}>Cancel</button></td>
              </tr>
            )))}
          </tbody></table>
        )}
      </section>
      <Journal />
    </div>
  );
}

function OwnerGuide({ problem }: { problem: string | null }) {
  return (
    <div className="guide small" style={{ marginTop: 10 }}>
      {problem && <p className="down">{problem}</p>}
      <ol>
        <li>Put your key in the server's <code>.env</code> (<code>BINANCE_API_KEY</code>, <code>BINANCE_API_SECRET</code>) and set <code>TRADING_ENABLED=1</code>.</li>
        <li><code>TRADING_MODE=testnet</code> = demo money. <code>live</code> = real money, always needs the owner password.</li>
        <li>Never tick "Enable Withdrawals" on a Binance key.</li>
      </ol>
    </div>
  );
}
