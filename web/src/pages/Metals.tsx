import { useEffect } from "react";
import { FxIcon } from "../components/CoinIcon";
import { useAccess, useCan } from "../components/Billing";
import { live, useLive } from "../store";
import { pct, price, usd } from "../format";
import SignalTag, { DeltaBar } from "../components/SignalTag";
import type { MT5View, MetalsPair, Pressure, WindowKey } from "../types";
import DataState from "../components/DataState";
import { tok } from "../theme";
import { ForexPreview } from "../components/FreePreview";
import MT5Bots from "../components/MT5Bots";

const NAMES: Record<string, string> = { XAUUSD: "Gold", XAGUSD: "Silver" };
const VENUE: Record<string, string> = { okx: "OKX", binance: "Binance" };
/** Where a row's price comes from, in a few words: the broker, or the public exchange that stands in for it. */
const isPublic = (mt?: MT5View) => !!mt?.source && mt.source !== "mt5";

function Spark({ series, mini = false }: { series: [number, number][]; mini?: boolean }) {
  if (series.length < 2) return mini ? <span className="muted small">…</span> : <div className="spark muted small">Waiting for ticks…</div>;
  const vals = series.map((p) => p[1]);
  const mn = Math.min(...vals), mx = Math.max(...vals);
  const W = 300, H = 60;
  const d = vals.map((v, i) => `${i ? "L" : "M"}${((i / (vals.length - 1)) * W).toFixed(1)},${(H - ((v - mn) / (mx - mn || 1)) * (H - 4) - 2).toFixed(1)}`).join("");
  const up = vals[vals.length - 1] >= vals[0];
  return (
    <svg className={mini ? "spark mini" : "spark"} viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none">
      <path d={d} fill="none" stroke={up ? tok("up") : tok("down")} strokeWidth="1.5" />
    </svg>
  );
}

function PairCard({ pair, mt, owner }: { pair: MetalsPair; mt?: MT5View; owner?: boolean }) {
  const name = NAMES[pair.mt5] ?? pair.mt5;
  return (
    <section className="card metal">
      <div className="row between">
        <h2>{name}</h2>
        {pair.binance_flow && <a className="small" href={`#/coin/${pair.market ?? "futures"}/${pair.binance}`}>Open the {pair.binance} heatmap</a>}
      </div>
      <div className="metalcols">
        <div>
          <h4>{isPublic(mt) ? `${VENUE[mt!.source!]} live price` : `MT5: ${mt?.broker_symbol || pair.mt5}`}</h4>
          {mt ? (
            <>
              <div className="bigprice">{price(mt.mid)}</div>
              <div className="small">
                Bid <b>{price(mt.bid)}</b>, Ask <b>{price(mt.ask)}</b>, Spread {mt.spread?.toFixed(3) ?? "—"}
              </div>
              <div className="small muted">
                {mt.ticks_1m !== null
                  ? <>{mt.ticks_1m} ticks/min{mt.tick_activity ? ` (×${mt.tick_activity} vs 1h avg)` : ""}, last tick {mt.last_tick_age_sec ?? "—"}s ago</>
                  : <>Price read every few seconds, last read {mt.last_tick_age_sec ?? "—"}s ago</>}
              </div>
              <Spark series={mt.series} />
              <div className="small muted">
                {isPublic(mt)
                  ? `${mt!.description}. An exchange price that follows the real market, not a broker quote; on weekends it keeps trading while spot markets are closed.`
                  : "Broker tick data — price and activity, not traded volume."}
              </div>
            </>
          ) : (
            <div className="muted small">{owner ? "No MT5 data. Start the MT5 bridge on Windows (see mt5_bridge/README.md)." : "Broker prices are offline right now."}</div>
          )}
        </div>
        <div>
          <h4>Binance {pair.market === "spot" ? "spot" : "perp"}: {pair.binance} (real exchange order flow)</h4>
          {pair.binance_flow ? (
            <>
              <div className="bigprice">{price(pair.binance_price)}</div>
              {pair.basis !== undefined && (
                <div className="small">
                  Difference vs {isPublic(mt) ? VENUE[mt!.source!] : "MT5"}: <b>{pair.basis > 0 ? "+" : ""}{pair.basis.toFixed(3)}</b> ({pct(pair.basis_pct, 3)})
                </div>
              )}
              <div className="flowrows">
                {(["1m", "5m", "15m", "1h"] as WindowKey[]).map((w) => {
                  const s = pair.binance_flow![w];
                  return (
                    <div className="flowrow" key={w}>
                      <span className="muted">{w}</span>
                      <span className={s.delta_usd >= 0 ? "up" : "down"}>{usd(s.delta_usd, true)}</span>
                      <DeltaBar buyPct={s.buy_pct} />
                      <span className="muted small">×{s.spike.toFixed(1)}</span>
                      <SignalTag s={s.signal} />
                    </div>
                  );
                })}
              </div>
              {pair.binance_book?.imbalance !== undefined && (
                <div className="small muted">Book (top 20): {pct(pair.binance_book.imbalance * 100, 0)} toward {pair.binance_book.imbalance >= 0 ? "bids" : "asks"}</div>
              )}
            </>
          ) : (
            <div className="muted small">Not available — futures are disabled or {pair.binance} isn't listed on Binance in your server's region.</div>
          )}
        </div>
      </div>
    </section>
  );
}

const CAT_ORDER = ["metals", "forex", "indices", "energy", "crypto"] as const;
const CAT_LABEL: Record<string, string> = { metals: "Metals", forex: "Forex", indices: "Indices", energy: "Energy", crypto: "Crypto (broker CFD)" };

function PressureBar({ p }: { p?: Pressure }) {
  if (!p || p.up + p.down === 0) return <span className="muted">—</span>;
  return (
    <span className="press" title={`${p.up} up-ticks / ${p.down} down-ticks (${p.ticks} ticks)`}>
      <DeltaBar buyPct={p.up_pct} />
      <span className={p.up_pct >= 55 ? "up" : p.up_pct <= 45 ? "down" : "muted"}>{p.up_pct.toFixed(0)}%</span>
    </span>
  );
}

function fmtFx(v: number | undefined, digits: number) {
  if (!v) return "—";
  return v.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

function FxTable({ symbols }: { symbols: MT5View[] }) {
  if (!symbols.length) return null;
  const groups = CAT_ORDER.map((c) => [c, symbols.filter((s) => s.category === c)] as const).filter(([, l]) => l.length);
  return (
    <div className="tablewrap">
      <table className="grid fxtable">
        <thead>
          <tr>
            <th className="left">Symbol</th>
            <th>Bid</th>
            <th>Ask</th>
            <th>Today</th>
            <th>Spread</th>
            <th>Ticks/min</th>
            <th>Up-tick share 1m</th>
            <th>5m</th>
            <th>15m</th>
            <th>Last 5 min</th>
          </tr>
        </thead>
        <tbody>
          {groups.map(([cat, list]) => [
            <tr className="catrow" key={cat}><td colSpan={10}>{CAT_LABEL[cat]}</td></tr>,
            ...list.map((s) => (
              <tr key={s.symbol} style={{ cursor: "default" }}>
                <td className="left">
                  <span className="coincell" style={{ display: "inline-flex" }}><FxIcon symbol={s.symbol} size={24} /><b>{s.symbol}</b></span>
                  {s.broker_symbol && s.broker_symbol !== s.symbol && <span className="pill">{s.broker_symbol}</span>}
                  {isPublic(s) && <span className="pill" title={s.description}>{VENUE[s.source!]}</span>}
                  {s.last_tick_age_sec !== null && s.last_tick_age_sec > 120 && <span className="pill" title="No new prices - market closed?">idle</span>}
                </td>
                <td className="num">{fmtFx(s.bid, s.digits)}</td>
                <td className="num">{fmtFx(s.ask, s.digits)}</td>
                <td className={`num ${(s.chg_pct ?? 0) >= 0 ? "up" : "down"}`}>{s.chg_pct !== null ? pct(s.chg_pct, 2) : "—"}</td>
                <td className="num">{s.spread_pips !== null ? `${s.spread_pips} pips` : s.spread ?? "—"}</td>
                <td className={`num ${(s.tick_activity ?? 0) >= 2 ? "hot" : ""}`}>
                  {s.ticks_1m ?? "—"}{s.tick_activity ? <span className="muted small"> ×{s.tick_activity}</span> : null}
                </td>
                <td><PressureBar p={s.pressure?.["1m"]} /></td>
                <td><PressureBar p={s.pressure?.["5m"]} /></td>
                <td><PressureBar p={s.pressure?.["15m"]} /></td>
                <td><Spark series={s.series.slice(-300)} mini /></td>
              </tr>
            )),
          ])}
        </tbody>
      </table>
    </div>
  );
}

export default function Metals() {
  const metals = useLive((s) => s.metals);
  const canFx = useCan("forex");
  const owner = useAccess()?.tier === "owner";
  useEffect(() => {
    live.watchMetals(true);
    return () => live.watchMetals(false);
  }, []);
  if (!canFx) {
    return (
      <div className="page">
        <div className="pagehead"><div><h1>Forex &amp; gold</h1><p>Live gold, silver and EUR/USD, next to the real exchange order flow for gold.</p></div></div>
        <ForexPreview />
      </div>
    );
  }
  const symbols = metals ? Object.values(metals.symbols) : [];
  const pub = !metals?.bridge_connected && metals?.public_feed?.on ? metals.public_feed : null;
  return (
    <div className="page">
      <div className="pagehead">
        <div>
          <h1>Forex &amp; Gold</h1>
          <p>{metals?.bridge_connected ? "Gold, silver and currency pairs, live from the broker." : "Live gold, silver and EUR/USD from public exchange prices. Connect an MT5 broker for every pair."}</p>
        </div>
      </div>
      <div className="toolbar">
        <span className={`status ${metals?.bridge_connected || pub ? "status-live" : "status-offline"}`}>
          <i /> {metals?.bridge_connected ? `Broker feed live, ${metals.bridge_info.broker ?? ""}`
            : pub ? `Live from ${pub.venues.join(" and ")} public prices`
            : owner ? "MT5 bridge not connected — start mt5_bridge on your Windows PC" : "Forex prices are offline right now"}
        </span>
        <span className="muted small">
          {metals?.bridge_connected && symbols.length ? `${symbols.length} symbols live from your broker`
            : pub ? `${pub.symbols.length} live: ${pub.symbols.join(", ")}${owner ? ". Start mt5_bridge for your broker's pairs." : ""}` : ""}
        </span>
      </div>
      {!metals ? (
        <div className="empty"><DataState loaded={false} empty>{null}</DataState></div>
      ) : (
        <>
          <h2 className="sectionh">{metals.bridge_connected ? "Forex & more — live from MT5" : "Gold, silver & EUR/USD — live"}</h2>
          {symbols.length ? <FxTable symbols={symbols} /> : <div className="empty">{owner ? "No prices yet. Public prices start within a minute; run the MT5 bridge for your broker's pairs (see mt5_bridge/README.md)." : "Forex prices are offline right now. Gold from the Binance exchange is still live below."}</div>}
          <h2 className="sectionh">Gold & Silver — {metals.bridge_connected ? "broker price" : "live price"} vs real exchange order flow</h2>
          {metals.pairs.length ? metals.pairs.map((p) => <PairCard key={p.mt5} pair={p} mt={metals.symbols[p.mt5]} owner={owner} />)
            : <div className="empty">Gold and silver data is offline right now.</div>}
          <MT5Bots owner={owner} />
        </>
      )}
      <p className="muted small explain">
        Forex, spot gold and silver trade over the counter, so there is no central volume — every broker sees only its own clients. That is why
        forex rows show <b>up-tick share</b> (what % of price moves were up) and <b>ticks per minute</b> instead of buy/sell volume. Real exchange buy/sell
        flow for gold comes from the Binance exchange (XAUUSDT / XAGUSDT perpetuals, or PAXG — tokenised gold — where futures are unavailable).
        Without a broker connected, gold and silver come from OKX's gold and silver perpetuals and EUR/USD from Binance's EUR/USDT: exchange prices in
        USDT that follow the real markets closely, but are not a broker's quote.
      </p>
    </div>
  );
}
