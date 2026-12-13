import { useMemo, useState } from "react";
import { useLive } from "../store";
import { price, time, usd } from "../format";
import type { Market } from "../types";

const MINS = [0, 100_000, 250_000, 500_000, 1_000_000];

export default function Whales() {
  const whales = useLive((s) => s.whales);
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
        <select value={min} onChange={(e) => setMin(Number(e.target.value))}>
          {MINS.map((m) => (
            <option key={m} value={m}>{m ? `≥ ${usd(m)}` : "Any size"}</option>
          ))}
        </select>
        <input className="search" placeholder="Search coin…" value={q} onChange={(e) => setQ(e.target.value)} />
        <span className="muted small">
          Last 15 min (filtered): <b className="up">{usd(sum.b)}</b> whale buys / <b className="down">{usd(sum.s)}</b> whale sells
        </span>
      </div>
      {list.length === 0 ? (
        <div className="empty">No whale trades yet. They appear here the moment a single trade crosses a coin's whale size.</div>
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
                  <td className="left"><b>{w.symbol.replace(/USDT$/, "")}</b></td>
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
    </div>
  );
}
