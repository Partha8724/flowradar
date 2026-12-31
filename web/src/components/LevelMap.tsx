import {useLanguage} from "../assamese";
import {useState} from "react";
import {price,usd} from "../format";
import {evidence,follow,nextLevels,zoneId} from "../levelMap";
import type {Win,ZoneAnswer,ZoneDef} from "../zones";
import "./LevelMap.css";

const choices=["Large trades","Est. longs","Est. shorts","Waiting orders","Trade value"];
const money=(n?:number)=>n==null?"—":usd(n);
const span=(z:ZoneDef)=>price(z.lo)+" – "+price(z.hi);
type Props={data:ZoneAnswer|null;zones:ZoneDef[];win:Win;pin:string;select:(p:string)=>void;compact?:boolean};
export default function LevelMap({data,zones,win,pin,select,compact}:Props){
  const {tr,lang,language}=useLanguage();
  const [sort,order]=useState(0),[expand,more]=useState(false);
  if(!data||!zones.length||data.zones.length!==zones.length)return null;
  const selected = zones.findIndex(z=>zoneId(z)===pin);
  const active=selected>=0?selected:follow(zones,data);
  const rows=zones.map((z,i)=>{
    const f=data.zones[i],s=f.win[win],p=f.pos?.[win],large=f.large?.[win],a=evidence(data,f,win);
    const longs=a.oi?p?.new_long:undefined,shorts=a.oi?p?.new_short:undefined;
    const values=[large?large[0]+large[1]:undefined,longs,shorts,f.wait?f.wait[0]+f.wait[1]:undefined,s.buy+s.sell];
    return {i,z,f,s,p,large,a,longs,shorts,values};
  });
  const {z,a,f}=rows[active],{above,below}=nextLevels(zones,z);
  const best=(k:number)=>rows.filter(r=>(r.values[k]??0)>0).sort((x,y)=>y.values[k]!-x.values[k]!)[0];
  const ranking = rows.slice().sort((x,y)=>(y.values[sort]??-1)-(x.values[sort]??-1)||x.i-y.i);
  const focus=(i:number)=>{select(zoneId(zones[i]));};
  const state=!a.live?"Waiting for fresh trades":!f.inside?"Price outside level":a.bias>0?"Upward pressure":a.bias<0?"Downward pressure":"Wait for agreement";
  return <section lang={lang==="অসমীয়া"?"as":"en"} className={"levelMap"+(compact?" lmMini":"")} aria-label={tr("Live level analysis")}>
    <div className="lmHeader"><b>{tr("Level map")} · {win}</b><button lang="as" aria-pressed={lang==="অসমীয়া"} onClick={()=>language(lang==="অসমীয়া"?"English":"অসমীয়া")}>{lang==="অসমীয়া"?"English":"অসমীয়া"}</button><button onClick={()=>select("")} aria-pressed={selected<0}>{tr("Follow price")}</button></div>
    <div className="lmRead">
      <strong className={a.bias>0?"lmGreen":a.bias<0?"lmRed":""}>{tr(state)}</strong>
      <span>#{active+1} {tr(z.label)} · {span(z)}</span>
      <div className="lmChecks">{a.checks.map(c=><span key={tr(c.name)} className={c.v===1?"lmGreen":c.v===-1?"lmRed":""}>{c.v==null?"—":c.v>0?"▲":c.v<0?"▼":"≈"} {c.name}</span>)}</div>
      <div className="lmPaths">
        <span>{tr("Above")} <b>{price(z.hi)}</b> {above?tr(" → watch ")+price(above.lo):tr(" · no higher level mapped")}</span>
        <span>{tr("Below")} <b>{price(z.lo)}</b> {below?tr(" → watch ")+price(below.hi):tr(" · no lower level mapped")}</span>
      </div>
    </div>
    <div className="lmLeaders">{[0,1,2].map(k=>{
      const r=best(k);
      return <button key={k} disabled={!r} onClick={()=>r&&focus(r.i)}>
        <span className="lmTitle">{k===0?tr("Most large-trade volume"):k===1?tr("Top estimated longs"):tr("Top estimated shorts")}</span>
        <strong className={k===1?"lmGreen":k===2?"lmRed":""}>{money(r?.values[k])}</strong>
        {r?<span>#{r.i+1} {tr(r.z.label)} <br/>{span(r.z)}</span>:<span>{k>0&&data.positions==="locked"?tr("Pro or trial"):tr("No reading")}</span>}
      </button>;
    })}</div>
    <div className="lmHeader"><label>{tr("Rank by")} <select aria-label={tr("Rank levels by")} value={sort} onChange={e=>order(Number(e.target.value))}>{choices.map((t,i)=><option key={t} value={i}>{tr(t)}</option>)}</select></label>
      <span>{zones.length} {tr("levels · select to highlight")} · {new Date(data.now).toISOString().slice(11,19)} UTC</span></div>
    {ranking.slice(0,expand?ranking.length:compact?2:5).map(r=>
      <button className="lmRow" key={r.i} aria-pressed={active===r.i} onClick={()=>focus(r.i)}>
        <span><b>#{r.i+1} {tr(r.z.label)}</b><small>{span(r.z)}</small></span>
        <span>{tr("Buy / sell")}<small><b className="lmGreen">{usd(r.s.buy)}</b> / <b className="lmRed">{usd(r.s.sell)}</b></small></span>
        <span>{tr("Large buy / sell")}<small><b className="lmGreen">{money(r.large?.[0])}</b> / <b className="lmRed">{money(r.large?.[1])}</b></small></span>
        <span>{tr("Est. long / short")}<small><b className="lmGreen">{money(r.longs)}</b> / <b className="lmRed">{money(r.shorts)}</b></small></span>
        <span>{tr("Bid / ask now")}<small><b className="lmGreen">{money(r.f.wait?.[0])}</b> / <b className="lmRed">{money(r.f.wait?.[1])}</b></small></span>
      </button>)}
    {ranking.length>(compact?2:5)&&<button onClick={()=>more(!expand)}>{expand?tr("Show fewer"):tr("Show all ")+ranking.length+tr(" levels")}</button>}
    <p>{data.minutes<({"1m":1,"5m":5,"1h":60}[win])?tr("Partial window · ")+data.minutes+tr(" min available. "):""}{tr("Spot and futures combined where available. Long and short values are estimates. Large trades do not identify institutions. Scenarios are conditional.")}</p>
    <details><summary>{tr("How the checks work")}</summary>
    {tr("A direction needs at least 20 trades in this zone and a 1.5× imbalance in the same direction for trade value, visible bids versus asks, and new exposure estimated from open interest. Opposing large trades can cancel it. These filters have no validated prediction accuracy. Orders may be cancelled. The next level is the nearest separate band in this view. Trendlines use their last closed value. Liquidity marks unswept swing highs and lows. Overlapping levels can include the same trades. A dash means unavailable. Large-trade history can be partial after startup.")}</details>
  </section>;
}
