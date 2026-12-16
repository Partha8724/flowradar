import { useEffect, useState } from "react";
import { apiGet } from "../api";
import { price, time, usd } from "../format";
import type { WhaleEvent } from "../types";
import CoinIcon from "./CoinIcon";
import { Paywall, TrialOrPro } from "./Billing";
import { Icon } from "./Icon";

/** Poll a public preview endpoint. The server decides the delay and the number of rows. */
function usePreview<T>(path: string, everyMs = 30_000): T | null | "error" {
  const [d, setD] = useState<T | null | "error">(null);
  useEffect(() => {
    let stop = false;
    const load = () => apiGet<T>(path).then((j) => !stop && setD(j)).catch(() => !stop && setD((x) => (x && x !== "error" ? x : "error")));
    load();
    const iv = window.setInterval(load, everyMs);
    return () => { stop = true; window.clearInterval(iv); };
  }, [path, everyMs]);
  return d;
}

interface WhalePreview { delay_min: number; limit: number; items: WhaleEvent[] }
interface ForexRow { symbol: string; name: string; category: string; price: number }
interface ForexPreview { delay_min: number; as_of: number | null; symbols: ForexRow[] }

/** Free visitors: the last few whale trades, at least 15 minutes old, with one upgrade button. */
export function WhalesPreview() {
  const d = usePreview<WhalePreview>("/api/preview/whales");
  const delay = d && d !== "error" ? d.delay_min : 15;
  return (
    <section className="card preview">
      <div className="previewhead">
        <span className="row"><Icon name="lock" /> <b>Delayed {delay} min.</b> Live feed in Lite and Pro.</span>
        <TrialOrPro small />
      </div>
      {d === null ? <div className="skel" style={{ height: 220 }} /> : d === "error" ? <p className="muted">The preview could not load. Try again in a minute.</p>
        : d.items.length === 0 ? <p className="muted">No whale trades older than {delay} minutes yet. They appear here once the server has been running a little longer.</p> : (
        <div className="wlist">
          {d.items.map((w) => (
            <div key={`${w.time}-${w.symbol}-${w.usd}`} className={`wrow ${w.side === "BUY" ? "buy" : "sell"}`}>
              <span className="muted">{time(w.time)}</span>
              <span className="row" style={{ gap: 8 }}><CoinIcon base={w.symbol.replace(/USDT$/, "")} size={18} /><b>{w.symbol.replace(/USDT$/, "")}</b></span>
              <span className={w.side === "BUY" ? "up" : "down"}>{w.side === "BUY" ? "Bought" : "Sold"}</span>
              <b>{usd(w.usd)}</b>
              <span className="muted">at {price(w.price)}</span>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

/** Free visitors: forex and metal prices from 15 minutes ago; order flow stays behind one "Unlock with Pro" card. */
export function ForexPreview() {
  const d = usePreview<ForexPreview>("/api/preview/forex");
  const delay = d && d !== "error" ? d.delay_min : 15;
  return (
    <>
      <section className="card preview">
        <div className="previewhead">
          <span className="row"><Icon name="lock" /> <b>Prices delayed {delay} min{d && d !== "error" && d.as_of ? `, as of ${time(d.as_of)}` : ""}.</b></span>
        </div>
        {d === null ? <div className="skel" style={{ height: 200 }} /> : d === "error" ? <p className="muted">The preview could not load. Try again in a minute.</p>
          : d.symbols.length === 0 ? <p className="muted">Delayed prices appear here {delay} minutes after the server starts collecting them.</p> : (
          <div className="tablewrap">
            <table className="grid">
              <thead><tr><th className="left">Symbol</th><th className="left">Name</th><th>Price, {delay} min ago</th></tr></thead>
              <tbody>
                {d.symbols.map((s) => (
                  <tr key={s.symbol} style={{ cursor: "default" }}>
                    <td className="left"><b>{s.symbol}</b></td>
                    <td className="left muted">{s.name}</td>
                    <td className="num">{price(s.price)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      <div className="blurlock">
        <div className="blurbg" aria-hidden>
          {Array.from({ length: 6 }, (_, i) => <div key={i} className="blurbar" style={{ width: `${55 + ((i * 37) % 40)}%` }} />)}
        </div>
        <div className="blurcard"><Paywall feature="forex" title="Unlock with Pro: live order flow, buy and sell pressure, gold vs Binance" compact /></div>
      </div>
    </>
  );
}
