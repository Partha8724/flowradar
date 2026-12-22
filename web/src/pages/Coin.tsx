import { useEffect, useMemo, useRef, useState } from "react";
import { live, useLive } from "../store";
import { FocusModel } from "../focusModel";
import Heatmap, { type LiqBand } from "../components/Heatmap";
import { ApiError, apiGet } from "../api";
import CvdChart from "../components/CvdChart";
import Candles from "../components/Candles";
import CoinZones from "../components/CoinZones";
import TradePanel from "../components/TradePanel";
import BigTraders from "../components/BigTraders";
import FuturesData from "../components/FuturesData";
import { Paywall, useCan } from "../components/Billing";
import SignalTag, { DeltaBar } from "../components/SignalTag";
import { collectingText, pct, price, qty, time, usd } from "../format";
import { FlashNum } from "../components/Flash";
import Star from "../components/Star";
import CoinIcon from "../components/CoinIcon";
import type { Level, Market, SymbolDetail, WindowKey } from "../types";
import DataState from "../components/DataState";

const RANGES = [0.1, 0.25, 0.5, 1, 2, 5];
const WINDOWS: WindowKey[] = ["1m", "5m", "15m", "1h"];

export default function Coin({ market, symbol }: { market: Market; symbol: string }) {
  const model = useRef(new FocusModel()).current;
  const [, setTick] = useState(0);
  const [rangePct, setRangePct] = useState(symbol.startsWith("BTC") || symbol.startsWith("XAU") ? 0.25 : 0.5);
  const [groupMul, setGroupMul] = useState(10);
  const [realOnly, setRealOnly] = useState(true);
  const [showLiq, setShowLiq] = useState(true);
  const [liq, setLiq] = useState<LiqBand[] | "locked" | null>(null);
  useEffect(() => {
    // estimated high-liquidity zones for the money heatmap (same model as Chart school, 15-minute candles)
    if (!symbol.endsWith("USDT")) { setLiq(null); return; }
    let gone = false;
    const load = () => apiGet<{ liquidity: { bands: LiqBand[] }; limited?: boolean }>(`/api/learn/${symbol}?tf=15m`)
      .then((x) => { if (!gone) setLiq(x.limited ? "locked" : x.liquidity.bands); })
      .catch((e: unknown) => { if (!gone) setLiq(e instanceof ApiError && e.status === 402 ? "locked" : null); });
    load();
    const iv = window.setInterval(load, 60_000);
    return () => { gone = true; window.clearInterval(iv); };
  }, [symbol]);
  const [bigOnly, setBigOnly] = useState(false);

  useEffect(() => {
    const off = live.onFocus((m) => {
      if (m.market !== market || m.symbol !== symbol) return;
      if (m.type === "focus_init") model.init(m);
      else model.update(m);
    });
    live.watchFocus(market, symbol);
    const iv = setInterval(() => setTick((t) => t + 1), 300);
    return () => {
      off();
      clearInterval(iv);
      live.watchFocus(null);
    };
  }, [market, symbol, model]);

  // this server may not have this market (e.g. futures blocked where it runs): open the other one instead
  const markets = useLive((s) => s.markets);
  useEffect(() => {
    if (markets.length && !markets.includes(market)) location.replace(`#/coin/${markets[0]}/${symbol}`);
  }, [markets, market, symbol]);

  const canPositions = useCan("positions");
  const d = model.detail;
  const base = symbol.replace(/USDT$/, "");

  if (model.error === "pro") {
    return (
      <div className="page">
        <a href="#/" className="back">Back to the scanner</a>
        <div style={{ maxWidth: 640, margin: "30px auto" }}>
          <Paywall feature="data" title={`${symbol.replace(/USDT$/, "")} live order flow, heatmap & big orders`} />
        </div>
      </div>
    );
  }
  if (model.error) {
    return (
      <div className="page">
        <a href="#/" className="back">Back to the scanner</a>
        <div className="empty">
          {symbol.replace(/USDT$/, "")} is not in the tracked {market} list on this server (only the top coins by volume plus popular coins are tracked).
          <div style={{ marginTop: 10 }}>
            <a href={`#/coin/${market === "spot" ? "futures" : "spot"}/${symbol}`}>Try {market === "spot" ? "futures" : "spot"}</a> or <a href="#/">go back to the scanner</a>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="page">
      <div className="coinhead">
        <a href="#/" className="back">Back to the scanner</a>
        <div className="coincell">
          <Star base={base} size={20} />
          <CoinIcon base={base} size={40} />
          <h1>
            {base}<span className="muted" style={{ fontWeight: 500 }}>/USDT</span>
            <span className="pill">{market === "spot" ? "Spot" : "Perp"}</span>
          </h1>
        </div>
        {d ? (
          <>
            <FlashNum className="bigprice" value={d.price} text={price(d.price)} />
            <span className={`chgchip ${d.chg24h >= 0 ? "up" : "down"}`} title="Rolling 24 hour price change">{pct(d.chg24h)} 24h</span>
            <span className="muted small">24h vol {usd(d.vol24h)}</span>
            <span className="muted small" title="One trade this big or bigger counts as a whale trade">Whale trade ≥ {usd(d.whale_threshold)}</span>
            <span className="muted small" title="An order resting in the book this big or bigger counts as a big order">Big order ≥ {usd(d.big_order_threshold)}</span>
          </>
        ) : (
          <span className="skel" style={{ width: 220, height: 34 }} />
        )}
        <span className="grow" />
        {markets.includes(market === "spot" ? "futures" : "spot") && (
          <a className="small" href={`#/coin/${market === "spot" ? "futures" : "spot"}/${symbol}`}>
            View {market === "spot" ? "futures" : "spot"}
          </a>
        )}
      </div>

      <div className="wincards">
        {WINDOWS.map((w) => {
          const s0 = d?.windows[w];
          const coll = d?.collecting?.[w];
          const s = coll ? undefined : s0;
          return (
            <div className="card win" key={w}>
              <div className="row between">
                <span className="muted">{w}</span>
                {s && <SignalTag s={s.signal} />}
              </div>
              {s ? <FlashNum className={`delta ${s.delta_usd < 0 ? "down" : "up"}`} value={s.delta_usd} text={usd(s.delta_usd, true)} />
                : coll ? <div className="delta muted small" title="The server restarted recently; this window is still filling">{collectingText(coll)}</div>
                : <div className="delta"><span className="skel" style={{ display: "inline-block", width: 110, height: 24 }} /></div>}
              {s && <DeltaBar buyPct={s.buy_pct} />}
              {s && (
                <div className="qtyrows small">
                  <div><span className="up">Bought</span> <b>{usd(s.buy_usd)}</b> <span className="muted">{qty(s.buy_qty)} {base}</span></div>
                  <div><span className="down">Sold</span> <b>{usd(s.sell_usd)}</b> <span className="muted">{qty(s.sell_qty)} {base}</span></div>
                </div>
              )}
              <div className="row between small muted">
                <span>Vol ×{s ? s.spike.toFixed(1) : "—"}</span>
                <span>
                  Whales <span className="up">{s?.whale_buys ?? 0}</span>/<span className="down">{s?.whale_sells ?? 0}</span>
                </span>
              </div>
            </div>
          );
        })}
      </div>

      <div className="coingrid">
        <div className="maincol">
          <section className="card heatcard">
            <div className="row between wrap" style={{ marginBottom: 12 }}>
              <div>
                <h3 style={{ marginBottom: 2 }}>Money heatmap</h3>
                <div className="muted small">
                  Where money is waiting to buy and sell{d?.book?.partial ? ", top 20 levels each side" : ""}
                </div>
              </div>
              <div className="row wrap">
                <label className="chk small liqchk" title="Estimated areas where many stop orders and liquidations wait (from Chart school)">
                  <input type="checkbox" checked={showLiq && liq !== "locked"} disabled={liq === "locked"} onChange={(e) => setShowLiq(e.target.checked)} /> High-liquidity zones
                  {liq === "locked" && <a className="small" href="#/pricing"> (trial or Lite)</a>}
                </label>
                <label className="chk small" title="Hide big orders that appear and disappear within 10 seconds (often fake)">
                  <input type="checkbox" checked={realOnly} onChange={(e) => setRealOnly(e.target.checked)} /> Real orders only
                </label>
                <div className="seg small">
                  {RANGES.map((r) => (
                    <button key={r} className={rangePct === r ? "on" : ""} onClick={() => setRangePct(r)}>±{r}%</button>
                  ))}
                </div>
              </div>
            </div>
            <Heatmap model={model} base={base} rangePct={rangePct} whaleUsd={d?.whale_threshold ?? 50000} realOnly={realOnly}
              liquidity={showLiq && Array.isArray(liq) ? liq : undefined} />
            <CvdChart model={model} />
          </section>
          <Candles market={market} symbol={symbol} model={model} />
          <CoinZones symbol={symbol} />
        </div>

        <section className="card">
          <div className="row between">
            <h3>Order book</h3>
            <select aria-label="Group price levels" value={groupMul} onChange={(e) => setGroupMul(Number(e.target.value))} title="Group price levels">
              {[1, 10, 100, 1000].map((m) => (
                <option key={m} value={m}>Group ×{m}</option>
              ))}
            </select>
          </div>
          <Ladder d={d} groupMul={groupMul} />
          <BigOrders d={d} base={base} />
        </section>

        <div className="sidecol">
        {market === "futures" && !canPositions ? <Paywall feature="positions" compact /> : <BigTraders market={market} symbol={symbol} base={base} p={d?.positions} />}
        <FuturesData symbol={symbol} />
        <TradePanel market={market} symbol={symbol} base={base} d={d} />
        <section className="card">
          <div className="row between">
            <h3>Live trades</h3>
            <label className="chk small"><input type="checkbox" checked={bigOnly} onChange={(e) => setBigOnly(e.target.checked)} /> Big only</label>
          </div>
          <Tape model={model} whale={d?.whale_threshold ?? 50000} base={base} bigOnly={bigOnly} />
        </section>
        </div>
      </div>
    </div>
  );
}

function group(levels: Level[], step: number, isBid: boolean): Level[] {
  const m = new Map<number, number>();
  for (const [p, q] of levels) {
    const k = isBid ? Math.floor(p / step) * step : Math.ceil(p / step) * step;
    const key = Number(k.toFixed(10));
    m.set(key, (m.get(key) ?? 0) + q);
  }
  return [...m.entries()].sort((a, b) => (isBid ? b[0] - a[0] : a[0] - b[0]));
}

function Ladder({ d, groupMul }: { d: SymbolDetail | null; groupMul: number }) {
  const data = useMemo(() => {
    if (!d?.book) return null;
    const step = (d.tick_size || 0.01) * groupMul;
    const bids = group(d.book.bids, step, true).slice(0, 18);
    const asks = group(d.book.asks, step, false).slice(0, 18);
    const max = Math.max(...bids.map(([p, q]) => p * q), ...asks.map(([p, q]) => p * q), 1);
    return { bids, asks, max };
  }, [d, groupMul]);
  if (!d) return <DataState loaded={false} empty>{null}</DataState>;
  if (!data) {
    const s = d.book_summary;
    return (
      <div className="muted small">
        Full order book is syncing. Top-20 summary: bids {usd(s?.bid_usd)} / asks {usd(s?.ask_usd)}
      </div>
    );
  }
  const row = (p: number, q: number, side: "bid" | "ask") => {
    const v = p * q;
    return (
      <div className={`lrow ${side} ${v / data.max > 0.6 ? "wall" : ""}`} key={side + p}>
        <span className="lbar" style={{ width: `${(v / data.max) * 100}%` }} />
        <span className="lp">{price(p)}</span>
        <span className="lq">{qty(q)}</span>
        <span className="lu">{usd(v)}</span>
      </div>
    );
  };
  const spread = data.asks[0] && data.bids[0] ? data.asks[0][0] - data.bids[0][0] : 0;
  return (
    <div className="ladder">
      {[...data.asks].reverse().map(([p, q]) => row(p, q, "ask"))}
      <div className="lmid">
        {price(d.price)} <span className="muted small">spread {price(spread)}</span>
      </div>
      {data.bids.map(([p, q]) => row(p, q, "bid"))}
    </div>
  );
}

function Tape({ model, whale, base, bigOnly }: { model: FocusModel; whale: number; base: string; bigOnly: boolean }) {
  const src = bigOnly ? model.trades.filter((t) => t[4] >= whale * 0.1) : model.trades;
  // newest trade always on top: strictly sorted by time (batches can arrive slightly out of order)
  const trades = src.slice(-160).sort((a, b) => b[0] - a[0]).slice(0, 80);
  return (
    <div className="tape">
      <div className="trow thead muted">
        <span>Time</span><span>Price</span><span>{base}</span><span>USD</span><span>Side</span>
      </div>
      {trades.length === 0 && <div className="muted small">Waiting for trades…</div>}
      {trades.map((t) => (
        <div key={`${t[0]}-${t[1]}-${t[2]}`} className={`trow enter ${t[3] ? "up" : "down"} ${t[4] >= whale ? "big" : ""}`}>
          <span className="muted">{time(t[0])}</span>
          <span>{price(t[1])}</span>
          <span>{qty(t[2])}</span>
          <span>{usd(t[4])}</span>
          <span title={t[4] >= whale ? "Whale trade" : ""}>{t[4] >= whale ? "Whale" : t[3] ? "Buy" : "Sell"}</span>
        </div>
      ))}
    </div>
  );
}

function BigOrders({ d, base }: { d: SymbolDetail | null; base: string }) {
  const b = d?.big_orders;
  if (!d || !b) return null;
  return (
    <div className="bigorders">
      <h4>Real big orders (≥ {usd(d.big_order_threshold)}, waiting 10s+)</h4>
      {b.resting.length === 0 && <div className="muted small">None near the price right now.</div>}
      {b.resting.map((o) => (
        <div key={o.side + o.price} className={`borow ${o.side === "BID" ? "up" : "down"}`}>
          <span>{o.side === "BID" ? "Buy" : "Sell"}</span>
          <span>{price(o.price)}</span>
          <span>{qty(o.qty)} {base}</span>
          <b>{usd(o.usd)}</b>
          <span className="muted">{o.age_sec >= 60 ? `${Math.floor(o.age_sec / 60)}m` : `${o.age_sec}s`}</span>
        </div>
      ))}
      <div className="muted small" style={{ marginTop: 6 }}>
        Last hour: {b.real_placed_1h} real big orders, {b.flashed_1h} flashed and vanished in under 10s (likely fake, hidden)
      </div>
    </div>
  );
}
