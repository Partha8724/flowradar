import { useEffect, useMemo, useRef, useState } from "react";
import { live } from "../store";
import { FocusModel } from "../focusModel";
import Heatmap from "../components/Heatmap";
import CvdChart from "../components/CvdChart";
import SignalTag, { DeltaBar } from "../components/SignalTag";
import { pct, price, qty, time, usd } from "../format";
import type { Level, Market, SymbolDetail, WindowKey } from "../types";

const RANGES = [0.1, 0.25, 0.5, 1, 2, 5];
const WINDOWS: WindowKey[] = ["1m", "5m", "15m", "1h"];

export default function Coin({ market, symbol }: { market: Market; symbol: string }) {
  const model = useRef(new FocusModel()).current;
  const [, setTick] = useState(0);
  const [rangePct, setRangePct] = useState(symbol.startsWith("BTC") || symbol.startsWith("XAU") ? 0.25 : 0.5);
  const [groupMul, setGroupMul] = useState(10);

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

  const d = model.detail;
  const base = symbol.replace(/USDT$/, "");

  if (model.error) {
    return (
      <div className="page">
        <a href="#/" className="back">← Scanner</a>
        <div className="empty">{symbol}: {model.error}. Only the top coins by volume (plus gold & silver perps) are tracked.</div>
      </div>
    );
  }

  return (
    <div className="page">
      <div className="coinhead">
        <a href="#/" className="back">← Scanner</a>
        <h1>
          {base}<span className="muted">/USDT</span> <span className="pill">{market === "spot" ? "Spot" : "Perp"}</span>
        </h1>
        {d && (
          <>
            <span className="bigprice">{price(d.price)}</span>
            <span className={d.chg24h >= 0 ? "up" : "down"}>{pct(d.chg24h)} 24h</span>
            <span className="muted">Vol 24h {usd(d.vol24h)}</span>
            <span className="muted">Whale size ≥ {usd(d.whale_threshold)}</span>
          </>
        )}
        <span className="grow" />
        <a className="muted small" href={`#/coin/${market === "spot" ? "futures" : "spot"}/${symbol}`}>
          Switch to {market === "spot" ? "futures" : "spot"} →
        </a>
      </div>

      <div className="wincards">
        {WINDOWS.map((w) => {
          const s = d?.windows[w];
          return (
            <div className="card win" key={w}>
              <div className="row between">
                <span className="muted">{w}</span>
                {s && <SignalTag s={s.signal} />}
              </div>
              <div className={`delta ${s && s.delta_usd < 0 ? "down" : "up"}`}>{s ? usd(s.delta_usd, true) : "—"}</div>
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
        <section className="card heatcard">
          <div className="row between">
            <h3>Order book heatmap <span className="muted small">(bright = big resting orders · bubbles = aggressive trades)</span></h3>
            <div className="seg small">
              {RANGES.map((r) => (
                <button key={r} className={rangePct === r ? "on" : ""} onClick={() => setRangePct(r)}>±{r}%</button>
              ))}
            </div>
          </div>
          <Heatmap model={model} rangePct={rangePct} whaleUsd={d?.whale_threshold ?? 50000} />
          <CvdChart model={model} />
        </section>

        <section className="card">
          <div className="row between">
            <h3>Order book</h3>
            <select value={groupMul} onChange={(e) => setGroupMul(Number(e.target.value))} title="Group price levels">
              {[1, 10, 100, 1000].map((m) => (
                <option key={m} value={m}>Group ×{m}</option>
              ))}
            </select>
          </div>
          <Ladder d={d} groupMul={groupMul} />
        </section>

        <section className="card">
          <h3>Trades</h3>
          <Tape model={model} whale={d?.whale_threshold ?? 50000} />
        </section>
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
  if (!d) return <div className="muted small">Loading…</div>;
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

function Tape({ model, whale }: { model: FocusModel; whale: number }) {
  const trades = model.trades.slice(-60).reverse();
  return (
    <div className="tape">
      {trades.length === 0 && <div className="muted small">Waiting for trades…</div>}
      {trades.map((t, i) => (
        <div key={`${t[0]}-${i}`} className={`trow ${t[3] ? "up" : "down"} ${t[4] >= whale ? "big" : ""}`}>
          <span className="muted">{time(t[0])}</span>
          <span>{price(t[1])}</span>
          <span>{usd(t[4])}</span>
          <span title={t[4] >= whale ? "Whale trade" : ""}>{t[4] >= whale ? "WHALE" : t[3] ? "buy" : "sell"}</span>
        </div>
      ))}
    </div>
  );
}
