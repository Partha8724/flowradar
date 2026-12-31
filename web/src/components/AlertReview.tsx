import { useEffect, useState } from "react";
import { apiPost, apiGet } from "../api";
import { apiUrl } from "../store";
import { cleanBars } from "../marketBars";
import { outcomes } from "../research";
import { pct, price } from "../format";

type Receipt={time:number;symbol:string;market:string|null;signal:string|null;price:number|null};
type Inbox={address?:string;until?:number;events:Receipt[]};

export function Review({href,time}:{href:string;time:number}){
  const [result,show]=useState("");
  const parts=href.split("/");
  const market=parts[2], symbol=parts[3];
  if(!["spot","futures"].includes(market)||!/^[A-Z0-9]{2,15}USDT$/.test(symbol))return null;
  async function check(){
    show("Checking history…");
    try{
      const end=Math.min(Math.floor(Date.now()/1000),Math.ceil(time/60000)*60+3600);
      const d=await apiGet<{candles:number[][];source:string}>("/api/klines/"+market+"/"+symbol+"?interval=1m&limit=70&end="+end);
      const bars=cleanBars(d.candles).filter(b=>b[0]+60<=Date.now()/1000);
      const values=outcomes(bars,time);
      show(d.source+" "+market+" · "+values.map((v,i)=>[5,15,60][i]+"m "+(v==null?"pending or missing":pct(v))).join(" · "));
    }catch{show("History unavailable. Try again later.");}
  }
  return <div><button className="small" onClick={check}>Check price afterwards</button>
    <p className="small muted" role="status">{result}{result && " · From the next minute open, before costs."}</p></div>;
}

export default function AlertReview(){
  const [box,set]=useState<Inbox>({events:[]});
  const [error,fail]=useState("");
  const [busy,loading]=useState(false);
  const [open,expand]=useState(false);
  async function act(action:string){
    loading(true);fail("");
    try{set(await apiPost<Inbox>("/api/alerts/inbox",{action}));}
    catch{fail("Inbox unavailable. A public FlowRadar server and an active Lite, Pro or trial license are required.");}
    finally{loading(false);}
  }
  useEffect(()=>{if(open)act("read");},[open]);
  const address=box.address?new URL(apiUrl("/api/alerts/external/"+box.address),location.origin).href:"";
  return <details className="card" onToggle={e=>expand(e.currentTarget.open)}>
    <summary style={{cursor:"pointer"}}>TradingView alert inbox</summary>
    <p>Receive symbol alerts for review only. Messages are unverified and never place orders. Anyone with the address can submit a symbol. Do not send credentials or private data.</p>
    <p className="small muted">Temporary inbox · Up to 40 events in server memory. Expires in 24 hours, on license expiry or on a server restart, whichever comes first. Refresh to see new events.</p>
    {error && <p role="alert">{error}</p>}
    {!address?<button disabled={busy} onClick={()=>act("start")}>Create temporary address</button>:<>
      <label>Webhook URL<input readOnly style={{width:"100%"}} value={address} onFocus={e=>e.target.select()}/></label>
      <p>Use HTTPS and set the alert message to <code>{'{"symbol":"{{ticker}}"}'}</code>. Supported tickers include BTCUSDT and BTCUSDT.P. FlowRadar records its own futures price first, falling back to spot when needed.</p>
      <div className="toolbar wrap"><button disabled={busy} onClick={()=>act("read")}>Refresh</button><button disabled={busy} onClick={()=>{if(window.confirm("Remove this inbox and all its messages?"))act("remove");}}>Remove inbox</button></div>
      <p>Expires {new Date((box.until??0)*1000).toLocaleString()}</p>
      {box.events.map(x=><div key={x.time} className="card">
        <b>{x.symbol}</b> · {new Date(x.time).toLocaleString()} · {x.market || "No feed"} · {price(x.price)} · {x.signal || "No flow data"}
        {x.market && <Review href={"#/coin/"+x.market+"/"+x.symbol} time={x.time}/>}
      </div>)}
    </>}
  </details>;
}
