import Intelligence from "./homepage/Intelligence";
import { inApp } from "../native";
import { mountShowcase } from "./homepage/showcase";

import { useEffect, useRef, useState } from "react";
import { price, usd } from "../format";
import { snapshotAge } from "../scannerSummary";
import type { Market, ScannerRow, WindowKey } from "../types";
import "./dashboard.css";

const features = [
  ["whales","Whale trades","See the size, side and price of large trades.","M2 19h28M4 14h4v-4H4zM13 14h4V3h-4zM22 14h4V7h-4z"],
  ["zones","Live zones","Find where buyers and sellers meet.","M2 8l13-6 13 6-13 6zM2 13l13 6 13-6M2 18l13 6 13-6"],
  ["signals/bots","Strategy bots","Replay signals and try paper trading.","M5 7h20v15H5zM15 2v5M2 12v5m26-5v5M10 12v4m10-4v4M12 19h6"],
  ["memes","Meme tokens","Track Pump.fun movers and wallet swaps.","M2 20l8-9 6 5L27 4M17 4h10v10M3 24h24"]
];
const tools = [
  ["Explore",["today","Today"],["radar","Market radar"],["charts/multi","Multi-chart"],["forex","Forex & gold"]],
  ["Follow trades",["whales/positions","Position changes"],["whales/traders","Top traders"],["liquidations","Liquidation map"],["alerts","Price & flow alerts"]],
  ["Check a setup",["signals","Signals"],["strategies","Strategies"],["study","Market study"],["truth","Truth Check"]],
  ["Practice & trade",["learn","Chart school"],["bot/arena","Bot Arena"],["account","Trading account"],["app","Android app"]]
] as const;

function Instrument({share}:{share:number|null}){
  return <div className="fr-instrument" aria-hidden="true">
    <div className="fr-plane">
      <div className="fr-orbit"/><div className="fr-rim"/><div className="fr-beam"/>
      <svg viewBox="0 0 400 400" className="fr-scale">
        <circle cx="200" cy="200" r="180" fill="none" stroke="#ffce77" opacity=".62" strokeWidth="9" pathLength="360" strokeDasharray="0.5 2.5"/>
        <circle cx="200" cy="200" r="155" fill="none" stroke={share==null?"#565553":"#ff676d"} strokeWidth="12"/>
        {share!=null&&<circle cx="200" cy="200" r="155" fill="none" stroke="#40e6a2" strokeWidth="12" transform="rotate(-90 200 200)" pathLength="100" strokeDasharray={share+" "+(100-share)}/>}
        {Array.from({length:12},(_,i)=><path key={i} transform={"rotate("+i*30+" 200 200)"} d="M200 6v18" stroke="#ffe2a8" strokeWidth="2"/>)}
      </svg>
      <div className="fr-hub"/>
    </div>
  </div>;
}

function HomepageShowcase(){
  const host = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (host.current) return mountShowcase(host.current, inApp());
  }, []);
  return <div ref={host} />;
}

export default function Dashboard({rows,market,win,ts}:{rows:ScannerRow[];market:Market;win:WindowKey;ts:number}){
  const [symbol,select]=useState("BTCUSDT");
  const [now,tick]=useState(Date.now);
  const root=useRef<HTMLDivElement>(null);
  const [open,show]=useState(false);
  const coins=["BTCUSDT","ETHUSDT"].map(s=>rows.find(r=>r.symbol===s)).filter((r):r is ScannerRow=>!!r);
  const coin=coins.find(r=>r.symbol===symbol)??coins[0]??rows[0];
  const age=snapshotAge(ts,now);
  const ready=!!coin&&!age.warning;
  const total=ready?coin.buy_usd+coin.sell_usd:0;
  const share=total>0?Math.round(100*coin.buy_usd/total):null;
  useEffect(()=>{
    const timer=setInterval(()=>tick(Date.now()),1000);
    return ()=>clearInterval(timer);
  },[]);
  useEffect(()=>{
    const el=root.current;
    if(!el)return;
    const reduce=matchMedia("(prefers-reduced-motion: reduce)");
    let frame=0, target=0, progress=0;
    function animate(){
      progress+=(target-progress)*.13;
      if(Math.abs(target-progress)<.001)progress=target;
      el?.style.setProperty("--travel",String(progress));
      frame=progress===target?0:requestAnimationFrame(animate);
    }
    function onScroll(){
      const rect=el!.getBoundingClientRect();
      target=reduce.matches?0:Math.min(1,Math.max(0,(95-rect.top)/Math.max(rect.height,1)));
      if(!frame)frame=requestAnimationFrame(animate);
    }
    onScroll();
    addEventListener("scroll",onScroll,{passive:true});
    reduce.addEventListener("change",onScroll);
    return ()=>{removeEventListener("scroll",onScroll);reduce.removeEventListener("change",onScroll);cancelAnimationFrame(frame);};
  },[]);
  function jump(){
    document.querySelector<HTMLElement>(".scannerPage")?.scrollIntoView({behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"instant":"smooth"});
  }
  const homepage = ["", "#", "#/"].includes(location.hash);
  return <>
    {homepage && <><Intelligence rows={rows} market={market} win={win} ts={ts} now={now} jump={jump} /><HomepageShowcase /></>}
    <div className="marketCover fr-front" ref={root}>
    <div className="fr-intro">
      <div className="fr-copy">
        <div className="fr-cap">FLOWRADAR <span>/</span> MARKET DESK</div>
        {homepage ? <h2>Live market<br/><em>overview.</em></h2> : <h2>Follow the money.<br/><em>See the trades.</em></h2>}
        <p>Compare buys and sells at each price, follow large orders and replay a strategy before you trade.</p>
        <div className="fr-actions"><button onClick={jump}>Open scanner <span aria-hidden="true">↓</span></button>
          <button aria-expanded={open} aria-controls="fr-services" onClick={()=>show(!open)}>All tools <span aria-hidden="true">{open?"−":"+"}</span></button></div>
      </div>
      <div className="fr-readout">
        <Instrument share={share}/>
        <div className="fr-center">
          <div className="fr-cap">{coin?.base??"BTC"} / USDT</div>
          <strong>{ready?"$"+price(coin.price):"—"}</strong>
          <small>{share==null?ready?"No volume":"Awaiting data":share+"% buy volume"}</small>
        </div>
        <div className="fr-call fr-left">Buys <b>{ready?usd(coin.buy_usd):"—"}</b></div>
        <div className="fr-call fr-right">Sells <b>{ready?usd(coin.sell_usd):"—"}</b></div>
        <div className="fr-source">{coins.map(c=><button key={c.symbol} aria-pressed={coin===c} onClick={()=>select(c.symbol)}>{c.base}</button>)}
          <span>Binance {market} · {win} · {ts?age.label:"Connecting"}</span>
        </div>
      </div>
    </div>
    <div id="fr-services" hidden={!open}>{tools.map(([title,...links])=><div key={title}>
      <b>{title}</b>{links.map(([route,label])=><a key={route} href={"#/"+route}>{label} ↗</a>)}
    </div>)}</div>
    <nav className="fr-picks" aria-label="Featured tools">{features.map(([route,name,description,path])=>
      <a key={route} href={"#/"+route}><svg viewBox="0 0 30 26" aria-hidden="true"><path d={path}/></svg>
        <span><strong>{name}</strong>{description}</span><i aria-hidden="true">↗</i></a>)}</nav>
  </div>
  </>;
}
