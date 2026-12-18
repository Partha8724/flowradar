import { useEffect, useState } from "react";
import { ApiError, apiGet } from "../api";
import { Paywall } from "./Billing";
import { price, time, usd } from "../format";

export interface Liqs { long_1h: number; short_1h: number; long_24h: number; short_24h: number; oldest: number | null; from?: number; sampled?: boolean; count: number }
export interface Derivs {
  symbol: string; time: number; source?: string; price?: number; funding?: number; next_funding?: number;
  oi_usd?: number; oi_chg_24h?: number | null; liquidations?: Liqs | null; liq_source?: string;
  ladder?: { leverage: number; long_liq: number; short_liq: number }[]; error?: string;
}

/** "0.0100% per 8h, longs pay shorts" from a funding rate like 0.0001. */
export function fundingText(f: number): string {
  const who = f > 0 ? "longs pay shorts" : f < 0 ? "shorts pay longs" : "nobody pays";
  return `${(f * 100).toFixed(4)}% per 8h, ${who}`;
}

/** Funding over a day (3 payments) as a yearly percent, the way it's usually compared. */
export function fundingYearly(f: number): number {
  return Math.round(f * 3 * 365 * 10000) / 100;
}

export default function FuturesData({ symbol }: { symbol: string }) {
  const [d, setD] = useState<Derivs | null>(null);
  const [locked, setLocked] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    let off = false;
    setD(null); setLocked(false); setErr(null);
    const load = () => apiGet<Derivs>(`/api/derivs/${symbol}`)
      .then((r) => { if (!off) { setD(r); setErr(null); } })
      .catch((e) => { if (off) return; if (e instanceof ApiError && e.status === 402) setLocked(true); else setErr(String(e.message)); });
    load();
    const iv = setInterval(load, 60_000);
    return () => { off = true; clearInterval(iv); };
  }, [symbol]);
  if (locked) return <Paywall feature="positions" compact title="Funding, open interest and liquidations" />;
  const lq = d?.liquidations;
  return (
    <section className="card">
      <h3>Futures data {d?.source && <span className="muted small">from {d.source}</span>}</h3>
      {err ? <div className="down small">{err}</div> : !d ? <div className="muted small">Loading…</div> : d.error && d.funding === undefined ? <div className="muted small">{d.error}</div> : (
        <>
          <table className="grid mini"><tbody>
            {d.funding !== undefined && <tr><td className="left">Funding</td><td className={`num ${d.funding > 0 ? "up" : d.funding < 0 ? "down" : ""}`}>{fundingText(d.funding)}<div className="sub">≈ {fundingYearly(d.funding)}% a year{d.next_funding ? `, next at ${time(d.next_funding)}` : ""}</div></td></tr>}
            {d.oi_usd ? <tr><td className="left">Open interest</td><td className="num">{usd(d.oi_usd)}{typeof d.oi_chg_24h === "number" && <div className={`sub ${d.oi_chg_24h >= 0 ? "up" : "down"}`}>{d.oi_chg_24h >= 0 ? "+" : ""}{(d.oi_chg_24h * 100).toFixed(1)}% in 24h</div>}</td></tr> : null}
            {lq && lq.count > 0 && (
              <tr><td className="left">Liquidated<div className="sub">{d.liq_source}{(lq.from ?? lq.oldest) ? `, since ${time((lq.from ?? lq.oldest) as number)}` : ""}{lq.sampled ? ", at least" : ""}</div></td>
                <td className="num"><span className="down">{usd(lq.long_24h)} longs</span> · <span className="up">{usd(lq.short_24h)} shorts</span><div className="sub">last hour: {usd(lq.long_1h)} / {usd(lq.short_1h)}</div></td></tr>
            )}
          </tbody></table>
          {d.ladder && d.price ? (
            <>
              <div className="muted small" style={{ marginTop: 8 }}>If you opened now at {price(d.price)}, you'd be liquidated near (approximate, before fees):</div>
              <table className="grid mini"><thead><tr><th className="left">Leverage</th><th>Long</th><th>Short</th></tr></thead><tbody>
                {d.ladder.map((l) => <tr key={l.leverage}><td className="left">{l.leverage}x</td><td className="num down">{price(l.long_liq)}</td><td className="num up">{price(l.short_liq)}</td></tr>)}
              </tbody></table>
            </>
          ) : null}
          <div className="muted small" style={{ marginTop: 6 }}>Data, not advice.</div>
        </>
      )}
    </section>
  );
}
