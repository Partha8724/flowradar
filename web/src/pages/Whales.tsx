import { useMemo, useState } from "react";
import CoinIcon from "../components/CoinIcon";
import { useLive } from "../store";
import { price, qty, time, usd } from "../format";
import type { BigOrderEvent, Market, PositionEvent, WalletMove } from "../types";
import { POSITION_LABEL } from "../alerts";
import { Paywall, useAccess, useCan } from "../components/Billing";
import { apiGet, apiPost, getToken } from "../api";
import { useEffect } from "react";
import { useHashTab } from "../hashTab";
import DataState from "../components/DataState";
import { WhalesPreview } from "../components/FreePreview";
import MoneyFlow from "../components/MoneyFlow";
import BigTradersBoard from "../components/BigTradersBoard";
import TopTraders from "../components/TopTraders";

/** Empty until the first message from the server arrives; then a plain "nothing yet" text. */
function EmptyList({ text }: { text: string }) {
  const connected = useLive((st) => st.lastMessageAt > 0);
  return <DataState loaded={connected} empty emptyText={text}>{null}</DataState>;
}

const MINS = [0, 100_000, 250_000, 500_000, 1_000_000];

export default function Whales() {
  const whales = useLive((s) => s.whales);
  const bigorders = useLive((s) => s.bigorders);
  const [tab, setTab] = useHashTab(["trades", "orders", "positions", "wallets", "bigtraders", "traders"] as const, () => "trades");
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
          <button className={tab === "wallets" ? "on" : ""} onClick={() => setTab("wallets")}>Wallet moves (on-chain)</button>
          <button className={tab === "bigtraders" ? "on" : ""} onClick={() => setTab("bigtraders")}>Big traders</button>
          <button className={tab === "traders" ? "on" : ""} onClick={() => setTab("traders")}>Top traders to follow</button>
        </div>
      </div>
      {tab === "traders" ? <TopTraders />
        : tab === "bigtraders" ? <div className="bigtraders-page"><MoneyFlow /><BigTradersBoard /></div>
        : tab === "wallets" ? <WalletMoves />
        : tab === "positions" ? (canPos ? <PositionsList items={positions} /> : <Paywall feature="positions" />)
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
            <button key={s} data-side={s} aria-pressed={side === s} className={side === s ? "on" : ""} onClick={() => setSide(s)}>{s === "all" ? "Both" : s === "BUY" ? "Buys" : "Sells"}</button>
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
                  <td className={w.side === "BUY" ? "up" : "down"}><span className="sideLabel">{w.side === "BUY" ? "Market buy" : "Market sell"}</span></td>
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


// ---------------------------------------------------------------- whale wallet moves (on-chain)
const CHAINS: Record<string, string> = { btc: "Bitcoin", eth: "Ethereum", xrp: "XRP Ledger", tron: "Tron" };
const shortA = (a: string) => (a.length > 14 ? `${a.slice(0, 6)}…${a.slice(-4)}` : a);
interface ChainInfo { enabled: boolean; live?: boolean; delay_min?: number; min_usd?: number; items: WalletMove[]; status: Record<string, { ok: number | null; error: string }> }

function Addr({ a, label, url, more = 0 }: { a: string; label?: string; url?: string; more?: number }) {
  const text = label || shortA(a);
  return <span title={a}>{url ? <a href={url} target="_blank" rel="noreferrer">{text}</a> : text}{more > 0 && <span className="muted"> +{more} more</span>}</span>;
}

function WalletMoves() {
  const live = useLive((s) => s.chain);
  const [info, setInfo] = useState<ChainInfo | null | "error">(null);
  const [coin, setCoin] = useState("all");
  const [min, setMin] = useState(0);
  const load = () => apiGet<ChainInfo>("/api/onchain").then(setInfo).catch(() => setInfo((x) => (x && x !== "error" ? x : "error")));
  useEffect(() => { load(); const iv = window.setInterval(load, 60_000); return () => window.clearInterval(iv); }, []);
  const d = info && info !== "error" ? info : null;
  const merged = new Map<string, WalletMove>();
  [...(d?.live ? live : []), ...(d?.items ?? [])].forEach((m) => { if (!merged.has(m.id)) merged.set(m.id, m); });
  const all = [...merged.values()].sort((a, b) => b.time - a.time);
  const list = all.filter((m) => (coin === "all" || m.coin === coin) && m.usd >= min);
  const now = Date.now();
  return (
    <>
      <p className="muted small" style={{ margin: "4px 0 12px" }}>
        Big transfers between wallets, read straight from the blockchains: Bitcoin blocks, Ethereum (ETH, USDT, USDC), the XRP Ledger and USDT on Tron.
        Only moves worth {usd(d?.min_usd ?? 1_000_000)} or more. Wallets show as addresses (free sources don't say who owns them); click one to see it on the explorer.
      </p>
      {info === "error" && <p className="muted">Wallet moves could not load. Try again in a minute.</p>}
      {d && !d.enabled && <p className="muted">Wallet tracking is switched off on this server.</p>}
      {d && !d.live && <div className="softbanner" style={{ margin: "0 0 12px" }}>Free preview: the last {d.items.length || "few"} moves, at least {d.delay_min} minutes old. <a href="#/pricing">Live moves and alerts are in Lite and Pro.</a></div>}
      <div className="toolbar">
        <div className="seg">
          {["all", "BTC", "ETH", "USDT", "USDC", "XRP"].map((c) => <button key={c} className={coin === c ? "on" : ""} onClick={() => setCoin(c)}>{c === "all" ? "All" : c}</button>)}
        </div>
        <select aria-label="Smallest move" value={min} onChange={(e) => setMin(Number(e.target.value))}>
          {[0, 5_000_000, 10_000_000, 50_000_000, 100_000_000].map((v) => <option key={v} value={v}>{v ? `${usd(v)}+` : "Any size"}</option>)}
        </select>
        {d && <span className="small muted chainstat">{Object.entries(d.status).map(([c, st]) => (
          <span key={c} className={st.error ? "down" : ""} title={st.error || undefined}>{CHAINS[c] ?? c}: {st.error ? "not reachable" : st.ok ? `checked ${Math.max(0, Math.round((now - st.ok) / 60000))} min ago` : "starting"}</span>
        ))}</span>}
      </div>
      <div className="tablewrap">
        <table className="grid">
          <thead><tr><th className="left">Time</th><th className="left">Coin</th><th>Amount</th><th>Value</th><th className="left">From</th><th className="left">To</th><th className="left">Chain</th><th className="left">Tx</th></tr></thead>
          <tbody>
            {!d && info !== "error" && <tr><td colSpan={8}><div className="skel" style={{ height: 120 }} /></td></tr>}
            {d && !list.length && <tr style={{ cursor: "default" }}><td colSpan={8} className="muted" style={{ textAlign: "center", padding: 28 }}>No big wallet moves {all.length ? "match these filters" : "yet. They appear as the blockchains confirm them (Bitcoin about every 10 minutes)"}.</td></tr>}
            {list.map((m) => (
              <tr key={m.id} style={{ cursor: "default" }}>
                <td className="left">{new Date(m.time).toLocaleTimeString()}</td>
                <td className="left"><span className="row" style={{ gap: 8 }}><CoinIcon base={m.coin} size={18} /><b>{m.coin}</b></span></td>
                <td className="num">{qty(m.amount)}</td>
                <td className="num"><b>{usd(m.usd)}</b></td>
                <td className="left"><Addr a={m.from} label={m.from_label} url={m.from_url} more={m.from_more} /></td>
                <td className="left"><Addr a={m.to} label={m.to_label} url={m.to_url} /></td>
                <td className="left">{CHAINS[m.chain] ?? m.chain}</td>
                <td className="left">{m.tx_url ? <a href={m.tx_url} target="_blank" rel="noreferrer">{shortA(m.tx)}</a> : shortA(m.tx)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {getToken() && <WalletNames />}
      <p className="small muted">A move between wallets is not a buy or a sell: coins sent to an exchange may be sold, coins leaving one are often kept. Not financial advice.</p>
    </>
  );
}

/** Owner only: name wallets (for example an exchange's hot wallet) so moves show the name instead of the address. */
function WalletNames() {
  const [labels, setLabels] = useState<Record<string, string> | null>(null);
  const [addr, setAddr] = useState("");
  const [name, setName] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  useEffect(() => { apiGet<{ labels: Record<string, string> }>("/api/onchain/labels").then((j) => setLabels(j.labels)).catch(() => setLabels(null)); }, []);
  if (labels === null) return null; // not the owner
  const save = async (a: string, n: string) => {
    try { const j = await apiPost<{ labels: Record<string, string> }>("/api/onchain/labels", { address: a, name: n }); setLabels(j.labels); setAddr(""); setName(""); setMsg(null); }
    catch (e) { setMsg((e as Error).message); }
  };
  return (
    <section className="card" style={{ margin: "16px 0" }}>
      <h3 style={{ marginTop: 0 }}>Wallet names (owner)</h3>
      <p className="muted small">Name wallets you know, for example from Etherscan or Tronscan labels. Everyone then sees the name instead of the address.</p>
      <form className="row" style={{ gap: 8, flexWrap: "wrap" }} onSubmit={(e) => { e.preventDefault(); save(addr, name); }}>
        <input aria-label="Wallet address" placeholder="Wallet address" value={addr} onChange={(e) => setAddr(e.target.value)} style={{ flex: "2 1 260px" }} />
        <input aria-label="Name" placeholder="Name, e.g. Binance hot wallet" value={name} onChange={(e) => setName(e.target.value)} maxLength={40} style={{ flex: "1 1 180px" }} />
        <button className="primary" style={{ width: "auto" }}>Save name</button>
      </form>
      {msg && <p className="small down">{msg}</p>}
      {Object.keys(labels).length > 0 && (
        <ul className="small" style={{ paddingLeft: 18 }}>
          {Object.entries(labels).map(([a, n]) => <li key={a}><b>{n}</b> <span className="muted">{a}</span> <button className="textbtn" type="button" onClick={() => save(a, "")}>remove</button></li>)}
        </ul>
      )}
    </section>
  );
}
