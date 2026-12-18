import { useMemo, useState } from "react";
import CoinIcon from "../components/CoinIcon";
import { useLive } from "../store";
import { price, qty, time, usd } from "../format";
import type { BigOrderEvent, Market, PositionEvent } from "../types";
import { POSITION_LABEL } from "../alerts";
import { Paywall, useAccess, useCan } from "../components/Billing";
import { apiGet } from "../api";
import { useEffect } from "react";
import { useHashTab } from "../hashTab";
import DataState from "../components/DataState";
import { WhalesPreview } from "../components/FreePreview";

/** Empty until the first message from the server arrives; then a plain "nothing yet" text. */
function EmptyList({ text }: { text: string }) {
  const connected = useLive((st) => st.lastMessageAt > 0);
  return <DataState loaded={connected} empty emptyText={text}>{null}</DataState>;
}

const MINS = [0, 100_000, 250_000, 500_000, 1_000_000];

export default function Whales() {
  const whales = useLive((s) => s.whales);
  const bigorders = useLive((s) => s.bigorders);
  const [tab, setTab] = useHashTab(["trades", "orders", "positions"] as const, () => "trades");
  const positions = useLive((s) => s.positions);
  const canData = useCan("data");
  const canPos = useCan("positions");
  const [market, setMarket] = useState<Market | "all">("all");
  const [side, setSide] = useState<"all" | "BUY" | "SELL">("all");
  const [min, setMin] = useState(0);
  const [q, setQ] = useState("");

  const list = useMemo(() => {
    const f = q.trim().toUpperCase();
    return whales.filter(
      (w) => (market === "all" || w.market === market) && (side === "all" || w.side === side) && w.usd >= min && (!f || w.symbol.includes(f)),
    );
  }, [whales, market, side, min, q]);

  const sum = useMemo(() => {
    const since = Date.now() - 15 * 60_000;
    let b = 0, s = 0;
    list.forEach((w) => {
      if (w.time >= since) (w.side === "BUY" ? (b += w.usd) : (s += w.usd));
    });
    return { b, s };
  }, [list]);

  return (
    <div className="page">
      <div className="pagehead">
        <div>
          <h1>Whales</h1>
          <p>Big trades and big orders, the moment they happen.</p>
        </div>
      </div>
      <div className="toolbar">
        <div className="seg">
          <button className={tab === "trades" ? "on" : ""} onClick={() => setTab("trades")}>Big trades (executed)</button>
          <button className={tab === "orders" ? "on" : ""} onClick={() => setTab("orders")}>Big orders (placed / filled / pulled)</button>
          <button className={tab === "positions" ? "on" : ""} onClick={() => setTab("positions")}>Longs &amp; shorts</button>
        </div>
      </div>
      {tab === "positions" ? (canPos ? <PositionsList items={positions} /> : <Paywall feature="positions" />)
        : !canData ? (tab === "orders" ? <Paywall feature="data" title="Big orders, live" /> : <WhalesPreview />)
        : tab === "orders" ? <OrdersList items={bigorders} /> : <>
      <div className="toolbar">
        <div className="seg">
          {(["all", "spot", "futures"] as const).map((m) => (
            <button key={m} className={market === m ? "on" : ""} onClick={() => setMarket(m)}>{m === "all" ? "All" : m === "spot" ? "Spot" : "Futures"}</button>
          ))}
        </div>
        <div className="seg">
          {(["all", "BUY", "SELL"] as const).map((s) => (
            <button key={s} className={side === s ? "on" : ""} onClick={() => setSide(s)}>{s === "all" ? "Both" : s === "BUY" ? "Buys" : "Sells"}</button>
          ))}
        </div>
        <select aria-label="Minimum size" value={min} onChange={(e) => setMin(Number(e.target.value))}>
          {MINS.map((m) => (
            <option key={m} value={m}>{m ? `≥ ${usd(m)}` : "Any size"}</option>
          ))}
        </select>
        <input className="search" type="search" aria-label="Search coin" placeholder="Search coin…" value={q} onChange={(e) => setQ(e.target.value)} />
        <span className="muted small">
          Last 15 min (filtered): <b className="up">{usd(sum.b)}</b> whale buys / <b className="down">{usd(sum.s)}</b> whale sells
        </span>
      </div>
      {list.length === 0 ? (
        <div className="empty"><EmptyList text="No whale trades yet. They appear here the moment a single trade crosses a coin's whale size." /></div>
      ) : (
        <div className="tablewrap">
          <table className="grid">
            <thead>
              <tr>
                <th className="left">Time</th>
                <th className="left">Coin</th>
                <th>Market</th>
                <th>Side</th>
                <th>Size</th>
                <th>Price</th>
              </tr>
            </thead>
            <tbody>
              {list.slice(0, 300).map((w, i) => (
                <tr key={`${w.time}-${w.symbol}-${i}`} onClick={() => (location.hash = `#/coin/${w.market}/${w.symbol}`)}>
                  <td className="left muted">{time(w.time)}</td>
                  <td className="left"><span className="coincell"><CoinIcon base={w.symbol.replace(/USDT$/, "")} size={24} /><b>{w.symbol.replace(/USDT$/, "")}</b></span></td>
                  <td>{w.market === "spot" ? "Spot" : "Perp"}</td>
                  <td className={w.side === "BUY" ? "up" : "down"}>{w.side === "BUY" ? "Market buy" : "Market sell"}</td>
                  <td className={`num ${w.side === "BUY" ? "up" : "down"}`}><b>{usd(w.usd)}</b></td>
                  <td className="num">{price(w.price)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      </>}
    </div>
  );
}

function OrdersList({ items }: { items: BigOrderEvent[] }) {
  const [ev, setEv] = useState<"all" | "placed" | "filled" | "pulled">("all");
  const list = items.filter((o) => ev === "all" || o.event === ev);
  return (
    <>
      <div className="toolbar">
        <div className="seg">
          {(["all", "placed", "filled", "pulled"] as const).map((k) => (
            <button key={k} className={ev === k ? "on" : ""} onClick={() => setEv(k)}>
              {k === "all" ? "All" : k === "placed" ? "New real orders" : k === "filled" ? "Filled (hit by market)" : "Pulled (cancelled)"}
            </button>
          ))}
        </div>
        <span className="muted small">Only orders that stayed in the book 10+ seconds are counted as real.</span>
      </div>
      {list.length === 0 ? (
        <div className="empty"><EmptyList text="No big orders yet. They appear when a large limit order sits in the book for 10+ seconds." /></div>
      ) : (
        <div className="tablewrap">
          <table className="grid">
            <thead>
              <tr><th className="left">Time</th><th className="left">Coin</th><th>Market</th><th>What happened</th><th>Side</th><th>Price</th><th>Amount</th><th>Size</th><th>Stayed</th></tr>
            </thead>
            <tbody>
              {list.slice(0, 300).map((o, i) => (
                <tr key={`${o.time}-${o.symbol}-${o.price}-${i}`} onClick={() => (location.hash = `#/coin/${o.market}/${o.symbol}`)}>
                  <td className="left muted">{time(o.time)}</td>
                  <td className="left"><span className="coincell"><CoinIcon base={o.base} size={24} /><b>{o.base}</b></span></td>
                  <td>{o.market === "spot" ? "Spot" : "Perp"}</td>
                  <td>{o.event === "placed" ? "New order" : o.event === "filled" ? "Filled" : "Pulled"}</td>
                  <td className={o.side === "BID" ? "up" : "down"}>{o.side === "BID" ? "Buy order" : "Sell order"}</td>
                  <td className="num">{price(o.price)}</td>
                  <td className="num">{qty(o.qty)} {o.base}</td>
                  <td className={`num ${o.side === "BID" ? "up" : "down"}`}><b>{usd(o.usd)}</b></td>
                  <td className="num muted">{o.age_sec >= 60 ? `${Math.floor(o.age_sec / 60)}m` : `${o.age_sec}s`}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

function PositionsList({ items }: { items: PositionEvent[] }) {
  const [kind, setKind] = useState<"all" | "open" | "close" | "liq">("all");
  const [note, setNote] = useState<string | null>(null);
  const access = useAccess(); // ask only once the plan is known and includes it (else the request just fails with 402)
  const can = !!access && (access.tier === "owner" || access.features.includes("positions"));
  useEffect(() => {
    if (!can) return; // the free view shows the upgrade card instead: asking would only fail (402)
    apiGet<{ available: boolean; error: string | null }>("/api/positions?limit=1")
      .then((j) => setNote(!j.available ? "Futures are turned off on this server, so long/short data is not available here. It works when FlowRadar runs on your PC." : j.error))
      .catch(() => undefined);
  }, [can]);
  const list = items.filter((e) =>
    kind === "all" ? true
    : kind === "open" ? e.kind === "NEW_LONGS" || e.kind === "NEW_SHORTS"
    : kind === "close" ? e.kind === "SHORTS_CLOSING" || e.kind === "LONGS_CLOSING"
    : e.kind.endsWith("LIQUIDATED"));
  const since = Date.now() - 60 * 60_000;
  let longs = 0, shorts = 0;
  items.forEach((e) => {
    if (e.time < since) return;
    if (e.kind === "NEW_LONGS") longs += e.usd;
    if (e.kind === "NEW_SHORTS") shorts += e.usd;
  });
  return (
    <>
      <div className="cards2">
        <div className="card stat">
          <div className="label">New longs opened, last hour</div>
          <div className="value up">{usd(longs)}</div>
          <div className="foot2">big traders betting on price going up</div>
        </div>
        <div className="card stat">
          <div className="label">New shorts opened, last hour</div>
          <div className="value down">{usd(shorts)}</div>
          <div className="foot2">big traders betting on price going down</div>
        </div>
      </div>
      <div className="toolbar">
        <div className="seg">
          {([["all", "All"], ["open", "Opened"], ["close", "Closed"], ["liq", "Liquidations"]] as const).map(([k, l]) => (
            <button key={k} className={kind === k ? "on" : ""} onClick={() => setKind(k)}>{l}</button>
          ))}
        </div>
      </div>
      {note && <div className="muted small" style={{ marginBottom: 12 }}>{note}</div>}
      {list.length === 0 ? (
        <div className="empty"><EmptyList text="No big position moves yet. They appear here live when open interest jumps on a coin, or a big position is liquidated." /></div>
      ) : (
        <div className="tablewrap">
          <table className="grid">
            <thead>
              <tr><th className="left">Time</th><th className="left">Coin</th><th className="left">What happened</th><th>Size</th><th>Coins</th><th>Price</th></tr>
            </thead>
            <tbody>
              {list.map((e) => {
                const l = POSITION_LABEL[e.kind];
                return (
                  <tr key={`${e.time}${e.symbol}${e.kind}`} onClick={() => (location.hash = `#/coin/futures/${e.symbol}`)}>
                    <td className="left muted">{time(e.time)}</td>
                    <td className="left"><span className="coincell"><CoinIcon base={e.base} size={24} /><b>{e.base}</b></span></td>
                    <td className="left">
                      <span className={`postag ${l?.kind === "buy" ? "up" : "down"}`}>{l?.title ?? e.kind}</span>
                      <div className="sub">{l?.plain}</div>
                    </td>
                    <td className={`num ${l?.kind === "buy" ? "up" : "down"}`}>{usd(e.usd)}</td>
                    <td className="num">{qty(e.qty)} {e.base}</td>
                    <td className="num">{price(e.price)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      <p className="muted small explain">
        How this works (real Binance futures data): <b>open interest</b> = all open long/short positions. When it jumps while market
        buyers are in control, big traders opened <b className="up">longs</b>; while sellers are in control, they opened <b className="down">shorts</b>.
        When it drops, positions are being closed. <b>Liquidations</b> are positions Binance closed by force.
      </p>
    </>
  );
}
