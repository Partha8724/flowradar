import { useEffect } from "react";
import { live, useLive } from "../store";
import { pct, price, usd } from "../format";
import SignalTag, { DeltaBar } from "../components/SignalTag";
import type { MT5View, MetalsPair, WindowKey } from "../types";

const NAMES: Record<string, string> = { XAUUSD: "Gold", XAGUSD: "Silver" };

function Spark({ series }: { series: [number, number][] }) {
  if (series.length < 2) return <div className="spark muted small">Waiting for ticks…</div>;
  const vals = series.map((p) => p[1]);
  const mn = Math.min(...vals), mx = Math.max(...vals);
  const W = 300, H = 60;
  const d = vals.map((v, i) => `${i ? "L" : "M"}${((i / (vals.length - 1)) * W).toFixed(1)},${(H - ((v - mn) / (mx - mn || 1)) * (H - 4) - 2).toFixed(1)}`).join("");
  const up = vals[vals.length - 1] >= vals[0];
  return (
    <svg className="spark" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none">
      <path d={d} fill="none" stroke={up ? "#2ee59d" : "#ff5470"} strokeWidth="1.5" />
    </svg>
  );
}

function PairCard({ pair, mt }: { pair: MetalsPair; mt?: MT5View }) {
  const name = NAMES[pair.mt5] ?? pair.mt5;
  return (
    <section className="card metal">
      <div className="row between">
        <h2>{name}</h2>
        <a className="small" href={`#/coin/futures/${pair.binance}`}>Open {pair.binance} heatmap →</a>
      </div>
      <div className="metalcols">
        <div>
          <h4>MT5 · {mt?.broker_symbol || pair.mt5}</h4>
          {mt ? (
            <>
              <div className="bigprice">{price(mt.mid)}</div>
              <div className="small">
                Bid <b>{price(mt.bid)}</b> · Ask <b>{price(mt.ask)}</b> · Spread {mt.spread?.toFixed(3) ?? "—"}
              </div>
              <div className="small muted">
                {mt.ticks_1m} ticks/min{mt.tick_activity ? ` (×${mt.tick_activity} vs 1h avg)` : ""} · last tick {mt.last_tick_age_sec ?? "—"}s ago
              </div>
              <Spark series={mt.series} />
              <div className="small muted">Broker tick data — price and activity, not traded volume.</div>
            </>
          ) : (
            <div className="muted small">No MT5 data. Start the MT5 bridge on Windows (see mt5_bridge/README.md).</div>
          )}
        </div>
        <div>
          <h4>Binance perp · {pair.binance} (real exchange order flow)</h4>
          {pair.binance_flow ? (
            <>
              <div className="bigprice">{price(pair.binance_price)}</div>
              {pair.basis !== undefined && (
                <div className="small">
                  Difference vs MT5: <b>{pair.basis > 0 ? "+" : ""}{pair.basis.toFixed(3)}</b> ({pct(pair.basis_pct, 3)})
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

export default function Metals() {
  const metals = useLive((s) => s.metals);
  useEffect(() => {
    live.watchMetals(true);
    return () => live.watchMetals(false);
  }, []);
  return (
    <div className="page">
      <div className="toolbar">
        <span className={`status ${metals?.bridge_connected ? "status-live" : "status-offline"}`}>
          <i /> MT5 bridge {metals?.bridge_connected ? `connected · ${metals.bridge_info.broker ?? ""}` : "not connected"}
        </span>
      </div>
      {!metals ? (
        <div className="empty">Loading…</div>
      ) : (
        metals.pairs.map((p) => <PairCard key={p.mt5} pair={p} mt={metals.symbols[p.mt5]} />)
      )}
      <p className="muted small explain">
        Spot gold and silver trade over the counter, so no single feed sees the whole market. MT5 shows your broker's live price; the Binance
        XAUUSDT / XAGUSDT perpetuals show real exchange buy/sell flow. Use both together. Real-time COMEX futures data (GC/SI) needs a paid
        CME data feed and can be added later.
      </p>
    </div>
  );
}
