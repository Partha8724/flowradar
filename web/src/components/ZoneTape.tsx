import {useLanguage} from "../assamese";
import {zoneId as key,follow} from "../levelMap";
import type {Win, ZoneAnswer, ZoneDef} from "../zones";
import {price, usd} from "../format";

const count=(v:number|null|undefined)=>v==null?"—":v.toLocaleString("en-US");
const clock=(ms:number)=>new Date(ms).toISOString().slice(11,19);
export default function ZoneTape({data,zones,win,change,pin,select}:{pin:string;select:(s:string)=>void;data:ZoneAnswer|null;zones:ZoneDef[];win:Win;change:(value:Win)=>void}){

  const {lang,tr}=useLanguage();
  if(!data || !zones.length)return <div className="zoneTape muted">{tr("Zone counts unavailable · waiting for a fresh reading")}</div>;

  const pinned=zones.findIndex(z=>key(z)===pin);
  const inside=data.zones.findIndex(z=>z.inside);
  const auto=follow(zones,data);
  const i=pinned>=0?pinned:auto, f=data.zones[i];
  if(!f)return null;
  const s=f.win[win],p=f.pos?.[win];
  const ratio=s.buys!=null && s.sells!=null && s.trades>0?100*s.buys/s.trades:null;
  const label=(a:ZoneDef)=>tr(a.label)+" · "+price(a.lo)+" – "+price(a.hi);
  return <section lang={lang==="অসমীয়া"?"as":"en"} className="zoneTape" aria-label={tr("Zone trade counts")}>
    <div className="ztTop">
      <select value={pinned>=0?pin:""} aria-label={tr("Follow a price zone")} onChange={e=>select(e.target.value)}>
        <option value="">{inside>=0?tr("Inside"):tr("Nearest")} · {label(zones[auto])}</option>
        {zones.map((a,j)=><option key={j} value={key(a)}>{tr("Pin")} · {label(a)}</option>)}
      </select>
      <div className="seg">{(["1m","5m","1h"] as Win[]).map(w=><button key={w} className={w===win?"on":""} aria-pressed={win===w} onClick={()=>change(w)}>{w}</button>)}</div>
    </div>
    <div className="ztCells">
      <div>▲ {tr("Buy trades")} <strong>{count(s.buys)}</strong><small>{usd(s.buy)}</small></div>
      <div>▼ {tr("Sell trades")} <strong>{count(s.sells)}</strong><small>{usd(s.sell)}</small></div>
      {p?<><div>▲ {tr("Long pressure")} <strong>{count(p.long_pressure)}</strong><small>{tr("Est. trades")}</small></div>
      <div>▼ {tr("Short pressure")} <strong>{count(p.short_pressure)}</strong><small>{tr("Est. trades")}</small></div></>:
      <div className="ztUnavailable">{data.positions==="locked"?<a href="#/pricing">{tr("Long & short pressure · Pro or trial")}</a>:tr("Awaiting futures position data")}</div>}
    </div>
    {ratio!==null && <div className="ztRatio" role="img" aria-label={ratio.toFixed(1)+tr("% buy trades")}><div style={{width:ratio+"%"}}/></div>}
    <details><summary>{pinned>=0?(f.inside?tr("Pinned · inside"):tr("Pinned · outside")):tr("Auto")} · {ratio!==null?ratio.toFixed(1)+tr("% buys"):tr("Side split unavailable")} · {clock(data.now)} UTC {data.oi_time?"· OI "+clock(data.oi_time):""}</summary>
      {tr("Buy and sell counts combine aggressive trades across available spot and futures feeds. The bar shows the share of buys by count. A second spanning multiple prices is split by price range. One trader can make many trades. Long and short pressure count futures buys and sells during intervals of rising open interest (OI). These estimates cannot identify individual positions. Counts refresh every second while visible. OI updates separately. A dash means missing data.")}
    </details>
  </section>;
}
