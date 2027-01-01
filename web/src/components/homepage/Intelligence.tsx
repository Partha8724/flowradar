import {useEffect, useRef, useState} from "react";
import type {Market, ScannerRow, WindowKey} from "../../types";
import {collectingText, pct, price, usd} from "../../format";
import {flowSummary, snapshotAge} from "../../scannerSummary";
import "./intelligence.css";

type Props = {rows: ScannerRow[]; market: Market; win: WindowKey; ts: number; now: number; jump: () => void};
const desks = [
  ["Market intelligence","Compare aggressive buying and selling with the current order book.","study","Study a move","today","Today’s flows"],
  ["Whale radar","Compare large executions with resting orders. A wallet transfer alone cannot identify a buyer.","whales","Large trades","whales/wallets","Wallet moves"],
  ["Chart studio","Inspect the candles, compare charts and review what traded near a level.","charts/big","Full chart","charts/multi","Compare charts"],
  ["Signal record","Review closed outcomes, including losses, before opening a setup.","signals/record","Track record","signals","Current setups"],
  ["Strategy lab","Test a rule on past candles and compare paper results after costs.","strategies/test","Test a strategy","signals/bots","Paper strategies"],
  ["Meme monitor","Check recent token swaps, trade sizes and activity before interpreting a price jump.","memes","Meme tokens","truth","Check a claim"],
  ["Global markets","Review currencies and metals alongside today’s crypto activity. Feed availability varies.","forex","Forex and gold","today","Crypto today"],
  ["My workspace","Pin a market with the star. Pins stay on this device. Manage notifications in Alerts.","alerts","Manage alerts","radar","Market radar"],
  ["Academy","Learn to read price and volume. Try the order-flow exercise in English, Hindi or Assamese in practice mode.","learn","Chart school","learn/practice","Exercises"],
  ["Research desk","Capture the visible scanner snapshot and add your own observations. Export a local text brief for review.","radar","Replay a move","study","Study evidence"]
] as const;
const pinsKey = "fr.dashboard.pins.v1";
function readPins(): string[]{
  try {
    const raw: unknown = JSON.parse(localStorage.getItem(pinsKey) || "[]");
    if (Array.isArray(raw)) return raw.filter(x=>typeof x==="string").slice(0,24);
  } catch { /* Storage can be unavailable in private browsing. */ }
  return [];
}
function Practice({initial}:{initial:number}){
  const ref=useRef<HTMLDivElement>(null);
  const [state,setState]=useState("Loading practice mode…");
  useEffect(()=>{
    const node=ref.current;
    if(!node)return;
    let closed=false, dispose:(()=>void)|undefined;
    import("./practice").then(({mountPractice})=>{
      if(closed)return;
      dispose=mountPractice(node,initial);
      setState("");
    }).catch(()=>{if(!closed)setState("Practice mode unavailable. Close and reopen to retry.")});
    return ()=>{closed=true;dispose?.()};
  },[initial]);
  return <>{state&&<p role="status">{state}</p>}<div ref={ref}/></>;
}
function FlowBar({row}:{row: ScannerRow}){
  const total=row.buy_usd+row.sell_usd;
  return <div className="fi-meter" aria-label={flowSummary(row.buy_usd,row.sell_usd)} role="img">
    {total>0&&<><i style={{width:(100*row.buy_usd/total)+"%"}}/><i/></>}
  </div>;
}
function brief(r:ScannerRow, market:Market, win:WindowKey,ts:number){
  return [
    "FlowRadar | Binance "+market+" | "+r.symbol+" | "+win,
    new Date(ts).toISOString(),collectingText(r.collecting?.[win]),
    "Last price (USDT) "+r.price,"24h "+pct(r.chg24h),
    "Aggressive buys "+usd(r.buy_usd),"Aggressive sells "+usd(r.sell_usd),
    "Large buys "+usd(r.whale_buy_usd),"Large sells "+usd(r.whale_sell_usd),
    "Bid "+price(r.book?.bid)+" / Ask "+price(r.book?.ask),
    "Snapshot only. Trade side does not establish position direction or trader identity."
  ].filter(Boolean).join("\n");
}
function download(text:string){
  const url=URL.createObjectURL(new Blob([text],{type:"text/plain;charset=utf-8"}));
  const link=document.createElement("a");
  link.href=url;link.download="FlowRadar-brief.txt";link.click();
  setTimeout(()=>URL.revokeObjectURL(url),2000);
}
export default function Intelligence({rows,market,win,ts,now,jump}:Props){
  const [choice,choose]=useState("BTCUSDT");
  const [pins,setPins]=useState(readPins);
  const [hint,setHint]=useState("");
  const [desk,select]=useState(0);
  const [practice,open]=useState<number|null>(null);
  const [capture,snapshot]=useState("");
  const [notes,write]=useState("");
  const panel=useRef<HTMLDivElement>(null);
  const age=snapshotAge(ts,now);
  const ready=!age.warning&&rows.length>0;
  const symbols=new Map(rows.map(r=>[r.symbol,r]));
  const selected=symbols.get(choice)??symbols.get("BTCUSDT")??rows[0];
  const current=ready?selected:undefined;
  const pinned=pins.includes(selected?.symbol);
  const favorites=pins.map(x=>symbols.get(x)).filter((x):x is ScannerRow=>!!x);
  const candidates=Array.from(new Set([...favorites,...["BTCUSDT","ETHUSDT","SOLUSDT"].map(s=>symbols.get(s)),...rows])).filter((x):x is ScannerRow=>!!x);
  const [name,description,url,cta,other,secondary]=desks[desk];
  function toggle(symbol:string){
    const list=pins.includes(symbol)?pins.filter(x=>x!==symbol):[symbol,...pins];
    if(list.length>24){setHint("Remove a pin before adding another. Limit 24.");return}
    setPins(list);
    try{localStorage.setItem(pinsKey,JSON.stringify(list));setHint("")}catch{setHint("Pins are available only during this visit.")}
  }
  function changeView(next:number|null){
    open(next);
    requestAnimationFrame(()=>panel.current?.scrollIntoView({block:"start"}));
  }
  return <div className="fr-intelligence" ref={panel} role="region" aria-label="FlowRadar intelligence">
    <div className="fi-head">
      <div><span className="fi-label">FLOWRADAR &nbsp; / &nbsp; {practice===null?"MARKETS":"PRACTICE"}</span>
      <h2>{practice===null?"Market intelligence":"Practice studio"}</h2>
      <p>{practice===null?"Binance · "+market+" · "+win+" · "+(ts?age.label:"Connecting"):"Fictional data only. No exchange connection or order execution in this exercise."}</p></div>
      <div className="fi-actions">
        <button onClick={()=>changeView(practice===null?desk:null)}>{practice===null?"Try simulation":"Back to markets"}</button>
        <button className="fi-primary" onClick={jump}>Open scanner ↓</button>
      </div>
    </div>
    {practice!==null?<Practice initial={practice}/>:<>
      <div className="fi-layout">
        <div className="fi-card">
          <div className="fi-line">
            <div className="fi-actions">
              <select aria-label="Select market symbol" disabled={!selected} value={selected?.symbol??""} onChange={e=>choose(e.target.value)}>
                {!selected&&<option value="">Waiting for markets</option>}
                {candidates.map(r=><option key={r.symbol} value={r.symbol}>{r.symbol}</option>)}
              </select>
              {selected&&<button aria-label={pinned?"Unpin market":"Pin market"} aria-pressed={pinned} onClick={()=>toggle(selected.symbol)}>{pinned?"★":"☆"}</button>}
            </div>
            {selected&&<a href={"#/coin/"+market+"/"+selected.symbol}>Inspect {selected.base} ↗</a>}
          </div>
          {hint&&<p role="status">{hint}</p>}
          <div className="fi-quote"><strong>{current?price(current.price):"—"}</strong> USDT {current&&<span className={current.chg24h<0?"fi-sell":"fi-buy"}>{pct(current.chg24h)} · 24h</span>}</div>
          <div className="fi-line"><b>Aggressive volume</b><small>{win} · Buy / Sell</small></div>
          {ready?candidates.slice(0,5).map(r=><button className="fi-row" key={r.symbol} aria-pressed={r.symbol===current?.symbol} onClick={()=>choose(r.symbol)}>
            <span>{r.base}</span><span><span className="fi-line"><span className="fi-buy">{usd(r.buy_usd)}</span><span className="fi-sell">{usd(r.sell_usd)}</span></span><FlowBar row={r}/></span>
          </button>):<p role="status">{ts?age.warning?"Waiting for a fresh snapshot.":"No markets available.":"Waiting for scanner data…"}</p>}
          {current&&<p>{collectingText(current.collecting?.[win])||flowSummary(current.buy_usd,current.sell_usd)} · {current.trades.toLocaleString()} trades</p>}
        </div>
        <div className="fi-card">
          <div className="fi-line"><h3>Session brief</h3><small>{selected?.base} · {win}</small></div>
          <div className="fi-line fi-bigs">
            <div><small>Large buys</small><strong className="fi-buy">{usd(current?.whale_buy_usd)}</strong></div>
            <div><small>Large sells</small><strong className="fi-sell">{usd(current?.whale_sell_usd)}</strong></div>
          </div>
          <dl>{[
            ["Large executions",current?current.whale_buys+" buys / "+current.whale_sells+" sells":"—"],
            ["Net flow",usd(current?.delta_usd,true)],
            ["Best bid",price(current?.book?.bid)],["Best ask",price(current?.book?.ask)],
            ["Bid wall",current?.book?.bid_wall?.is_wall?usd(current.book.bid_wall.usd)+" @ "+price(current.book.bid_wall.price):"—"],
            ["Ask wall",current?.book?.ask_wall?.is_wall?usd(current.book.ask_wall.usd)+" @ "+price(current.book.ask_wall.price):"—"]
          ].map(([title,value])=><div key={title} className="fi-line"><dt>{title}</dt><dd>{value}</dd></div>)}</dl>
          <p>Trade side shows who took liquidity. It cannot identify institutions or confirm new long or short positions. Resting orders can disappear.</p>
          <div className="fi-actions"><a href="#/zones">Live zones ↗</a><a href="#/charts/big">Open chart ↗</a></div>
        </div>
      </div>
      <div className="fi-tools" role="group" aria-label="Research tools">{desks.map(([label],i)=><button key={label} aria-pressed={desk===i} onClick={()=>select(i)}>{label}</button>)}</div>
      <div className="fi-card fi-focus">
        <h3>{name}</h3><p>{description}</p>
        {desk===7&&<div className="fi-actions">{pins.length?pins.map(symbol=><button key={symbol} onClick={()=>toggle(symbol)}>Remove {symbol} ×</button>):<small>No markets pinned yet.</small>}</div>}
        {desk===9&&<div>
          <button disabled={!current} onClick={()=>current&&snapshot(brief(current,market,win,ts))}>{capture?"Refresh snapshot":"Capture snapshot"}</button>
          {capture&&<><pre>{capture}</pre><textarea aria-label="Research notes" placeholder="Notes for this visit only" maxLength={4000} value={notes} onChange={e=>write(e.target.value)}/><button onClick={()=>download(capture+"\n\nAnalyst notes\n"+notes)}>Download brief</button></>}
        </div>}
        <div className="fi-actions"><a className="fi-primary" href={"#/"+url}>{cta} ↗</a><a href={"#/"+other}>{secondary} ↗</a><button onClick={()=>changeView(desk)}>Try {name.toLowerCase()} simulation</button></div>
      </div>
    </>}
  </div>;
}
