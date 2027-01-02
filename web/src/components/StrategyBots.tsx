import { candleInk, axisType, chartGrid } from "../chartStyle";
import { useEffect, useRef, useState } from "react";
import { createChart, type UTCTimestamp } from "lightweight-charts";
import { apiGet, apiPost } from "../api";
import { price } from "../format";
import "./strategyBots.css";

type Bar = [number, number, number, number, number, number];
type Mark = { time:number; kind:"BUY"|"SELL"; checks?:[string,boolean][]; stop?:number; target?:number; reason:string; price:number };
type ChartData = { id:string; candles:Bar[]; events:Mark[] };
type State = { in_trade:boolean; entry_price?:number; take_profit?:number; stop_loss?:number; stop_level?:number; channel_exit?:number };
type Stats = { from:number; to:number; win_rate:number|null; trades:number; dollar_became:number; max_drawdown:number; full_drawdown:number; profit_factor:number|null; split:null|{recent:{change:number|null; trades:number; win_rate:number|null}} };
type Model = { id:string; name:string; rule:string; symbol:string; tf:string; closed:number; metrics:Stats; excluded:string; entry_block?:string; source:string; signal:string|null; state?:State; explain?:{time:number; checks:[string,boolean][]}; last?:Mark|null };
type Paper = { enabled:boolean; cash:number; units:number; basis:number; since:number; fills:{time:number; side:string; price:number; profit:number|null; reason:string}[] };
type Data = { signed:boolean; allowed:boolean; models:Model[]; papers:Record<string,Paper>; chart:ChartData|null; prices:Record<string,number|null>; now:number };
const pc = (v?:number|null) => v == null ? "—" : (100*v).toFixed(1)+"%";
const date = (v:number) => new Date(v).toISOString().slice(0,16).replace("T"," ");
const stamp = (v:number) => Math.floor(v/1000) as UTCTimestamp;
const tone = (s:string|null) => s==="BUY"?"up":s==="SELL"?"down":"";
const step = (m:Model) => m.tf==="4h"?14400000:86400000;
const stop = (s?:State) => s?.stop_level ?? s?.stop_loss ?? s?.channel_exit;

function Chart({data, model}:{data:ChartData;model:Model}) {
  const ref = useRef<HTMLDivElement>(null);
  const [at,pick]=useState(0);
  const buys=data.events.filter(e=>e.kind==="BUY").reverse();
  const replay=buys.find(e=>e.time===at);
  const entry=replay?replay.price:model.state?.entry_price, target=replay?replay.target:model.state?.take_profit, sl=replay?replay.stop:stop(model.state);
  const trail=/Lock/.test(model.name);
  const end=replay?data.events.find(e=>e.kind==="SELL"&&e.time>replay.time):null;
  useEffect(()=>{
    if (!ref.current) return;
    const chart=createChart(ref.current,{autoSize:true,layout:{background:{color:"#101317"},...axisType},
      grid: chartGrid,timeScale:{timeVisible:true,borderColor:"#393939"},
      rightPriceScale:{borderColor:"#393939"},localization:{priceFormatter:(n:number)=>price(n)}});
    const bars=chart.addCandlestickSeries({...candleInk()});
    bars.setData(data.candles.map(([t,open,high,low,close])=>({time:stamp(t),open,high,low,close})));
    bars.setMarkers(data.events.map(e=>({time:stamp(e.time),position:e.kind==="BUY"?"belowBar":"aboveBar",
      shape:e.kind==="BUY"?"arrowUp":"arrowDown",color:e.kind==="BUY"?"#39d98b":"#ff7278",text:e.kind==="BUY"?"Buy":"Exit"})));
    const level=(n:number|undefined,title:string,color:string)=>{
      if(n) bars.createPriceLine({price:n,title,color,lineWidth:1,lineStyle:2,axisLabelVisible:true});
    };
    level(entry,"Entry","#ffb62e");level(target,trail?"Trail trigger":"Target","#39d98b");level(sl,"Stop","#ff7278");
    const i=replay?data.candles.findIndex(c=>c[0]===replay.time):-1;
    chart.timeScale().setVisibleLogicalRange(i<0?{from:Math.max(0,data.candles.length-110),to:data.candles.length+4}:{from:i-30,to:i+45});
    return ()=>chart.remove();
  },[data,entry,target,sl,replay,trail]);
  return <>
    <label className="sbReplay">Chart view
      <select value={replay?.time??0} onChange={e=>pick(Number(e.target.value))}>
        <option value={0}>Latest candles</option>
        {buys.map(b=><option key={b.time} value={b.time}>Replay · {date(b.time+step(model))}</option>)}
      </select>
    </label>
    {replay&&<div className="sbPast">
      <b>Historical entry · {price(entry)}</b> · Initial stop {price(sl)} · {trail?"Trail trigger":"Target"} {target?price(target):"Channel exit"}
      <p>{replay.checks?.filter(x=>x[1]).map(x=>x[0]).join(" · ")}</p>
      {end?<span>{end.reason} at {price(end.price)} · Net position return {pc(end.price/replay.price*.9985/1.0015-1)}</span>:"No exit in this window"}
    </div>}
    <div ref={ref} style={{height:"clamp(260px,40vh,460px)"}} />
  </>;
}

export default function StrategyBots({compact=false}:{compact?:boolean}) {
  const [d,setD]=useState<Data|null>(null);
  const [id,select]=useState("");
  const [archive,showArchive]=useState(false);
  const [error,fail]=useState("");
  const [busy,setBusy]=useState(false);
  const [reload,setReload]=useState(0);
  const [seen,setSeen]=useState(0);
  useEffect(()=>{
    let alive=true, pending=false;
    const load=async()=>{
      if(pending)return;
      pending=true;
      try{
        const q=await apiGet<Data>("/api/strategy-lab?id="+encodeURIComponent(id));
        if(!alive)return;
        setD(old=>{
          if(old?.chart && q.chart && q.chart.id===old.chart.id &&
             old.chart.candles.slice(-1)[0][0]===q.chart.candles.slice(-1)[0][0]) q.chart=old.chart;
          return q;
        });
        setSeen(Date.now());fail("");
        if(!id&&q.models.length&&(!compact||!q.models[0].excluded)) {showArchive(!!q.models[0].excluded);select(q.models[0].id);}
      }catch(e){if(alive)fail((e as Error).message);}
      finally{pending=false;}
    };
    const reset=()=>{alive=false;setD(null);setReload(x=>x+1);};
    const storage=(e:StorageEvent)=>{if(!e.key||e.key==="fr.user"||e.key==="fr.license")reset();};
    window.addEventListener("storage",storage);
    const timer=window.setInterval(load,15000);
    window.addEventListener("fr-user",reset);window.addEventListener("fr-license",reset);
    void load();
    return ()=>{alive=false;clearInterval(timer);window.removeEventListener("storage",storage);window.removeEventListener("fr-user",reset);window.removeEventListener("fr-license",reset);};
  },[id,compact,reload]);

  const toggle=async(key:string,enabled:boolean)=>{
    if(busy)return;
    setBusy(true);
    try{await apiPost("/api/strategy-lab",{id:key,enabled});setReload(x=>x+1);}
    catch(e){fail((e as Error).message);}
    finally{setBusy(false);}
  };
  const list=d?.models??[], passed=list.filter(x=>!x.excluded);
  const m=list.find(x=>x.id===id);
  const [clock,tick]=useState(Date.now());
  useEffect(()=>{const t=setInterval(()=>tick(Date.now()),5000);return ()=>clearInterval(t);},[]);
  const offline=!!error||clock-seen>45000;
  const status=(x:Model)=>!x.signal?x.excluded?"Excluded":"Locked":offline || !d || d.now+clock-seen>=x.closed+step(x)?"STALE":
    (x.signal==="BUY"||x.signal==="SELL") && d.now+clock-seen>=x.closed+900000?"Expired":x.signal;
  const actions=(x:Model)=>["BUY","SELL"].includes(status(x)) && !!d?.prices[x.symbol];
  const paper=m&&d?.papers[m.id], px=m&&d?.prices[m.symbol];
  const visible=archive?list.filter(x=>!!x.excluded):passed;
  function choose(other:boolean){showArchive(other);select((other?list.find(x=>x.excluded):passed[0])?.id??"none");}
  const tiles=<div className="sbTiles">{visible.map(x=>
    <button type="button" key={x.id} aria-pressed={id===x.id} onClick={()=>{select(x.id);}}>
      <span><strong>{x.symbol.replace("USDT","")} · {x.tf}</strong> <b className={tone(status(x))}>{status(x)}</b></span>
      <b>{x.name}</b>
      <small>{pc(x.metrics.win_rate)} wins · {x.metrics.trades} closed</small>
      <small>{x.excluded||x.entry_block||("Recent return "+pc(x.metrics.split?.recent.change))}</small>
    </button>)}</div>;
  return <section className={compact?"sb card":"sb page"}>
    <div className="row between"><div><div className="marketKicker">SPOT / BTC + ETH / RESEARCH</div>
      {compact?<h2>Strategy signals</h2>:<h1>Strategy bots</h1>}</div>
      {compact?<a className="btn-white" href="#/signals/bots">Open strategy bots →</a>:<><a href="#/bot/volume">Spot volume bot ↗</a> · <a href="#/signals">All signals</a></>}
    </div>
    <p className="muted">Separate from the original signal feed. Closed candles only. Buy opens a simulated long. Sell exits it. Hold is not a new entry.</p>
    {error&&<p role="alert" className="down">{error} · <button onClick={()=>setReload(x=>x+1)}>Retry</button></p>}
    {!list.length&&!error&&<p role="status">Waiting for continuous exchange history…</p>}
    {d&&!d.allowed&&<p><a href="#/pricing">Signal access</a> unlocks current levels and paper automation. Preview charts are delayed one bar.</p>}
    {d&&list.length>0&&<>
      <div className="row between"><div className="seg"><button className={!archive?"on":""} onClick={()=>choose(false)}>Passed · {passed.length}</button>
      <button className={archive?"on":""} onClick={()=>choose(true)}>Excluded · {list.length-passed.length}</button></div>
      <small className="muted">{list.length} of 30 tests loaded · UTC</small></div>
      {!visible.length&&<p>{archive?"No exclusions.":"No setups pass all filters. No new paper entries."}</p>}
      {tiles}
      {compact&&!m&&passed.length>0&&<p className="small muted">Select a strategy to inspect its levels and chart.</p>}
    </>}
    {d&&m&&<div className="sbDesk">
      <div className="sbPlot">
        <div className="row between"><b>{m.symbol} · {m.tf} · {m.source}</b><strong className={tone(status(m))}>{status(m)}</strong></div>
        <p>{m.name} · {m.rule}</p>
        {d.chart?.id===m.id?<Chart key={m.id} model={m} data={d.chart}/>:<p>Loading chart…</p>}
        <small>Simulated signals on exchange candles · {m.excluded||!d.allowed?"Delayed by one bar":"Last close "+date(m.closed)} · UTC</small>
        {d.chart?.id===m.id&&<details><summary>Chart events · {d.chart.events.length}</summary>
          {d.chart.events.slice().reverse().map(e=><p key={e.time}>{date(e.time+step(m))} · <b className={tone(e.kind)}>{e.kind}</b> {price(e.price)} · {e.reason}</p>)}</details>}
      </div>
      <div className="sbTicket">
        <h3>Latest signal details</h3>
        {!m.excluded && m.entry_block && <p className="warnline">New paper buys paused · {m.entry_block}. Existing positions still follow model exits.</p>}
        {m.excluded?<p>Excluded · {m.excluded}. Historical review only.</p>:!m.state?<p>Current signals require access.</p>:status(m)==="STALE"?<p>Data is stale. New entries are paused until a fresh closed candle arrives.</p>:<>
          <p>{m.state.in_trade?"Model long · entry checks":"No open model position · latest checks"}</p>
          <div className="sbLine"><span>Spot now</span><b>{offline?"—":price(px)}</b></div>
          <div className="sbLine"><span>Entry</span><b>{price(m.state.entry_price)}</b></div>
          <div className="sbLine up"><span>{/Lock/.test(m.name)?"Trail activation":"Target"}</span><b>{price(m.state.take_profit)}</b></div>
          <div className="sbLine down"><span>{m.state.stop_level?"Trailing stop":m.state.channel_exit?"Channel exit":"Stop loss"}</span><b>{price(stop(m.state))}</b></div>
          {m.state.entry_price&&stop(m.state)&&m.state.take_profit&&<p className="small">Reward / risk at entry · {((m.state.take_profit-m.state.entry_price)/Math.abs(m.state.entry_price-stop(m.state)!)).toFixed(2)} to 1</p>}
          <p className="small muted">Model levels use candle closes. No exchange stops are placed. Prices can move beyond these levels.</p>
          {m.explain&&<><b>Checks · {date(m.explain.time+step(m))}</b>
            {m.explain.checks.map(([label,ok])=><div className="sbLine" key={label}><span>{label}</span><b className={ok?"up":"muted"}>{ok?"Pass":"Wait"}</b></div>)}</>}
          {m.last&&<p className="small">Last {m.last.kind} · {date(m.last.time+step(m))} · {price(m.last.price)} · {m.last.reason}</p>}
          {actions(m)&&<p><a href={"#/coin/spot/"+m.symbol}>Review {status(m)} on the spot page ↗</a><br/><small>Use your own connected live account where enabled. Select the side and amount, review and enter your PIN. Exits also require confirmation.</small></p>}
        </>}
      </div>
      <div className="sbStats">
        <h3>Historical test · {date(m.metrics.from).slice(0,10)} to {date(m.closed).slice(0,10)}</h3>
        <div>{[["Win rate",pc(m.metrics.win_rate)],["Closed trades",m.metrics.trades],["Net return",pc(m.metrics.dollar_became-1)],["Profit factor",m.metrics.profit_factor?.toFixed(2)??"—"],["Max drawdown",pc(m.metrics.max_drawdown)],["Full-size drawdown",pc(m.metrics.full_drawdown)]].map(([k,v])=><span key={k}>{k}<b>{v}</b></span>)}</div>
        <p>Last two years · {m.metrics.split?.recent.trades??0} trades · {pc(m.metrics.split?.recent.win_rate)} wins · {pc(m.metrics.split?.recent.change)} return</p>
      </div>
      <div className="sbTicket">
        <h3>Automatic paper trading</h3>
        <p>Each bot starts with 1,000 virtual USDT. It uses 10% per trade and waits for the next new signal. It runs on the server while you’re away.</p>
        {!d.signed?<a href="#/signin">Sign in to manage bots</a>:paper?.enabled?<button onClick={()=>toggle(m.id,false)} disabled={busy}>Stop &amp; exit virtual position</button>:
          <button className="primary" disabled={busy||!d.allowed||!!m.excluded||!px||offline||status(m)==="STALE"||!!paper?.units} onClick={()=>toggle(m.id,true)}>Start paper bot</button>}
        {!px&&<p>Waiting for a fresh spot trade.</p>}
        {paper&&<><p>Cash {paper.cash.toFixed(2)} · Units {paper.units.toFixed(6)} {paper.units>0&&!paper.enabled?"· Exit pending fresh quote":""}</p>
          <b>Forward paper fills</b>{!paper.fills.length&&<p>No fills yet.</p>}
          {paper.fills.map(f=><p key={f.time}>{date(f.time)} · {f.side} {price(f.price)} · {f.reason} {f.profit!=null&&f.profit.toFixed(2)+" USDT"}</p>)}</>}
      </div>
    </div>}
    {d&&Object.entries(d.papers).map(([key,p])=>p.enabled&&<p key={key}>Running · {key} <button disabled={busy} onClick={()=>toggle(key,false)}>Stop paper bot</button></p>)}
    <details><summary>Eligibility, sizing and costs</summary>
    <p>New buys need 20 closed trades in the last two years. We subtract an extra 0.10% per trade. Both the last 10 trades together and the recent period without its biggest winner must stay positive. These are historical checks only.</p>
    <p>Minimum 30 completed trades and 10 in the last two years. Both periods need at least 60% wins, positive average trades and positive returns. Full test profit factor ≥ 1.5 and drawdown ≤ 15% at 10% allocation. Failed models leave the active list. Stopping or losing eligibility exits paper holdings at the next fresh price.</p>
    <p>Past performance is simulated at the candle close with 0.10% fees and 0.05% slippage each way. Recent history overlaps the test. These filters were selected after viewing history. They do not establish future accuracy. Forward paper fills use current spot trades. No shorts, leverage or automatic real orders.</p></details>
  </section>;
}
