import { useEffect, useRef, useState } from "react";
import { createChart, type UTCTimestamp } from "lightweight-charts";
import { apiGet } from "../api";
import "./memes.css";

type Pool={id:string;mint:string;pair:string;dex:string;price:number|null;cap:number|null;fdv:number|null;liquidity:number|null;volume:number|null;day:number|null;hour:number|null;five:number|null;created:string|null};
type Trade={id:string;tx:string;side:"buy"|"sell";wallet:string|null;time:number;usd:number;price:number};
type Detail={derived?:boolean;bars:number[][];trades:Trade[];tape:number|null;chart:number|null};
type Board={pools:Pool[];partial:boolean;fetched:number};
const cash=(x?:number|null)=>x==null?"—":"$"+(x>0&&x<1?Number(x.toPrecision(4)).toLocaleString("en-US",{maximumFractionDigits:15}):x.toLocaleString("en-US",{notation:x>=10000?"compact":"standard",maximumFractionDigits:2}));
const clock=(t:number|null)=>t?new Date(t*1000).toISOString().slice(11,19):"unavailable";
const short=(s:string)=>s.slice(0,5)+"…"+s.slice(-4);
const modes={day:"24h movers",hour:"1h",five:"5m",volume:"Volume",created:"Newest pools"};
type Mode=keyof typeof modes;
function useFeed<T>(path:string,ms:number){
  const [state,set]=useState<{path:string;value?:T;error?:boolean}>({path:""});
  useEffect(()=>{
    let dead=false,busy=false;
    async function read(){
      if(document.hidden||busy)return;
      busy=true;
      try{
        const value=await apiGet<T>(path);
        if(!dead)set({path,value});
      }catch{if(!dead)set({path,error:true});}
      finally{busy=false;}
    }
    read();
    const timer=setInterval(read,ms);
    document.addEventListener("visibilitychange",read);
    return ()=>{dead=true;clearInterval(timer);document.removeEventListener("visibilitychange",read);};
  },[path,ms]);
  return state.path===path?state:{path,value:undefined,error:false};
}

function Candles({bars,trades,factor}:{bars:number[][];trades:Trade[];factor:number}){
  const ref=useRef<HTMLDivElement>(null);
  const series=useRef<ReturnType<ReturnType<typeof createChart>["addCandlestickSeries"]>|null>(null);
  useEffect(()=>{
    if(!ref.current)return;
    const chart=createChart(ref.current,{autoSize:true,layout:{background:{color:"#101112"},textColor:"#bbbfc5"},
      grid:{vertLines:{visible:false},horzLines:{color:"#232528"}},timeScale:{timeVisible:true,secondsVisible:false},
      localization:{priceFormatter:(n:number)=>cash(n)}});
    series.current=chart.addCandlestickSeries({upColor:"#37dc98",downColor:"#ff696f",borderVisible:false,wickUpColor:"#37dc98",wickDownColor:"#ff696f",
      priceFormat:{type:"custom",minMove:factor===1?1e-12:0.01,formatter:cash}});
    if(factor!==1)for(const level of [500000,1000000]){
      series.current.createPriceLine({price:level,title:"Level",color:"#f3bc4a",lineWidth:1,lineStyle:2,axisLabelVisible:true});
    }
    return ()=>{chart.remove();series.current=null;};
  },[factor]);
  useEffect(()=>{
    const times=new Set(bars.map(b=>b[0]));
    series.current?.setData(bars.map(([t,o,h,l,c])=>({time:t as UTCTimestamp,open:o*factor,high:h*factor,low:l*factor,close:c*factor})));
    const byMinute=new Map<number,Trade>();
    for(const trade of [...trades].sort((a,b)=>b.usd-a.usd)){
      const t=Math.floor(trade.time/60)*60;
      if(times.has(t)&&!byMinute.has(t)&&byMinute.size<5)byMinute.set(t,trade);
    }
    series.current?.setMarkers([...byMinute].sort(([a],[b])=>a-b).map(([t,r])=>({time:t as UTCTimestamp,
      position:r.side==="buy"?"belowBar":"aboveBar",shape:"circle",color:r.side==="buy"?"#37dc98":"#ff696f",text:r.side+" "+cash(r.usd)})));
  },[bars,trades,factor]);
  return <div className="mm-chart" ref={ref}/>;
}

function Desk({p}:{p:Pool}){
  const {value:d,error}=useFeed<Detail>("/api/memes?pool="+p.id,16000);
  const [valuation,toggle]=useState(true),[minimum,limit]=useState(0),[big,expand]=useState(false);
  useEffect(()=>{
    if(!big)return;
    function close(e:KeyboardEvent){if(e.key==="Escape")expand(false);}
    window.addEventListener("keydown",close);
    return ()=>window.removeEventListener("keydown",close);
  },[big]);
  const cap=p.cap||p.fdv, label=p.cap?"Market cap":"FDV";
  const factor=valuation&&cap&&p.price?cap/p.price:1;
  const units=factor===1?"Price":label+" est.";
  const rows=(d?.trades||[]).filter(t=>t.usd>=minimum);
  const buckets=new Map<number,{buy:number;sell:number;buys:number;sells:number}>();
  const interval=factor!==1&&cap?Math.pow(10,Math.floor(Math.log10(cap))-1)/2:Math.pow(10,Math.floor(Math.log10(p.price||1))-2);
  for(const r of rows){
    const level=Math.round(r.price*factor/interval)*interval;
    const group=buckets.get(level)||{buy:0,sell:0,buys:0,sells:0};
    group[r.side]+=r.usd;group[r.side==="buy"?"buys":"sells"]++;buckets.set(level,group);
  }
  const zones=[...buckets].sort(([,a],[,b])=>b.buy+b.sell-a.buy-a.sell-b.buy).slice(0,5);
  return <section className={big?"mm-desk mm-wide":"mm-desk"}>
    <div className="mm-line"><h2><bdi>{p.pair}</bdi> · {cash(p.price)}</h2><button onClick={()=>expand(!big)}>{big?"Restore":"Expand chart"}</button></div>
    <p>{p.dex} · <a href={"https://solscan.io/token/"+p.mint} target="_blank" rel="noreferrer">{p.mint} ↗</a></p>
    <div className="mm-stats">{[["Market cap",cash(p.cap)],["FDV",cash(p.fdv)],["Liquidity",cash(p.liquidity)],["24h volume",cash(p.volume)]].map(([k,v])=><div key={k}>{k}<strong>{v}</strong></div>)}</div>
    {p.liquidity==null||p.liquidity<10000?<p className="mm-warn">Liquidity is low or unknown. A large sale could move the price sharply.</p>:null}
    <div className="mm-line"><b>1m · {units}</b><button aria-pressed={factor===1} onClick={()=>toggle(false)}>Price</button>
      <button disabled={!cap||!p.price} aria-pressed={factor!==1} onClick={()=>toggle(true)}>{label}</button>
      <small>Chart fetched {clock(d?.chart??null)} UTC</small></div>
    {factor!==1&&<p>Estimated using today’s implied supply · $500K and $1M lines appear in range. {p.cap?null:"FDV assumes full dilution. Circulating market cap is unavailable."}</p>}
    {d?.derived&&<p className="mm-warn">Limited history · 1m candles reconstructed from recent swaps. The first and last minute may be incomplete.</p>}
    {d?.bars.length?<Candles bars={d.bars} trades={d.trades} factor={factor}/>:<p>{error||d?"No candles available. Retrying…":"Loading candles…"}</p>}
    <p>Dots mark up to five of the largest recent swaps in separate minutes. Amounts are USD traded.</p>
    <div className="mm-line"><h3>Recent swaps</h3><select aria-label="Minimum swap" value={minimum} onChange={e=>limit(+e.target.value)}>{[0,1000,10000,100000,500000,1000000].map(n=><option key={n} value={n}>{n?cash(n)+" +":"All sizes"}</option>)}</select>
      <small>Fetched {clock(d?.tape??null)} UTC · checks every 16s</small></div>
    {rows.length?<><p>Highest volume near each {units.toLowerCase()} level · nearest {cash(interval)} · {rows.length} matching swaps</p>
      {zones.map(([n,z])=><div className="mm-band" key={n}><b>{cash(n)}</b><span className="mm-buy">{cash(z.buy)} · {z.buys} buys</span><i style={{background:"linear-gradient(to right,#37dc98 "+100*z.buy/(z.buy+z.sell)+"%,#ff696f 0)"}}/><span className="mm-sell">{cash(z.sell)} · {z.sells} sells</span></div>)}
      <div className="mm-scroll"><table><thead><tr><th>UTC ↗</th><th>Side</th><th>Swap USD</th><th>{units}</th><th>Wallet ↗</th></tr></thead>
      <tbody>{rows.map(r=><tr key={r.id}><td><a href={"https://solscan.io/tx/"+encodeURIComponent(r.tx)} target="_blank" rel="noreferrer">{clock(r.time)}</a></td>
        <td className={"mm-"+r.side}>{r.side.toUpperCase()}</td><td>{cash(r.usd)}</td><td>{cash(r.price*factor)}</td>
        <td>{r.wallet?<a href={"https://solscan.io/account/"+encodeURIComponent(r.wallet)} target="_blank" rel="noreferrer">{short(r.wallet)}</a>:"—"}</td></tr>)}</tbody></table></div></>:<p>{d?.tape?"No matching swaps":error||d?"Trade feed unavailable. Retrying…":"Loading swaps…"}</p>}
  </section>;
}

export default function Memes(){
  const [query,search]=useState(""),[mode,sort]=useState<Mode>("day"),[selected,pick]=useState("");
  const q=query.trim(), mint=/^[1-9A-HJ-NP-Za-km-z]{32,44}$/.test(q)?q:"";
  const {value,error}=useFeed<Board>("/api/memes"+(mint?"?mint="+mint:""),61000);
  const score=(p:Pool)=>mode==="created"?Date.parse(p.created||"")||0:p[mode]??-Infinity;
  const pools=(value?.pools||[]).filter(p=>mint||p.pair.toLowerCase().includes(q.toLowerCase())).sort((a,b)=>score(b)-score(a));
  const current=pools.find(p=>p.id===selected)||pools[0];
  useEffect(()=>{if(current&&selected!==current.id)pick(current.id);},[current,selected]);
  return <div className="mm">
    <div className="mm-line"><h1>Meme Tokens</h1><b>Solana / Spot</b><small>{value?value.pools.length+" tracked pools · fetched "+clock(value.fetched)+" UTC":""}</small></div>
    <p>Selected Pump.fun and PumpSwap pools · rolling changes · <a href="https://www.geckoterminal.com/solana" target="_blank" rel="noreferrer">GeckoTerminal ↗</a> snapshots may be delayed. Highly speculative. Verify the mint before relying on a ticker.</p>
    <div className="mm-grid"><aside>
      <input type="search" aria-label="Search pools" placeholder="Find ticker or paste Solana mint" value={query} onChange={e=>search(e.target.value)}/>
      <div className="mm-line">{(Object.keys(modes) as Mode[]).map(k=><button key={k} aria-pressed={k===mode} onClick={()=>{sort(k);pick("");}}>{modes[k]}</button>)}</div>
      {value?.partial&&<p className="mm-warn">Partial feed · some pools missing</p>}
      <div className="mm-list">{pools.map(p=>{
        const v=mode==="created"||mode==="volume"?p.day:p[mode];
        return <button key={p.id} aria-pressed={p.id===current?.id} onClick={()=>pick(p.id)}>
          <bdi>{p.pair}</bdi><strong className={(v??0)>=0?"mm-buy":"mm-sell"}>{v==null?"—":(v>0?"+":"")+v.toFixed(2)+"%"}</strong>
          <small>{p.dex} · {short(p.mint)}</small><small>{mode==="created"?p.created?.slice(0,16).replace("T"," "):cash(p.volume)+" vol"}</small></button>;
      })}</div>
      {!pools.length&&<p>{error?"Pools unavailable. Retrying…":value?"No matching pools. Try a full mint address.":"Checking pools…"}</p>}
    </aside>{current&&<Desk p={current} key={current.id}/>}</div>
  </div>;
}
