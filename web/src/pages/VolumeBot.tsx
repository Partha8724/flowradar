import {useState,useEffect} from "react";
import {live,useLive} from "../store";
import {usd,price,pct,time} from "../format";
import {useCan} from "../components/Billing";
import {advance,cap,filterReason,fresh,initial,marked,memes,suspend,usable} from "./volumePaper";
import "./volumeBot.css";

const money=(v:number)=> (v<0?"−":"")+"$"+Math.abs(v).toFixed(4);
const ranks={volume_usd:"Volume",buy_usd:"Buys",sell_usd:"Sells",trades:"Trades",net_usd:"Net buying",spike:"5m surge"};
export default function VolumeBot(){
 const scanner=useLive(s=>s.scanner),today=useLive(s=>s.today);
 const status=useLive(s=>s.status),markets=useLive(s=>s.markets);
 const locked=useLive(s=>s.todayLocked);
 const signals=useCan("signals"),known=useLive(s=>s.accessKnown);
 const [now,clock]=useState(Date.now),[session,set]=useState(initial);
 const [only,scope]=useState(false),[rank,sort]=useState<keyof typeof ranks>("volume_usd");
 const [term,search]=useState(""),[limit,more]=useState(15);
 const spot=markets.includes("spot");
 useEffect(()=>{
   if(!spot)return;
   live.watchToday("spot");live.watchScanner("spot","5m");
   const id=setInterval(()=>clock(Date.now()),1000);
   const hide=()=>{if(document.hidden)set(suspend)};
   document.addEventListener("visibilitychange",hide);
   return ()=>{clearInterval(id);document.removeEventListener("visibilitychange",hide);live.watchToday(null);live.watchScanner(null)};
 },[spot]);
 const current=Math.max(now,Date.now());
 const scan=spot&&status==="live"&&scanner?.market==="spot"&&scanner.window==="5m"&&fresh(scanner.ts,current)?scanner:null;
 const day=spot&&status==="live"&&today?.market==="spot"&&fresh(today.ts,current)&&Math.floor(today.ts/86400000)===Math.floor(current/86400000)?today:null;
 const enabled=signals&&known;
 useEffect(()=>{
   set(s=>{
     if(!scan||document.hidden||!enabled)return suspend(s);
     return advance(s,scan,day,Date.now(),only);
   });
 },[scan,day,now,only,enabled,session.running]);
 const bySymbol=new Map(scan?.rows.map(r=>[r.symbol,r]));
 const universe=(day?.rows??[]).filter(r=>!only||memes.has(r.base));
 const matches=universe.filter(r=>r.symbol.includes(term.trim().toUpperCase()));
 const value=(r:typeof universe[number])=>rank==="spike"?bySymbol.get(r.symbol)?.spike??0:r[rank];
 matches.sort((a,b)=>value(b)-value(a)||a.symbol.localeCompare(b.symbol));
 const pos=session.open,quote=pos&&bySymbol.get(pos.symbol);
 const unreal=pos&&quote&&usable(quote)?marked(pos,quote):null;
 const wins=session.closed.filter(c=>c.pnl>0).length;
 const busy=session.running||!!pos;
 function exportLog(){
   const lines=session.closed.map(c=>["paper",c.symbol.replace(/[^A-Z0-9]/g,""),new Date(c.at).toISOString(),new Date(c.end).toISOString(),c.entry,c.exit,c.stake,c.pnl,c.reason].join(","));
   const csv=["mode,pair,entry_utc,exit_utc,entry_with_slip,exit_with_slip,stake_usd,net_usd,exit_reason",...lines].join("\n");
   const link=document.createElement("a");
   link.href=URL.createObjectURL(new Blob([csv],{type:"text/csv"}));
   link.download="FlowRadar-paper-volume.csv";link.click();
   setTimeout(()=>URL.revokeObjectURL(link.href),2000);
 }
 function toggle(){
   set(s=>{
     const at=Date.now();
     if(s.running)return scan&&fresh(scan.ts,at)?advance(s,scan,day,at,only,true):suspend(s);
     if(!scan||!day||!enabled||s.open||cap(s)||!fresh(scan.ts,at)||!fresh(day.ts,at))return s;
     return {...s,running:true,pending:{},last:scan.ts,message:"Scanning for qualifying flow"};
   });
 }
 return <div className="page vbot">
   <div className="vb-top"><div><small>BINANCE SPOT &nbsp; / &nbsp; PAPER ONLY</small>
   <h1>Volume bot</h1><p>Follow activity since 00:00 UTC (05:30 IST) and compare it with the last five minutes.</p></div>
   <div className="vb-actions"><button disabled={busy} aria-pressed={!only} onClick={()=>scope(false)}>All spot</button>
   <button disabled={busy} aria-pressed={only} onClick={()=>scope(true)}>Meme list</button></div></div>
   <div className="vb-panel">
     <div className="vb-top"><div><h2>{pos?pos.symbol+" · Paper long":"$10 paper session"}</h2>
     <p role="status">{!spot&&markets.length?"Spot feed unavailable":!scan||!day?"Waiting for fresh spot data":session.message}</p></div>
     <button className="vb-start" disabled={!session.running&&(!scan||!day||!enabled||!!pos||cap(session)||!universe.length)} onClick={toggle}>
     {session.running?pos?"Stop & exit paper trade":"Stop scanning":session.interrupted?"Exit pending":"Start paper bot"}</button></div>
     <div className="vb-metrics">
       <div>Equity<strong>{pos&&unreal===null?"—":money(session.balance+(unreal??0))}</strong></div>
       <div>Realized P&amp;L<strong>{money(session.balance-10)}</strong></div>
       <div>Wins / closed<strong>{wins} / {session.closed.length}</strong></div>
       <div>Max drawdown<strong>{(session.drawdown*100).toFixed(2)}%</strong></div>
     </div>
     {pos&&<p>Entry {price(pos.entry)} · Size {money(pos.stake)} · Exit estimate {unreal===null?"unavailable":money(unreal)} P&amp;L · Stop −2% / target +4% net</p>}
     <p>Keep this tab visible. Leaving the page clears this session. Hidden tabs and data gaps pause entries. Any interrupted position exits at the next usable quote. Stops can slip.</p>
     {!signals&&<p><a href="#/pricing">Signal access</a> is required for automation.</p>}
     <details><summary>Entry rules, costs and limits</summary>
     <p>Experimental, long only. Requires at least $500k since UTC midnight with positive net flow, $100k and 100 trades in five minutes, at least twice normal volume, 60% aggressive buys, spread at most 0.10% and a 24h move within ±20%. Selected stablecoin and fiat pairs are excluded.</p>
     <p>Confirm for 30–90 seconds across at least three snapshots with a 0.1–1.5% price rise. Choose the highest five-minute turnover among qualifiers. One position, half of equity up to $5. Buy at ask and sell at bid, plus 0.10% fee and 0.05% slippage per side. No order minimums or partial fills modeled.</p>
     <p>Exit at −2% or +4% net on the position, after 30 minutes, or if sells exceed buys by 20% after a minute. Wait five minutes between positions. Stop after ten closes or a realized balance of $9.70 or less. These thresholds are unvalidated. This simulation cannot send exchange orders.</p>
     </details>
   </div>
   <div className="vb-top"><div><h2>Today’s activity</h2>
   <p>{day?universe.length+" visible pairs · "+time(day.ts)+" local":"Awaiting daily snapshot"}{locked>0?" · "+locked+" plan-locked":""}</p></div>
   <input aria-label="Search volume table" placeholder="Find a coin" value={term} onChange={e=>search(e.target.value)}/></div>
   <div className="vb-actions">{(Object.keys(ranks) as (keyof typeof ranks)[]).map(k=><button key={k} aria-pressed={rank===k} onClick={()=>sort(k)}>{ranks[k]}</button>)}</div>
   <div className="vb-scroll"><table><thead><tr><th>Pair</th><th>Volume</th><th>Buys</th><th>Sells</th><th>Trades</th><th>Net flow</th><th>5m vs avg</th><th>5m buys</th><th>Entry check</th></tr></thead>
   <tbody>{matches.slice(0,limit).map(r=>{
     const row=bySymbol.get(r.symbol),reason=row?filterReason(row,r):"No 5m data";
     return <tr key={r.symbol}><td><a href={"#/coin/spot/"+r.symbol}>{r.base}</a></td><td>{usd(r.volume_usd)}</td>
     <td className="vb-buy">{usd(r.buy_usd)}</td><td className="vb-sell">{usd(r.sell_usd)}</td>
     <td>{r.trades.toLocaleString()}</td><td>{usd(r.net_usd,true)}</td><td>{row?.spike?row.spike.toFixed(2)+"×":"—"}</td>
     <td>{row?.volume_usd?row.buy_pct.toFixed(1)+"%":"—"}</td><td>{pos?.symbol===r.symbol?"Paper long":reason||(session.pending[r.symbol]?"Confirming":"Filters passed")}</td></tr>;
   })}</tbody></table></div>
   {day&&!matches.length&&<p>No matching pairs in your available spot feed.</p>}
   {matches.length>limit&&<button onClick={()=>more(limit+25)}>Show more</button>}
   <p>Search and sorting only change the table. The bot uses the selected universe. Buys and sells show the aggressive side of trades. High volume alone does not predict profits.</p>
   {only&&<p>Curated Binance symbols only. <a href="#/memes">Pump.fun pool activity ↗</a> is separate and excluded from fills.</p>}
   <div className="vb-top"><h2>Paper history</h2>{session.closed.length>0&&<button onClick={exportLog}>Export CSV</button>}</div>
   {!session.closed.length?<p>No closed positions in this session.</p>:<div className="vb-scroll"><table><thead><tr><th>Pair</th><th>Opened</th><th>Closed</th><th>Entry</th><th>Exit</th><th>Reason</th><th>Net</th><th>Return</th></tr></thead>
   <tbody>{session.closed.map(c=><tr key={c.at}><td>{c.symbol}</td><td>{time(c.at)}</td><td>{time(c.end)}</td><td>{price(c.entry)}</td><td>{price(c.exit)}</td><td>{c.reason}</td><td className={c.pnl>=0?"vb-buy":"vb-sell"}>{money(c.pnl)}</td><td>{pct(100*c.pnl/c.stake)}</td></tr>)}</tbody></table></div>}
 </div>;
}
