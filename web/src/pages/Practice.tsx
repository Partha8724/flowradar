import { apiGet } from "../api";
import { cleanBars, gaps } from "../marketBars";
import { useEffect, useState } from "react";
import { useAccess, useBilling, TrialOrPro } from "../components/Billing";
import { normSymbol } from "../alertRules";
import { REPLAY_INTERVALS } from "../replay";
import Replay from "../components/Replay";
import LivePractice from "../components/LivePractice";
import StrategyDesk from "../components/StrategyDesk";
import Challenges from "../learn/Practice";
import "../components/desk.css";
import "./practice.css";

const modes = [
  ["replay","Chart replay","Pick a starting candle. Reveal the next bar when you’re ready, or play at your own speed."],
  ["live","Live practice","Trade with virtual USDT on live prices. Review each closed position in your journal."],
  ["test","Strategy test","Build a rule, check it on unseen candles, then follow it forward on new bars."],
  ["challenges","Challenges","Read a historical chart, choose a direction and see what happened next."],
];

export default function Practice({parts}:{parts:string[]}) {
  const pool = parts[0]==="pool" && /^[a-zA-Z0-9]{30,64}$/.test(parts[1]||"") ? parts[1] : "";
  const [mode,,hint] = modes.find(([key])=>key===parts[0]) ?? modes[0];
  const market = parts[1]==="spot" ? "spot" : "futures";
  const symbol = normSymbol(parts[2] || "") ?? "BTCUSDT";
  const coin = symbol.slice(0,-4);
  const [tf,change] = useState(REPLAY_INTERVALS.some(([s])=>s===parts[3]) ? parts[3] : "15m");
  const [query,type] = useState(coin);
  const billing = useBilling(), access = useAccess();
  const free = billing?.free_coins?.length ? billing.free_coins : ["BTCUSDT","ETHUSDT"];
  const allowed = (billing && !billing.enabled) || (access?.tier ?? "free") !== "free" || free.includes(symbol);
  const href = (tab:string,m:string=market,s=symbol,t=tf)=>["#/practice",tab,m,s,t].join("/");
  return <div className="page practiceLab">
    <div className="deskLine">
      <h1>Practice</h1><span className="labBadge">Simulation only · No real orders</span>
    </div>
    <nav className="labModes" aria-label="Practice modes">
      {modes.map(([key,label],i)=><a key={key} href={href(key)} aria-current={mode===key?"page":undefined}>
        <small>0{i+1}</small>{label}
      </a>)}
    </nav>
    <div className="deskLine">
      <p className="muted">{pool ? "Meme pool replay uses a fixed snapshot. Other modes use USDT pairs." : hint}</p>
      <a href="#/strategies/test">Long history tests ↗</a>
    </div>
    {pool ? <PoolReplay id={pool}/> : mode==="challenges" ? <Challenges/> : <>
      {mode==="replay" && <a href="#/memes">For meme coins, pick a pool and choose Replay pool ↗</a>}
      <form className="deskRow" onSubmit={e=>{
        e.preventDefault();
        const s=normSymbol(query);
        if(s) location.hash=href(mode,market,s);
      }}>
        <b>{coin}/USDT</b>
        <select aria-label="Practice market" value={market} onChange={e=>location.hash=href(mode,e.target.value)}>
          <option value="futures">Futures</option><option value="spot">Spot</option>
        </select>
        <input aria-label="Practice coin" placeholder="Coin" maxLength={19} value={query} onFocus={e=>e.target.select()} onChange={e=>type(e.target.value.toUpperCase())}/>
        <button disabled={!normSymbol(query)}>Load coin</button>
        {mode==="test" && <select aria-label="Test timeframe" value={tf} onChange={e=>location.hash=href(mode,market,symbol,e.target.value)}>
          {REPLAY_INTERVALS.map(([s])=><option key={s}>{s}</option>)}
        </select>}
      </form>
      {!allowed ? <div className="deskPanel">
        <p>Practice on {free.join(" or ")} for free. More pairs are available on Lite and Pro.</p>
        <a href={href(mode,market,free[0])}>Practice on {free[0]} →</a><TrialOrPro small/>
      </div> : <>
        {mode==="replay" && <div className="deskPanel"><Replay market={market} symbol={symbol} interval={tf} onTimeframe={change} onExit={()=>location.hash="#/coin/"+market+"/"+symbol}/></div>}
        {mode==="live" && <LivePractice market={market} symbol={symbol} interval={tf} change={change}/>}
        {mode==="test" && <div className="deskPanel"><StrategyDesk chart pane={{coin,market,interval:tf}}/></div>}
        {mode!=="live" && <small className="muted">Switching modes or markets ends this session. Live practice uses its own paper account.</small>}
      </>}
    </>}
  </div>
}

function PoolReplay({id}:{id:string}) {
  const [rows,setRows]=useState<number[][]>([]);
  const [status,note]=useState("Loading pool candles…");
  useEffect(()=>{
    let stopped=false;
    apiGet<{bars:number[][];derived?:boolean}>("/api/memes?pool="+id).then(d=>{
      if(stopped)return;
      // The pool feed only has OHLC. Hide volume and discard partial boundaries.
      const data=cleanBars(d.bars.map(([t,o,h,l,c])=>[t,o,h,l,c,0,-1]))
        .slice(d.derived?1:0,d.derived?-1:undefined).filter(r=>r[0]+60<=Date.now()/1000);
      if(data.length<2) return note("Too few completed minutes. Select another pool.");
      setRows(data);
      note((d.derived?"Reconstructed from recent swaps. ":"")+data.length+" closed one-minute candles. "+
        (gaps(data,60)?"Missing minutes are skipped. ":"")+"Price only. No pool liquidity, price impact or token fees are modeled.");
    }).catch(()=>{if(!stopped)note("Pool unavailable. Return to Meme Tokens and choose a current pool.");});
    return ()=>{stopped=true};
  },[id]);
  return <div className="deskPanel">
    <div className="deskLine"><b>Pool · {id}</b><a href="#/memes">Back to Meme Tokens ↗</a></div>
    <small role="status">{status}</small>
    {rows.length>1 && <Replay market="spot" symbol={id} snapshot={rows} interval="1m" onExit={()=>location.hash="#/memes"}/>}
  </div>;
}
