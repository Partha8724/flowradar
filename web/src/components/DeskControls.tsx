import {useEffect,useState} from "react";
import {apiGet,apiPost,getUserToken,ApiError} from "../api";
import {normSymbol} from "../alertRules";
import type {Pane} from "../pages/Charts";
import "./desk.css";

export type Layout={n:number;panes:Pane[];sync:string[];split:number};
type Library={folders:{name:string;coins:string[]}[];layouts:(Layout&{name:string})[]};
const key="fr.chartLibrary.1";
const empty:Library={folders:[{name:"Core",coins:["BTC","ETH"]}],layouts:[]};
function read():Library{
  try{return JSON.parse(localStorage.getItem(key)||"null")||empty}catch{return empty}
}
export type Link={sync:string[];listeners:Set<(sender:number,kind:string,t:number,end?:number)=>void>};
export function DeskControls({layout,apply,active,pick}:{layout:Layout;apply:(l:Layout)=>void;active:number;pick:(coin:string)=>void}){
  const [lib,set]=useState(read);
  const [folder,select]=useState(0);
  const [name,rename]=useState("");
  const [ticker,change]=useState("");
  const [status,say]=useState("");
  const [busy,wait]=useState(false);
  const [revision,revise]=useState(0);
  const group=lib.folders[folder];
  const label=name.trim();
  const pane=layout.panes[active];
  function persist(data:Library){
    set(data);
    try{localStorage.setItem(key,JSON.stringify(data));say("Saved on this device")}catch{say("Device storage unavailable")}
  }
  useEffect(()=>{
    const reset=()=>{revise(0);say("")};
    window.addEventListener("fr-user",reset);
    return ()=>window.removeEventListener("fr-user",reset);
  },[]);
  async function cloud(save:boolean){
    const token=getUserToken();
    if(!token)return say("Sign in to transfer saved layouts and watchlists.");
    wait(true);
    try{
      if(save){
        const a=await apiPost<{revision:number}>("/api/desk",{revision,data:lib});
        if(token===getUserToken()){revise(a.revision);say("Saved to your account")}
      }else{
        const a=await apiGet<{revision:number;data:Library|null}>("/api/desk");
        if(token!==getUserToken())return;
        if(!a.data)return say("No cloud layouts yet. Save from your other device first.");
        if(!window.confirm("Replace this device’s layout library and watchlists with your account copy?"))return;
        persist(a.data);select(0);revise(a.revision);say("Account copy restored");
      }
    }catch(e){say(e instanceof ApiError&&e.status===409?"A cloud copy already exists or changed. Restore it first.":"Account sync unavailable. Local layouts are unchanged.")}
    finally{wait(false)}
  }
  const coins=(next:string[])=>persist({...lib,folders:lib.folders.map((f,i)=>i===folder?{...f,coins:next}:f)});
  const add=()=>{
    const coin=normSymbol(ticker||pane.coin)?.slice(0,-4);
    if(!coin||!group||group.coins.length>=40)return say("Choose a valid coin and a folder with fewer than 40 symbols.");
    coins([...new Set([...group.coins,coin])]);change("");
  };
  return <section className="deskTools" aria-label="Workspace controls">
    <div className="deskRow">
      <strong>Link panes</strong>
      {["cursor","time","interval","coin"].map((k,i)=><button key={k} aria-pressed={layout.sync.includes(k)}
        onClick={()=>apply({...layout,sync:layout.sync.includes(k)?layout.sync.filter(x=>x!==k):[...layout.sync,k]})}>{["Crosshair","Time range","Interval","Symbol"][i]}</button>)}
      <button onClick={()=>apply({...layout,n:2,sync:["cursor","time","coin","interval"],panes:layout.panes.map((p,i)=>i<2?{...pane,market:i===0?"spot":"futures"}:p)})}>Spot / futures</button>
      <label className="deskResize">Column width <input type="range" min="32" max="68" value={layout.split} onChange={e=>apply({...layout,split:Number(e.target.value)})}/></label>
    </div>
    <div className="deskRow">
      <select aria-label="Watchlist folder" value={folder} onChange={e=>select(+e.target.value)}>{lib.folders.map((g,i)=><option key={g.name} value={i}>{g.name}</option>)}</select>
      {group?.coins.map(c=><span className="deskPair" key={c}><button aria-pressed={pane.coin===c} onClick={()=>pick(c)}>{c}</button><button aria-label={"Remove "+c} onClick={()=>coins(group.coins.filter(x=>x!==c))}>×</button></span>)}
      <input aria-label="Watchlist symbol" placeholder={pane.coin} value={ticker} maxLength={19} onChange={e=>change(e.target.value)} onKeyDown={e=>{if(e.key==="Enter")add()}}/>
      <button onClick={add}>+ Watch</button>
      <small>Pane {active+1} · Alt + 1–4 selects a pane</small>
    </div>
    <details><summary>Saved layouts & folders · {lib.layouts.length} layouts</summary>
      <div className="deskRow">
        <input aria-label="Layout or folder name" placeholder="Name" maxLength={32} value={name} onChange={e=>rename(e.target.value)}/>
        <button disabled={!label||lib.layouts.length>=12||lib.layouts.some(l=>l.name===label)} onClick={()=>{persist({...lib,layouts:[...lib.layouts,{...layout,name:label}]});rename("")}}>Save layout</button>
        <button disabled={!label||lib.folders.length>=12||lib.folders.some(g=>g.name===label)} onClick={()=>{select(lib.folders.length);persist({...lib,folders:[...lib.folders,{name:label,coins:[]}]});rename("")}}>New folder</button>
        {lib.folders.length>1&&!group?.coins.length&&<button onClick={()=>{persist({...lib,folders:lib.folders.filter((_,i)=>i!==folder)});select(0)}}>Remove empty folder</button>}
        {lib.layouts.map(l=><span className="deskPair" key={l.name}><button onClick={()=>apply(l)}>{l.name}</button><button aria-label={"Delete "+l.name} onClick={()=>persist({...lib,layouts:lib.layouts.filter(x=>x!==l)})}>×</button></span>)}
      </div>
      <div className="deskRow"><small>Account sync transfers saved layouts and folders only.</small>
        <button disabled={busy} onClick={()=>cloud(true)}>Save to account</button>
        <button disabled={busy} onClick={()=>cloud(false)}>Restore from account</button>
      </div>
    </details>
    <small role="status">{status}</small>
  </section>
}
