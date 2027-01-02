import {useLanguage} from "../assamese";
import { useEffect, useState } from "react";
import type { Market } from "../types";
import { apiGet } from "../api";
import { useAccess, Paywall } from "../components/Billing";
import Replay from "../components/Replay";
import { price, pct } from "../format";
import { cleanBars, spacing, chartTime } from "../marketBars";
import { normSymbol } from "../alertRules";
import { simulateINR, baseline, evaluateRule, matches, statsAt, type Rule } from "../research";
import "./Research.css";

type History={ candles:number[][]; source:string };
const labels={
  অসমীয়া:["আগৰ সৰ্বোচ্চ দামৰ ওপৰত","আগৰ সৰ্বনিম্ন দামৰ তলত","আকৌ আগৰ সীমাৰ ভিতৰলৈ আহিছে","আগৰ সীমাৰ ভিতৰত","লেনদেনৰ পৰিমাণ আৰু দিশে ব্ৰেকআউটক সমৰ্থন কৰিছে","অধিক প্ৰমাণৰ প্ৰয়োজন","২০টা কেণ্ডেলৰ মূল্যসীমা","ক্ৰয়ৰ অংশ","গড়ৰ তুলনাত লেনদেনৰ পৰিমাণ"],
  English:["Above the previous high","Below the previous low","Back inside the range","Inside the range","Volume and aggressive trades support the break","More evidence needed","20-bar range","Buying share","Relative volume"],
  हिन्दी:["पिछली ऊँचाई के ऊपर","पिछले निचले स्तर के नीचे","दायरे में वापसी","दायरे के अंदर","वॉल्यूम और ट्रेड का रुख ब्रेकआउट के साथ है","और पुष्टि चाहिए","20 कैंडल का दायरा","खरीद का हिस्सा","औसत से वॉल्यूम"],
  বাংলা:["আগের সর্বোচ্চ দামের ওপরে","আগের সর্বনিম্ন দামের নিচে","সীমার মধ্যে ফিরেছে","সীমার মধ্যে","লেনদেনের পরিমাণ ও দিক ব্রেকআউটের পক্ষে","আরও তথ্য প্রয়োজন","২০ ক্যান্ডেলের সীমা","ক্রয়ের অংশ","গড়ের তুলনায় ভলিউম"]
};
export default function Research({ initial }: {initial?:string}) {
  const access=useAccess();
  const [symbol,select]=useState(normSymbol(initial || "BTC") || "BTCUSDT");
  const [draft,edit]=useState(symbol.replace(/USDT$/,""));
  const [market,change]=useState<Market>("futures");
  const [tf,period]=useState("5m");
  const {lang,language,tr}=useLanguage();
  const [error,fail]=useState("");
  const [practice,play]=useState(false);
  const [save,setSave]=useState(false);
  const allowed=access && (access.features.includes("data") || ["BTCUSDT","ETHUSDT"].includes(symbol));
  return <div lang={lang==="অসমীয়া"?"as":"en"} className="page research">
    <div className="pagehead"><div><h1>{tr("Market study")}</h1><p>{tr("Check a breakout, test a rule or practise with simulated funds.")}</p></div><a href="#/radar">{tr("Market radar ↗")}</a></div>
    <form className="toolbar wrap" onSubmit={e=>{e.preventDefault(); const s=normSymbol(draft);if(!s)return fail("Enter a coin such as BTC.");fail("");select(s);}}>
      <input aria-label="Study coin" value={draft} maxLength={22} onChange={e=>edit(e.target.value)} placeholder="BTC" />
      <button type="submit">{tr("Load coin")}</button>
      <select aria-label="Study market" value={market} onChange={e=>change(e.target.value as Market)}><option value="futures">{tr("Futures")}</option><option value="spot">{tr("Spot")}</option></select>
      <select aria-label="Study timeframe" value={tf} onChange={e=>period(e.target.value)}>{Object.keys(spacing).map(s=><option key={s}>{s}</option>)}</select>
      <select aria-label="Summary language" value={lang} onChange={e=>language(e.target.value as keyof typeof labels)}>{Object.keys(labels).map(l=><option key={l}>{l}</option>)}</select>
      <label className="chk"><input type="checkbox" checked={save} onChange={e=>setSave(e.target.checked)}/>{tr("Data saver")}</label>
    </form>
    {error && <p role="alert">{tr(error)}</p>}
    {!access?<p>{tr("Checking access…")}</p>:!allowed?<Paywall feature="data" title="Study all coins with Lite" />:<>
      <div className="toolbar wrap"><b>{symbol} · {market} · {tf}</b>
        <button onClick={()=>play(!practice)}>{practice?tr("Back to study"):tr("Practice account")}</button>
        <a href={["#/practice/replay",market,symbol,tf].join("/")}>{tr("Replay & practice ↗")}</a>
        <a href={"#/alerts/"+symbol}>{tr("Price alerts ↗")}</a><a href={"#/coin/"+market+"/"+symbol}>{tr("Order book ↗")}</a></div>
      {practice?<Replay key={market+symbol+tf} market={market} symbol={symbol} interval={tf} onExit={()=>play(false)}/>:
        <Study key={market+symbol+tf+save+access.id} market={market} symbol={symbol} tf={tf} save={save} copy={labels[lang]} paid={access.features.includes("data")} pro={access.features.includes("signals")}/>}
    </>}
  </div>;
}

function Study({market,symbol,tf,save,copy,paid,pro}:{market:Market;symbol:string;tf:string;save:boolean;copy:string[];paid:boolean;pro:boolean}) {
  const {tr}=useLanguage();
  const [series,set]=useState<History|null>(null);
  const [other,compare]=useState<History|null>(null);
  const [error,fail]=useState("");
  const [refresh,update]=useState(0);
  const [rule,configure]=useState<Rule>(baseline);
  const [monitor,watch]=useState(false);
  const [message,notify]=useState("");
  const step=spacing[tf], second=market==="spot"?"futures":"spot";
  useEffect(()=>{
    let closed=false, busy=false;
    const get=(m:Market)=>apiGet<History>("/api/klines/"+m+"/"+symbol+"?interval="+tf+"&limit="+(save?120:pro?1000:300));
    async function read(){
      if(busy)return;
      busy=true;
      try{
        const [primary,peer]=await Promise.all([get(market),save || !pro ? null : get(second).catch(()=>null)]);
        if(closed)return;
        const closedBars=(d:History)=>({source:d.source || "unknown",candles:cleanBars(d.candles).filter(b=>b[0]+step<=Date.now()/1000)});
        const history=closedBars(primary);
        const tail=history.candles[history.candles.length-1];
        if(!tail || !statsAt(history.candles,history.candles.length-1,step))throw Error("Missing history");
        set(history);
        compare(peer?closedBars(peer):null);
        fail(Date.now()/1000-tail[0]>step*2+15?"Delayed feed. Showing history only.":"");
      } catch {if(!closed){fail("Continuous history unavailable. Check the coin and market, then refresh.");set(null);compare(null);}}
      finally{busy=false;}
    }
    read();
    const timer=save?undefined:window.setInterval(read,monitor?30000:60000);
    return ()=>{closed=true;window.clearInterval(timer);};
  },[market,symbol,step,save,refresh,pro,monitor,second,tf]);
  const rows=series?.candles??[],i=rows.length-1,b=rows[i],s=statsAt(rows,i,step);
  const otherIndex=other && b?other.candles.findIndex(x=>x[0]===b[0]):-1;
  const alt=other && other.source===series?.source ?statsAt(other.candles,otherIndex,step):null;
  const [capital,fund]=useState("10000");
  const [reset,resetFields]=useState(0);
  const results=evaluateRule(rows,step,rule);
  const sim=results.length && Number(capital)>=1 && Number(capital)<=100000000 ? simulateINR(results,Number(capital)):null;
  const inr=(n:number)=>n.toLocaleString("en-IN",{style:"currency",currency:"INR"});
  useEffect(()=>notify(""),[rule]);
  const matched=!!s && !error && matches(rows,i,step,rule);
  useEffect(()=>{
    if(!monitor || !matched || !b)return;
    const note=symbol+" · "+tf+" rule matched at "+chartTime(b[0]+step);
    notify(note);
  },[monitor,matched,b,symbol,tf,step,rule]);
  const number=(key:"multiple"|"pressure"|"streak"|"start"|"end"|"horizon"|"costs",name:string,min:number,max:number,inc=1)=>
    <label key={key+reset}>{tr(name)}<input type="number" min={min} max={max} step={inc} defaultValue={rule[key]} onBlur={e=>{e.target.value=String(rule[key]);}} onChange={e=>{
      const v=e.target.valueAsNumber;
      if(Number.isFinite(v))configure({...rule,[key]:Math.max(min,Math.min(max,inc===1?Math.round(v):v))});
    }}/></label>;
  return <>
    <div className="toolbar wrap"><span className="muted">{series?.source.toUpperCase()} {b? tr("· closed ")+chartTime(b[0]+step):""} {save?tr("· manual refresh"):tr("· auto refresh")}</span><button onClick={()=>update(refresh+1)}>{tr("Refresh")}</button></div>
    {error && <p className="warnline" role="status">{tr(error)}</p>}
    {!s && !error && <p role="status">{tr("Reading completed candles…")}</p>}
    {s && <><section lang={copy===labels.অসমীয়া?"as":copy===labels.বাংলা?"bn":copy===labels.हिन्दी?"hi":"en"} className="card studySummary">
      <div className="marketKicker">{symbol} / {price(b[4])} USDT · {pct(s.change)}</div>
      <h2>{copy[s.direction>0?0:s.direction<0?1:s.rejected?2:3]}</h2>
      {s.direction!==0 && <p>{copy[s.backed?4:5]}</p>}
      <div className="studyGrid">
        <div>{copy[6]}<b>{price(s.low)} – {price(s.high)}</b></div>
        <div>{copy[7]}<b>{s.buy===null?tr("Unavailable"):s.buy.toFixed(1)+"%"}</b></div>
        <div>{copy[8]}<b>{s.multiple?s.multiple.toFixed(2)+"×":"—"}</b></div>
        {pro&&!save&&<div>{second} {tr("· same close")}<b>{alt?pct(alt.change):tr("Unavailable")}</b></div>}
      </div>
      {pro && !save && market==="spot" && series?.source==="binance" &&
        <VenueCheck key={b[0]} symbol={symbol} tf={tf} bar={b}/>}
      <details><summary>{tr("How to read this")}</summary><p>{tr("We compare the last completed candle with the previous 20. A close beyond that range counts as a breakout. Support requires at least 1.5× average volume and 60% aggressive trading in that direction. These are descriptive thresholds. Price can reverse.")}</p>
        <p>{tr("Pro compares the same coin on spot and futures using a shared source and closing time. Data saver loads 120 candles on demand and skips the comparison.")}</p></details>
      <div className="studyStrip" aria-label="Last 40 closed candles, percentage change">
        {rows.slice(-40).map(([t,o,,,c],j)=><span key={t} title={chartTime(t)+" · "+pct(100*(c/o-1))} style={{height:Math.max(3,Math.min(46,Math.abs(c/o-1)*3000)),background:c>=o?"var(--up)":"var(--down)",alignSelf:c>=o?"end":"start",gridRow:c>=o?1:2,gridColumn:j+1}}/>)}
      </div>
      <small className="muted">{tr("Candle changes · newest on the right · bars capped at ±1.53%")}</small>
    </section>
    {!paid?<Paywall feature="data" title="Build and test your own conditions" />:
    <section className="card">
      <h2>{tr("Rule builder")}</h2>
      <p>{copy===labels.অসমীয়া?rows.length+"টা সম্পূৰ্ণ কেণ্ডেলত পৰীক্ষা কৰক। সকলো চৰ্ত মিলিব লাগিব।":`Test conditions on ${rows.length} closed bars. Every condition must match.`}</p>
      <div className="studyGrid">
        <label>{tr("Direction")}<select value={rule.side} onChange={e=>configure({...rule,side:e.target.value as Rule["side"]})}><option value="up">{tr("Up")}</option><option value="down">{tr("Down")}</option></select></label>
        {number("multiple","Minimum volume ×",0,50,0.1)}
        {number("pressure","Side share % · 0 skips",0,100)}
        {number("streak","Consecutive candles",1,10)}
        {number("start","From hour · IST",0,23)}
        {number("end","Until hour · IST",1,24)}
        {number("horizon","Hold for bars",1,48)}
        {number("costs","Total costs %",0,10,0.01)}
      </div>
      <div className="toolbar wrap">
        <label className="chk"><input type="checkbox" checked={rule.breakout} onChange={e=>configure({...rule,breakout:e.target.checked})}/>{tr("Require a 20-bar breakout")}</label>
        <button onClick={()=>{configure(baseline);resetFields(reset+1);}}>{tr("Reset rule")}</button>
        {pro && !save && <button aria-pressed={monitor} onClick={()=>{watch(!monitor);notify("");}}>{monitor?tr("Stop monitoring"):tr("Monitor in this tab")}</button>}
      </div>
      {monitor && <p role="status">{message || tr("Watching the latest close while this page stays open.")}</p>}
      {s.buy===null && rule.pressure>0 && <p className="warnline">{tr("Trade direction is unavailable on the latest candle. Set side share to 0 for a price and volume test.")}</p>}
      <div className="studyGrid">
        <div>{tr("Completed matches")}<b>{results.length}</b></div>
        <div>{tr("Positive after costs")}<b>{results.length?(100*results.filter(x=>x.net>0).length/results.length).toFixed(1)+"%":"—"}</b></div>
        <div>{tr("Mean after costs")}<b>{results.length?pct(results.reduce((a,x)=>a+x.net,0)/results.length):"—"}</b></div>
        <div>{tr("Worst result")}<b>{results.length?pct(Math.min(...results.map(x=>x.net))):"—"}</b></div>
      </div>
      <p className="muted small">{tr("Hypothetical results enter at the next open and exit at the chosen close. Overlapping trades and gaps are skipped. Costs are an assumption. Funding and liquidation are excluded. Small samples and repeated tuning can mislead.")}</p>
      <h3>{tr("Rupee simulation")}</h3>
      <div className="studyGrid">
        <label>{tr("Starting balance · ₹")}<input type="number" min="1" max="100000000" value={capital} onChange={e=>fund(e.target.value)}/></label>
        <div>{tr("Ending balance")}<b>{sim?inr(sim.cash):"—"}</b></div>
        <div>{tr("Net change")}<b>{sim?inr(sim.cash-Number(capital)):"—"}</b></div>
        <div>{tr("Largest drawdown")}<b>{sim?sim.drawdown.toFixed(2)+"%":"—"}</b></div>
      </div>
      <p className="muted small">{!results.length?tr("No completed matches. "):!sim?tr("Enter ₹1 to ₹10 crore. "):sim.count+tr(" simulated trades. ")}{tr("Each trade uses the full remaining balance. Drawdown measures the largest decline from a previous peak at trade closes. Assumes constant exchange rates. No real money is used.")}</p>
      {results.length>0 && <details><summary>{tr("Review outcomes")}</summary>{results.slice(-30).reverse().map(r=><p key={r.time}>{chartTime(r.time)} · Price {pct(r.change)} · Net {pct(r.net)}</p>)}</details>}
    </section>}
    </>}
  </>;
}

function VenueCheck({symbol,tf,bar}:{symbol:string;tf:string;bar:number[]}){
  const [busy,wait]=useState(false);
  const [quotes,display]=useState<string[]>([]);
  async function compare(){
    wait(true);
    const results=await Promise.all(["okx","gate"].map(async venue=>{
      const name=venue==="gate"?"Gate.io":"OKX";
      try{
        const data=await apiGet<History>("/api/klines/spot/"+symbol+"?limit=30&interval="+tf+"&venue="+venue);
        const same=data.source===venue && cleanBars(data.candles).find(x=>x[0]===bar[0]);
        if(same)return name+" · "+price(same[4])+" USDT ("+pct(100*(same[4]/bar[4]-1))+")";
      }catch{}
      return name+" · matching close unavailable";
    }));
    display(results);wait(false);
  }
  return <div><button disabled={busy} onClick={compare}>{busy?"Checking venues…":"Compare OKX and Gate.io"}</button>
    {quotes.length>0 && <p role="status">Spot closes vs Binance at {chartTime(bar[0]+spacing[tf])}<br/>{quotes.map(q=><span key={q}>{q}<br/></span>)}</p>}
  </div>;
}
