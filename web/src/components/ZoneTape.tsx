import {useState} from "react";
import type {Win, ZoneAnswer, ZoneDef} from "../zones";
import {price, usd} from "../format";

const count=(v:number|null|undefined)=>v==null?"—":v.toLocaleString("en-US");
const clock=(ms:number)=>new Date(ms).toISOString().slice(11,19);
export default function ZoneTape({data,zones,win,change}:{data:ZoneAnswer|null;zones:ZoneDef[];win:Win;change:(value:Win)=>void}){
  const [pin,select]=useState("");
  if(!data || !zones.length)return <div className="zoneTape muted">Zone counts unavailable · waiting for a fresh reading</div>;
  const key=(z:ZoneDef)=>[z.key,z.lo,z.hi].join("/");
  const pinned=zones.findIndex(z=>key(z)===pin);
  const inside=data.zones.findIndex(z=>z.inside);
  const gap=(x:ZoneDef)=>Math.max(x.lo-data.price,data.price-x.hi,0);
  const auto=inside>=0?inside:zones.reduce((best,z,j)=>gap(z)<gap(zones[best])?j:best,0);
  const i=pinned>=0?pinned:auto, f=data.zones[i];
  if(!f)return null;
  const s=f.win[win],p=f.pos?.[win];
  const ratio=s.buys!=null && s.sells!=null && s.trades>0?100*s.buys/s.trades:null;
  const label=(a:ZoneDef)=>a.label+" · "+price(a.lo)+" – "+price(a.hi);
  return <section className="zoneTape" aria-label="Zone trade counts">
    <div className="ztTop">
      <select value={pinned>=0?pin:""} aria-label="Follow a price zone" onChange={e=>select(e.target.value)}>
        <option value="">{inside>=0?"Inside":"Nearest"} · {label(zones[auto])}</option>
        {zones.map((a,j)=><option key={j} value={key(a)}>Pin · {label(a)}</option>)}
      </select>
      <div className="seg">{(["1m","5m","1h"] as Win[]).map(w=><button key={w} className={w===win?"on":""} aria-pressed={win===w} onClick={()=>change(w)}>{w}</button>)}</div>
    </div>
    <div className="ztCells">
      <div>▲ Buy trades <strong>{count(s.buys)}</strong><small>{usd(s.buy)}</small></div>
      <div>▼ Sell trades <strong>{count(s.sells)}</strong><small>{usd(s.sell)}</small></div>
      {p?<><div>▲ Long pressure <strong>{count(p.long_pressure)}</strong><small>Est. trades</small></div>
      <div>▼ Short pressure <strong>{count(p.short_pressure)}</strong><small>Est. trades</small></div></>:
      <div className="ztUnavailable">{data.positions==="locked"?<a href="#/pricing">Long & short pressure · Pro or trial</a>:"Awaiting futures position data"}</div>}
    </div>
    {ratio!==null && <div className="ztRatio" role="img" aria-label={ratio.toFixed(1)+"% buy trades"}><div style={{width:ratio+"%"}}/></div>}
    <details><summary>{pinned>=0?(f.inside?"Pinned · inside":"Pinned · outside"):"Auto"} · {ratio!==null?ratio.toFixed(1)+"% buys":"Side split unavailable"} · {clock(data.now)} UTC {data.oi_time?"· OI "+clock(data.oi_time):""}</summary>
      Buy and sell counts combine aggressive trades across available spot and futures feeds. The bar shows the share of buys by count. A second spanning multiple prices is split by price range. One trader can make many trades. Long and short pressure count futures buys and sells during intervals of rising open interest (OI). These estimates cannot identify individual positions. Counts refresh every second while visible. OI updates separately. A dash means missing data.
    </details>
  </section>;
}
