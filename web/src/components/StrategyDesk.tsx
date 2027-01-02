import {useEffect,useState} from "react";
import {defaults,simulate,valid,type Rule} from "../deskMath";
import {cleanBars,gaps,spacing} from "../marketBars";
import {apiGet} from "../api";
import {price} from "../format";
import TestPlot from "./TestPlot";
import type {Pane} from "../pages/Charts";

type Test=ReturnType<typeof simulate>;
type RecordLine={label:string;net:number;drawdown:number;count:number;at:number};
const fmt=(v:number)=>v.toFixed(2)+"%";
function Score({title,result}:{title:string;result:Test}){
  const n=result.trades.length;
  return <article className="deskTile">
    <small>{title} · {n} closed</small>
    <strong className={!n?"":result.net>=0?"up":"down"}>{n?fmt(result.net):"No closed trades"}</strong>
    <small>{n?result.wins+" wins · "+fmt(result.dd)+" drawdown":"No return estimate"}</small>
    {result.position&&<small>Open at {price(result.position.entry)} · excluded from totals</small>}
    {n>0&&<details><summary>Trades & conditions</summary>
      {Array.from(new Set(result.trades.map(t=>t.regime))).map(k=>{
        const list=result.trades.filter(t=>t.regime===k);
        return <p key={k}>{k} · {list.length} trades · mean {fmt(list.reduce((s,t)=>s+t.net,0)/list.length)}</p>
      })}
      {result.trades.slice().reverse().map(t=><div key={t.at} className="deskLine"><small>{new Date(t.at*1000).toLocaleString()} · {price(t.entry)} → {price(t.exit)}</small><span>{t.reason} · {fmt(t.net)}</span></div>)}
    </details>}
  </article>
}
export default function StrategyDesk({pane,chart=false}:{pane:Pane;chart?:boolean}){
  const [rule,set]=useState(defaults);
  const [bars,update]=useState<number[][]>([]);
  const [err,warn]=useState("Loading closed market candles…");
  const [running,arm]=useState(0);
  const [source,venue]=useState("");
  const [compare,save]=useState<RecordLine[]>([]);
  const step=spacing[pane.interval],symbol=pane.coin+"USDT";
  useEffect(()=>{
    let stop=false,handle=0;
    const tick=async()=>{
      try{
        const reply=await apiGet<{source:string;candles:number[][]}>("/api/klines/"+pane.market+"/"+symbol+"?interval="+pane.interval+"&limit=600");
        if(stop)return;
        const now=Date.now()/1000;
        const data=cleanBars(reply.candles).filter(r=>r[0]+step<=now);
        if(data.length<100||gaps(data,step))throw Error("Incomplete history. Need 100 consecutive closed bars.");
        if(now-data[data.length-1][0]>2*step+30)throw Error("Delayed history. Waiting for fresh candles.");
        if(running&&(source!==reply.source||!data.some(x=>x[0]===running)))throw Error("Source changed or recording window expired. Stop and restart the test.");
        // Keep previously recorded bars immutable during a session.
        update(old=>running ? [...old,...data.filter(r=>r[0]>old[old.length-1][0])] : data);
        venue(reply.source);warn("");
      }catch(e){if(!stop)warn(e instanceof Error?e.message:"History unavailable")}
      finally{if(!stop)handle=window.setTimeout(tick,30000)}
    };
    tick();return ()=>{stop=true;clearTimeout(handle)};
  },[symbol,pane.market,pane.interval,step,running,source]);
  const recorded=bars.findIndex(b=>b[0]===running);
  const history=running?bars.slice(0,recorded+1):bars;
  const split=Math.floor(history.length*.7);
  const unavailable=rule.buy>0&&bars.some(b=>b[6]<0);
  const usable=bars.length>=100&&valid(rule)&&!unavailable;
  const first=usable?simulate(history,rule,0,split):null;
  const last=usable?simulate(history,rule,split):null;
  const forward=running&&usable?simulate(bars,rule,recorded+2):null;
  const fields=[["length","Lookback bars"],["volume","Min volume ×"],["buy","Min buy %"],["stop","Stop %"],["target","Target %"],["hold","Max bars"]] as const;
  const summary=[source,history.length?new Date(history[history.length-1][0]*1000).toLocaleString():"",rule.entry,rule.length+" bars",rule.volume+"×",rule.buy+"% buys",rule.stop+"/"+rule.target+"%",rule.hold+" max",rule.trend?"trend":"",rule.exit?"MA exit":""].filter(Boolean).join(" · ");
  return <>
    <div className="deskLine"><h3>Build a long-only rule</h3><a href="#/strategies/test">Long history tests ↗</a></div>
    <fieldset className="deskRow" disabled={!!running}>
      <label>Entry<select value={rule.entry} onChange={e=>set({...rule,entry:e.target.value as Rule["entry"]})}>
        <option value="breakout">Break prior high</option><option value="cross">Cross above average</option><option value="dip">Reclaim average</option>
      </select></label>
      {fields.map(([k,title])=><label key={k}>{title}<input type="number" step="any" value={Number.isFinite(rule[k])?rule[k]:""} onChange={e=>set({...rule,[k]:e.target.valueAsNumber})}/></label>)}
      <label><input type="checkbox" checked={rule.trend} onChange={e=>set({...rule,trend:e.target.checked})}/> Rising average</label>
      <label><input type="checkbox" checked={rule.exit} onChange={e=>set({...rule,exit:e.target.checked})}/> Exit below average</label>
    </fieldset>
    {!valid(rule)&&<p role="alert">Use 3–60 lookback bars, 0–20× volume, 0–100% buys, 0.1–50% stop, 0.1–100% target and 1–100 holding bars.</p>}
    {unavailable&&<p>Buy-side volume unavailable. Set minimum buy share to zero to omit that condition.</p>}
    {err&&<p role="status">{err}</p>}
    <p className="muted small">{source} · {history.length} historical bars. {running?"Forward session frozen to the original rule and history.":""} Signals fill at the next open. Both sides include 0.10% fee and 0.05% slippage. Stop first if both levels trade in a bar. Full simulated capital per trade, no leverage or funding. Each period starts flat.</p>
    {chart&&first&&last&&<TestPlot bars={bars} split={split} trades={[...first.trades,...last.trades,...(forward?.trades??[])]}/>}
    {first&&last&&<div className="deskTiles">
      <Score title="First 70%" result={first}/><Score title="Later 30% · holdout" result={last}/>
      {forward&&<Score title="Forward paper session" result={forward}/>}
    </div>}
    <div className="deskRow">
      <button disabled={!last||!!err} onClick={()=>last&&save([{label:summary,at:Date.now(),net:last.net,count:last.trades.length,drawdown:last.dd},...compare].slice(0,10))}>Compare this holdout</button>
      <button className="primary" disabled={!running&&(!usable||!!err)} onClick={()=>arm(running?0:bars[bars.length-1][0])}>{running?"Stop paper session":"Start automatic paper test"}</button>
    </div>
    <small>For simulation only. Stay on this panel and pane. Checks every 30s, books completed bars only. Changing views ends the session. Repeated tuning on the holdout weakens the test.</small>
    {compare.map(c=><div className="deskLine" key={c.at}><span>{c.label} · {new Date(c.at).toLocaleTimeString()}</span><b>{c.count} trades · {fmt(c.net)} net · {fmt(c.drawdown)} drop</b></div>)}
  </>
}
