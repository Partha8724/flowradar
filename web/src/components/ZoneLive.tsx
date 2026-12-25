import { useEffect, useRef, useState } from "react";
import { addRule, cannotAdd, currentPlan, useAlertRules } from "../alertRules";
import { notify } from "../alerts";
import { price, usd } from "../format";
import { zoneSignal, type Win, type ZoneAnswer, type ZoneDef, type ZoneFlow } from "../zones";
import ZonePositions from "./ZonePositions";

const WINS: [Win, string][] = [["1m", "Last minute"], ["5m", "5 minutes"], ["1h", "1 hour"]];
const count = (n: number) => n.toLocaleString("en-US");
const TELL = "fr.zoneTell";

/** What the numbers say, in a few plain words. */
export function zoneSays(z: ZoneFlow, w: Win): string {
  const s = z.win[w], all = s.buy + s.sell;
  if (!s.trades || !all) return z.last ? "No trades here in this time." : "The price has not been here in the last hour.";
  const b = s.buy / all;
  return b >= 0.6 ? "Buyers are stronger here." : b <= 0.4 ? "Sellers are stronger here." : "Buyers and sellers are about even here.";
}

/** Every zone of the chart with the trades happening inside it right now. */
export default function ZoneLive({ d, zones, title = "Live zones" }: { d: ZoneAnswer | null; zones: ZoneDef[]; title?: string }) {
  const [win, setWin] = useState<Win>("5m");
  const [tell, setTell] = useState(() => { try { return localStorage.getItem(TELL) === "1"; } catch { return false; } });
  const [msg, setMsg] = useState("");
  const [more, setMore] = useState(false);
  const { rules } = useAlertRules();
  const was = useRef<{ sym: string; keys: Set<string> } | null>(null);
  useEffect(() => { // ring when the price walks into a zone (never for the zone it is already in at the start)
    if (!d) return;
    const inside = new Set(zones.filter((_, i) => d.zones[i]?.inside).map((z) => z.key));
    const old = was.current;
    was.current = { sym: d.symbol, keys: inside };
    if (!tell || !old || old.sym !== d.symbol) return;
    zones.forEach((z) => {
      const sig = zoneSignal(d.zones[zones.indexOf(z)]?.pos?.["5m"]);
      if (inside.has(z.key) && !old.keys.has(z.key)) notify({ kind: z.kind === "up" ? "buy" : z.kind === "down" ? "sell" : "info", title: `${coin(d.symbol)} ENTERED ${z.label.toUpperCase()}`, body: `Price ${price(d.price)}, zone ${price(z.lo)} to ${price(z.hi)}.${sig ? ` ${sig.text} (estimate, last 5 minutes).` : ""}`, href: location.hash || "#/" });
    });
  }, [d, zones, tell]);
  if (!d || !zones.length) return null;
  const near = zones.map((z, i) => ({ z, f: d.zones[i] })).filter((x) => x.f);
  const bell = (z: ZoneDef) => {
    const p = currentPlan(), above = z.lo > d.price;
    const why = cannotAdd(rules, p.tier, d.symbol, p.freeCoins, p.paid);
    if (why) { setMsg(why); return; }
    const at = Number((above ? z.lo : z.hi).toPrecision(8));
    addRule({ kind: above ? "above" : "below", symbol: d.symbol, value: at, dir: "any", repeat: false });
    setMsg(`Alert set: ${coin(d.symbol)} ${above ? "above" : "below"} ${price(at)}.`);
  };
  return (
    <section className="card zlive">
      <div className="row between wrap" style={{ gap: 10 }}>
        <h2 className="learnh" style={{ margin: 0 }}><i className="zdot" aria-hidden="true" />{title}</h2>
        <div className="seg" role="group" aria-label="Time">{WINS.map(([k, l]) => <button key={k} className={win === k ? "on" : ""} aria-pressed={win === k} onClick={() => setWin(k)}>{l}</button>)}</div>
      </div>
      <ul className="zlist">
        {(more ? near : near.slice(0, 5)).map(({ z, f }) => {
          const s = f.win[win], all = s.buy + s.sell, top = Math.max(1, ...f.bars.map(([a, b]) => a + b));
          const away = f.inside ? 0 : d.price < z.lo ? z.lo / d.price - 1 : z.hi / d.price - 1;
          return (
            <li key={z.key} className={`zrow ${f.inside ? "in" : ""}`}>
              <div className="row between" style={{ gap: 10 }}>
                <span className="zname"><span className={z.kind === "up" ? "tags" : z.kind === "down" ? "tagr" : z.kind === "warn" ? "tagg" : "tagp"}>{z.label}</span> <b className="num">{price(z.lo)} to {price(z.hi)}</b></span>
                {f.inside ? <b className="zin">Price is here</b> : <span className="zaway"><small className="muted num">{away > 0 ? "+" : ""}{(away * 100).toFixed(2)}%</small><button className="small" onClick={() => bell(z)} aria-label={`Alert me at ${z.label} ${price(z.lo)}`} title="Alert me when the price gets here">Alert me</button></span>}
              </div>
              {s.trades > 0 && <div className="znums">
                <span><b className="num">{count(s.trades)}</b><small>trades in total</small></span>
                <span><b className="num">{usd(all)}</b><small>total volume</small></span>
                <span><b className="num up">{usd(s.buy)}</b><small>{s.buys === null ? "bought" : `${count(s.buys)} buys`}</small></span>
                <span><b className="num down">{usd(s.sell)}</b><small>{s.sells === null ? "sold" : `${count(s.sells)} sells`}</small></span>
              </div>}
              <ZonePositions p={f.pos?.[win]} />
              {all > 0 && <div className="zbar" aria-hidden="true"><i style={{ flexGrow: s.buy / all * 100 }} /><i style={{ flexGrow: s.sell / all * 100 }} /></div>}
              <div className="row between small" style={{ gap: 12, alignItems: "flex-end" }}>
                <span className="muted">{zoneSays(f, win)}{f.visits > 1 ? ` Came back ${f.visits} times in the hour.` : ""}{f.whales > 0 ? ` ${count(f.whales)} whale trade${f.whales === 1 ? "" : "s"}.` : ""}
                  {f.wait && f.wait[0] + f.wait[1] > 0 ? ` Waiting orders: ${usd(f.wait[0])} to buy, ${usd(f.wait[1])} to sell.` : ""}</span>
                {f.last !== null && <svg className="zspark" viewBox="0 0 90 26" role="img" aria-label="Volume in this zone over the last hour">
                  {f.bars.map(([a, b], i) => { const h = ((a + b) / top) * 26; return h > 0 ? <g key={i}><rect x={i * 3} y={26 - h} width={2.2} height={h} fill="var(--down)" /><rect x={i * 3} y={26 - (a / top) * 26} width={2.2} height={(a / top) * 26} fill="var(--up)" /></g> : null; })}
                </svg>}
              </div>
            </li>
          );
        })}
      </ul>
      {near.length > 5 && <button className="small" style={{ justifySelf: "start" }} aria-expanded={more} onClick={() => setMore(!more)}>{more ? "Show fewer" : `Show all ${near.length} zones`}</button>}
      <div className="row wrap" style={{ gap: 12 }}>
        <label className="chk small"><input type="checkbox" checked={tell} onChange={(e) => { setTell(e.target.checked); try { localStorage.setItem(TELL, e.target.checked ? "1" : "0"); } catch { /* ignore */ } }} /> Ring when the price enters a zone (while this page is open)</label>
        {msg && <span className="small" role="status">{msg}</span>}
      </div>
      <p className="small muted" style={{ margin: 0 }}>Binance spot and futures together, updated every 2 seconds{d.minutes < 60 ? `. Counting for ${d.minutes} minute${d.minutes === 1 ? "" : "s"} so far` : ""}. Exchanges publish trades, not people: one person can make many trades. Support and resistance are measured in a thin band around the price.</p>
    </section>
  );
}
const coin = (s: string) => s.replace(/USDT$/, "");
