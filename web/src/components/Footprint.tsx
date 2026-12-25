import { useEffect, useState } from "react";
import { apiGet } from "../api";
import { price, usd } from "../format";
import type { useZoneFlow, Win } from "../zones";

interface Answer { symbol: string; window: Win; minutes: number; rows: [number, number, number, number, number, number][] } // lo, hi, buys, buy$, sells, sell$
const SAYS: Record<Win, string> = { "1m": "this minute", "5m": "last 5 minutes", "1h": "last hour" };

/** Buys and sells at each price inside one zone, the zone the price is in unless another is picked. */
export default function Footprint({ symbol, flow, win }: { symbol: string; flow: ReturnType<typeof useZoneFlow>; win: Win }) {
  const { d, zones } = flow;
  const [key, setKey] = useState("");
  const [r, setR] = useState<{ q: string; a: Answer } | null>(null);
  const px = d?.price ?? 0;
  const near = [...zones].sort((a, b) => dist(a, px) - dist(b, px));
  const z = zones.find((x) => x.key === key) ?? near[0];
  const q = z ? `${symbol}?lo=${Number(z.lo.toPrecision(10))}&hi=${Number(z.hi.toPrecision(10))}&w=${win}` : "";
  useEffect(() => {
    if (!q) return;
    let gone = false;
    const load = () => { if (document.visibilityState !== "hidden") apiGet<Answer>(`/api/footprint/${q}`).then((a) => { if (!gone) setR({ q, a }); }).catch(() => { /* the chart above says what is wrong */ }); };
    load();
    const iv = window.setInterval(load, 2000);
    return () => { gone = true; window.clearInterval(iv); };
  }, [q]);
  if (!z) return null;
  const a = r?.q === q ? r.a : null;
  const top = Math.max(1, ...(a?.rows.map((x) => Math.max(x[3], x[5])) ?? []));
  const most = Math.max(0, ...(a?.rows.map((x) => x[3] + x[5]) ?? []));
  return (
    <section className="card foot">
      <h2 className="learnh" style={{ margin: 0 }}>Footprint: buys and sells at each price</h2>
      <div className="zpicks small" role="group" aria-label="Zone">
        {near.map((x) => <button key={x.key} className={x.key === z.key ? "on" : ""} aria-pressed={x.key === z.key} onClick={() => setKey(x.key)}>{x.label} {price(x.lo)}</button>)}
      </div>
      {!a ? <p className="muted">Loading.</p> : most === 0 ? <p className="muted">No trades in this zone in the {SAYS[win]}.</p> : (
        <table className="foottable">
          <thead><tr><th>Sells</th><th>Price</th><th>Buys</th></tr></thead>
          <tbody>
            {a.rows.map(([lo, hi, nb, buy, ns, sell]) => (
              <tr key={lo} className={buy + sell === most ? "poc" : ""}>
                <td className="s"><i style={{ width: `${(sell / top) * 100}%` }} /><span className="num">{ns ? <>{usd(sell)} <small>{ns.toLocaleString("en-US")}</small></> : ""}</span></td>
                <th className="num">{price((lo + hi) / 2)}</th>
                <td className="b"><i style={{ width: `${(buy / top) * 100}%` }} /><span className="num">{nb ? <>{usd(buy)} <small>{nb.toLocaleString("en-US")}</small></> : ""}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {a && <p className="small muted" style={{ margin: 0 }}>Money, then number of trades, for the {SAYS[win]}{a.minutes < (win === "1h" ? 60 : win === "5m" ? 5 : 1) ? ` (counting for ${a.minutes} minute${a.minutes === 1 ? "" : "s"} so far)` : ""}. The outlined row traded the most.</p>}
    </section>
  );
}
const dist = (z: { lo: number; hi: number }, p: number) => (p < z.lo ? z.lo - p : p > z.hi ? p - z.hi : 0);
