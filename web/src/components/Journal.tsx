import {breakdown} from "../deskMath";
import "./desk.css";
import { useCallback, useEffect, useState } from "react";
import { ApiError, apiGet } from "../api";
import { Paywall } from "./Billing";
import { price, usd } from "../format";
import type { Market } from "../types";

export interface Trip { symbol: string; side: "LONG" | "SHORT"; opened: number; closed: number | null; fills: number; flags: string[]; entry: number; exit: number | null; max_usd: number; gross: number; fees: number; net: number }
export interface JournalSummary {
  trips: number; closed: number; open: number; wins: number; losses: number; win_rate: number | null;
  net_usd: number; fees_usd: number; avg_win: number | null; avg_loss: number | null;
  flags: { key: string; text: string; count: number }[]; flagged_net_usd: number;
}
interface JournalResp { summary: JournalSummary; trips: Trip[]; flag_text: Record<string, string>; days: number; fills: number; mode: string; symbols: string[]; complete?: boolean }

/** One plain sentence about the period. */
export function journalHeadline(s: JournalSummary, days: number): string {
  const last = days === 1 ? "the last day" : `the last ${days} days`;
  if (!s.closed) return s.open ? `No closed trades in ${last}, ${s.open} still open.` : `No trades in ${last}.`;
  const wr = s.win_rate === null ? "" : `, won ${Math.round(s.win_rate * 100)}%`;
  return `${s.closed} closed trade${s.closed === 1 ? "" : "s"} in ${days} day${days === 1 ? "" : "s"}${wr}, ${s.net_usd >= 0 ? "made" : "lost"} ${usd(Math.abs(s.net_usd))} after ${usd(s.fees_usd)} in fees.`;
}

const day = (ms: number) => new Date(ms).toLocaleString("en-GB", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });

export default function Journal() {
  const [market, setMarket] = useState<Market>("futures");
  const [days, setDays] = useState(7);
  const [j, setJ] = useState<JournalResp | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [locked, setLocked] = useState(false);
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => {
    setBusy(true); setErr(null);
    try {
      setJ(await apiGet<JournalResp>(`/api/trade/journal?market=${market}&days=${days}`));
    } catch (e) {
      if (e instanceof ApiError && e.status === 402) setLocked(true);
      else setErr(String((e as Error).message));
    }
    setBusy(false);
  }, [market, days]);
  useEffect(() => { load(); }, [load]);
  if (locked) return <Paywall feature="data" compact title="Your trade journal" />;
  return (
    <section className="card" style={{ marginTop: 12 }}>
      <div className="row between">
        <h3>Trade journal</h3>
        <div className="row" style={{ gap: 8 }}>
          <div className="seg">{(["futures", "spot"] as Market[]).map((m) => <button key={m} className={market === m ? "on" : ""} onClick={() => setMarket(m)}>{m === "spot" ? "Spot" : "Futures"}</button>)}</div>
          <select value={days} onChange={(e) => setDays(Number(e.target.value))}>{[1, 3, 7].map((d) => <option key={d} value={d}>{d} day{d > 1 ? "s" : ""}</option>)}</select>
          <button className="small" disabled={busy} onClick={load}>{busy ? "Reading…" : "Refresh"}</button>
        </div>
      </div>
      <div className="muted small">Built from your own Binance fills (Binance shares the last 7 days). Positions opened before that are left out.{j?.complete === false ? " You traded a lot, so not every fill could be read; some trades may be missing." : ""}</div>
      {err ? <div className="down small">{err}</div> : !j ? <div className="muted small">Reading your trades…</div> : (
        <>
          <p className="small"><b>{journalHeadline(j.summary, j.days)}</b></p>
          <Performance trips={j.trips}/>
          {j.summary.flags.length > 0 && (
            <ul className="small" style={{ paddingLeft: 18 }}>
              {j.summary.flags.map((f) => <li key={f.key}>{f.text}: <b>{f.count}</b></li>)}
              <li className="muted">Flagged trades together: <span className={j.summary.flagged_net_usd >= 0 ? "up" : "down"}>{usd(j.summary.flagged_net_usd, true)}</span></li>
            </ul>
          )}
          {j.trips.length > 0 && (
            <div className="tablewrap"><table className="grid mini"><thead><tr><th className="left">Opened</th><th className="left">Coin</th><th>Side</th><th>Entry</th><th>Exit</th><th>Size</th><th>Net</th><th className="left">Flags</th></tr></thead><tbody>
              {j.trips.slice(0, 100).map((t, i) => (
                <tr key={i}>
                  <td className="left muted">{day(t.opened)}</td>
                  <td className="left"><b>{t.symbol.replace(/USDT$/, "")}</b></td>
                  <td className={t.side === "LONG" ? "up" : "down"}>{t.side === "LONG" ? "Long" : "Short"}</td>
                  <td className="num">{price(t.entry)}</td>
                  <td className="num">{t.exit ? price(t.exit) : <span className="muted">open</span>}</td>
                  <td className="num">{usd(t.max_usd)}</td>
                  <td className={`num ${t.net >= 0 ? "up" : "down"}`}>{t.closed ? usd(t.net, true) : "—"}<div className="sub">fees {usd(t.fees)}</div></td>
                  <td className="left small">{t.flags.map((k) => j.flag_text[k] || k).join("; ")}</td>
                </tr>
              ))}
            </tbody></table></div>
          )}
        </>
      )}
    </section>
  );
}

function Performance({trips}:{trips:Trip[]}){
  const [tags,tag]=useState<Record<string,{strategy:string;regime:string}>>({});
  const groups=(field:"strategy"|"regime")=>{
    const values=new Map<string,{count:number;net:number}>();
    for(const t of trips){
      const label=tags[t.symbol+"/"+t.side+"/"+t.opened]?.[field]?.trim();
      if(!label||!t.closed)continue;
      const v=values.get(label)||{count:0,net:0};
      values.set(label,{count:v.count+1,net:v.net+t.net});
    }
    return Array.from(values).sort((a,b)=>b[1].net-a[1].net).map(([name,v])=>
      <div className="deskLine" key={name}><b>{name} · {v.count} trades</b><span>{usd(v.net,true)}</span></div>);
  };
  const a=breakdown(trips);
  if(!a.daily.length)return null;
  return <div className="deskPanel">
    <h3>Closed trades · UTC</h3>
    <div className="deskDays">{a.daily.map(([d,v])=><div key={d} className={v>=0?"up":"down"}><small>{d}</small><b>{usd(v,true)}</b></div>)}</div>
    <div className="deskTiles">
      <article className="deskTile"><small>Peak to trough · closed P&amp;L</small><strong>{usd(a.dd)}</strong><small>Longest losing streak · {a.worst}</small></article>
      <article className="deskTile"><small>Average win / average loss</small><strong>{a.payoff==null?"—":a.payoff.toFixed(2)+"×"}</strong><small>Realized payoff after fees</small></article>
      <article className="deskTile"><small>Entry hours · net</small>
        {a.hours.length>1?<><b>Best · {a.hours[0][0]} · {usd(a.hours[0][1],true)}</b><b>Worst · {a.hours[a.hours.length-1][0]} · {usd(a.hours[a.hours.length-1][1],true)}</b></>:<span>One hour sampled</span>}
      </article>
      <article className="deskTile"><small>Net by market pair</small>{a.symbols.map(([s,v])=><div key={s} className="deskLine"><b>{s}</b><span className={v>=0?"up":"down"}>{usd(v,true)}</span></div>)}</article>
    </div>
    <small>Calendar uses exit date. Only days with closed trades appear. Exchange fills do not identify the strategy.</small>
    <details>
      <summary>Compare strategies and market conditions</summary>
      <p className="small muted">Tag closed positions below. Summaries use tagged results only. Tags stay in this session and disappear when you leave.</p>
      <div className="deskTiles">
        <article className="deskTile"><strong>Strategy</strong>{groups("strategy")}</article>
        <article className="deskTile"><strong>Market condition</strong>{groups("regime")}</article>
      </div>
      {trips.filter(t=>t.closed).map(t=>{
        const k=t.symbol+"/"+t.side+"/"+t.opened;
        const v=tags[k]||{strategy:"",regime:""};
        return <div key={k} className="deskRow" style={{marginTop:8}}>
          <small>{day(t.opened)} · {t.symbol} · {t.side} · {usd(t.net,true)}</small>
          <input aria-label={"Strategy "+k} maxLength={40} placeholder="Strategy" value={v.strategy} onChange={e=>tag({...tags,[k]:{...v,strategy:e.target.value}})}/>
          <select aria-label={"Regime "+k} value={v.regime} onChange={e=>tag({...tags,[k]:{...v,regime:e.target.value}})}>
            <option value="">Condition</option>{["Uptrend","Downtrend","Range","Volatile"].map(x=><option key={x}>{x}</option>)}
          </select>
        </div>
      })}
    </details>
  </div>
}
