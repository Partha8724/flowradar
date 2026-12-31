import { useEffect, useState } from "react";
import { Paywall, useAccess } from "../components/Billing";
import { live, useLive } from "../store";
import { activity, journalStats } from "../radar";
import { flowSummary, snapshotAge } from "../scannerSummary";
import { price, usd, pct } from "../format";
import { apiGet } from "../api";
import type { ScannerRow, Market, WindowKey } from "../types";
import "./Radar.css";

export default function Radar() {
  const access = useAccess();
  return <div className="page radar">
    <div><a href="#/">← Scanner</a><h1>Market radar</h1>
      <p className="muted">Compare unusual volume, aggressive buying and selling, and large trades on Binance.</p></div>
    {!access ? <p role="status">Checking your plan…</p> : !access.features.includes("data")
      ? <Paywall feature="data" title="Unlock momentum rankings, whale activity and share cards" />
      : <Desk pro={access.features.includes("signals")} account={access.id} />}
  </div>;
}

function Desk({ pro, account }: { pro: boolean; account: string }) {
  const [market, setMarket] = useState<Market>("futures");
  const [win, setWin] = useState<WindowKey>("5m");
  const [mode, setMode] = useState("Activity");
  const [symbol, pick] = useState("BTCUSDT");
  const [now, tick] = useState(Date.now);
  const snapshot = useLive(s => s.scanner);
  useEffect(() => {
    live.watchScanner(market, win);
    const timer = window.setInterval(() => tick(Date.now()), 1000);
    return () => { window.clearInterval(timer); live.watchScanner(null); };
  }, [market, win]);
  const data = snapshot?.market === market && snapshot.window === win ? snapshot : null;
  const age = data && snapshotAge(data.ts, now);
  const rows = data?.rows ?? [];
  const ranked = rows.filter(r => !r.collecting?.[win] && r.volume_usd > 0)
    .map(r => ({ r, ...activity(r) }))
    .filter(x => mode === "Whales" ? x.whales > 0 : mode === "Momentum" ? x.r.spike >= 2 && x.buy !== null && Math.abs(x.buy - 50) >= 15 : x.score !== null)
    .sort((a,b) => mode === "Whales" ? b.whales - a.whales : (b.score ?? 0) - (a.score ?? 0));
  const selected = rows.find(r => r.symbol === symbol);
  return <>
    <div className="toolbar">
      <select aria-label="Market" value={market} onChange={e => setMarket(e.target.value as Market)}><option value="futures">Futures</option><option value="spot">Spot</option></select>
      {(["1m","5m","15m","1h"] as const).map(w => <button key={w} aria-pressed={win === w} onClick={() => setWin(w)}>{w}</button>)}
      <span className={age?.warning ? "warnline" : "muted"}>{age?.label ?? "Waiting for a snapshot…"}</span>
      {age?.warning && <button onClick={() => live.reconnect()}>Reconnect</button>}
    </div>
    <section className="card">
      <div className="toolbar">{["Activity","Momentum","Whales"].map(m => <button key={m} aria-pressed={m === mode} onClick={() => setMode(m)}>{m}</button>)}</div>
      <details className="small muted"><summary>How rankings work</summary>
        The score gives up to 50 points for volume relative to normal (5× maximum), 30 for one-sided flow (100% on one side) and 20 for the share of large trades. Momentum requires at least 2× volume and 65% on one side. Whales ranks by total large-trade value. Incomplete windows are excluded. Scores measure activity, not future returns.
      </details>
      {age?.warning ? <p>Rankings paused until fresh data arrives.</p> : <div className="radarList">
        {ranked.slice(0,8).map(({r,buy,score,whales}) => <button key={r.symbol} aria-pressed={r.symbol === symbol} onClick={() => pick(r.symbol)}>
          <strong>{r.base}</strong><span>{score ?? "—"} / 100</span>
          <span className={(buy ?? 50) >= 50 ? "up":"down"}>{buy?.toFixed(0)}% buys</span><span>{r.spike.toFixed(1)}× vol</span><span>{usd(whales)} whales</span>
        </button>)}
        {data && !ranked.length && <p>No completed windows match this filter.</p>}
      </div>}
    </section>
    <section className="card">
      <select aria-label="Inspect coin" value={symbol} onChange={e => pick(e.target.value)}>
        {[...new Set([symbol,...rows.map(r=>r.symbol)])].sort().map(s=><option key={s}>{s}</option>)}
      </select>
      {selected && data && !age?.warning ? <>
        <h2>{price(selected.price)} USDT</h2>
        <p>{flowSummary(selected.buy_usd, selected.sell_usd)} · {win} {selected.collecting?.[win] && "(partial window)"}</p>
        <p>Large trades · {selected.whale_buys} buys ({usd(selected.whale_buy_usd)}) and {selected.whale_sells} sells ({usd(selected.whale_sell_usd)})</p>
        <details>
          <summary>What stands out in this window?</summary>
          <p>{selected.spike > 0 ? "Volume is "+selected.spike.toFixed(2)+"× the usual level for this window." : "There is no volume baseline yet."} {selected.delta_usd ? "Aggressive "+(selected.delta_usd > 0 ? "buying" : "selling")+" exceeds the opposite side by "+usd(Math.abs(selected.delta_usd))+"." : "Net flow is flat."}</p>
          <p>{selected.whale_buys + selected.whale_sells > 0
            ? "Large trades account for "+(100*activity(selected).whales/Math.max(selected.volume_usd,0.000001)).toFixed(1)+"% of traded value. Trade size alone cannot identify the trader."
            : "No trades crossed the large-trade threshold."}</p>
          {selected.pos?.oi5 != null && <p>Futures open interest changed {pct(selected.pos.oi5)} over five minutes.</p>}
        </details>
        <div className="toolbar">
          <a href={"#/coin/"+market+"/"+symbol}>Order book</a><a href={"#/alerts/"+symbol}>Create alert</a>
          <a href={"#/study/"+symbol}>Study breakout</a><a href={"#/liquidations/"+symbol}>Liquidation map</a>
          <button onClick={() => download(selected, market, win, data.ts)}>Download snapshot</button>
          <button onClick={() => download(selected, market, win, data.ts,true)}>Story PNG · 9:16</button>
        </div>
      </> : <p>Select a coin with current data.</p>}
    </section>
    {pro ? <>
      {selected && <Replay key={market+symbol} market={market} symbol={symbol} />}
      <Journal key={account} storageKey={"fr.journal."+account} symbol={symbol} />
    </> : <Paywall feature="signals" title="Pro includes candle replay and your local journal" />}
  </>;
}

function download(r: ScannerRow, market: Market, win: WindowKey, ts: number, story=false) {
  if (snapshotAge(ts, Date.now()).warning) return;
  const c = document.createElement("canvas");
  c.width = 1080; c.height = story?1920:1080;
  const ctx = c.getContext("2d");
  if (!ctx) return;
  if(story){
    const ink="#edf4ff",muted="#9caec5",green="#56dfba",red="#ff887f";
    const bg=ctx.createLinearGradient(0,0,1080,1920);
    bg.addColorStop(0,"#172c40");bg.addColorStop(.52,"#0c1725");bg.addColorStop(1,"#09111b");
    ctx.fillStyle=bg;ctx.fillRect(0,0,1080,1920);
    const write=(s:string,y:number,size:number,color=ink,x=84,width=900)=>{
      ctx.fillStyle=color;ctx.font=(size>=48?"600 ":"400 ")+size+"px sans-serif";ctx.fillText(s,x,y,width);
    };
    const line=(y:number)=>{ctx.fillStyle="#304153";ctx.fillRect(84,y,904,2);};
    write("FlowRadar",232,52,green);write("BINANCE   /   "+market.toUpperCase(),230,30,muted,554,425);
    line(286);
    write(r.symbol,495,126);
    write(price(r.price)+" USDT",596,64);
    write(win+" trade flow"+(r.collecting?.[win]?" · partial window":""),745,36,muted);
    write(flowSummary(r.buy_usd,r.sell_usd),837,56);
    const total=r.buy_usd+r.sell_usd;
    ctx.fillStyle=total>0?red:"#304153";ctx.fillRect(84,903,904,22);
    if(total>0){ctx.fillStyle=green;ctx.fillRect(84,903,904*r.buy_usd/total,22);}
    [[84,"Market buys",r.buy_usd,r.whale_buy_usd,green],[554,"Market sells",r.sell_usd,r.whale_sell_usd,red]].forEach(([x,title,v,w,color])=>{
      write(String(title),1024,36,String(color),Number(x),415);
      write(usd(Number(v)),1105,56,ink,Number(x),415);
      write("Large trades",1250,36,muted,Number(x),415);
      write(usd(Number(w)),1332,56,ink,Number(x),415);
    });
    line(1435);write("Historical snapshot  /  "+new Date(ts).toUTCString(),1524,34,muted);
    write(location.hostname,1640,48);
  }else{
  ctx.fillStyle = "#0a1220"; ctx.fillRect(0,0,1080,1080);
  const lines = ["FlowRadar   /   BINANCE", r.symbol, price(r.price)+" USDT",
    market+" · "+win+(r.collecting?.[win] ? " · partial" : ""), flowSummary(r.buy_usd,r.sell_usd),
    "Large buys   "+usd(r.whale_buy_usd), "Large sells   "+usd(r.whale_sell_usd),
    new Date(ts).toUTCString(), location.hostname+"   ·   Historical snapshot"];
  lines.forEach((line,i) => {
    ctx.fillStyle = i === 0 || i === 4 ? "#52e1bc" : i > 6 ? "#98abc2" : "#f3f7ff";
    ctx.font = (i===1 ? "bold 92" : i>6 ? "34" : "46")+"px sans-serif";
    ctx.fillText(line,72,105+i*109,930);
  });
  }
  const link=document.createElement("a"); link.download=(story?"FlowRadar-Story-":"FlowRadar-")+r.symbol+"-"+ts+".png";
  link.href=c.toDataURL("image/png"); link.click();
}

function Replay({market,symbol}:{market:Market;symbol:string}) {
  const [bars,setBars] = useState<number[][]>([]);
  const [status,setStatus] = useState("");
  const [index,seek] = useState(0);
  const [speed,setSpeed] = useState(0);
  const [end,setEnd] = useState("");
  const [request,setRequest] = useState<{end:number}|null>(null);
  useEffect(() => {
    if (!request) return;
    let active = true;
    setSpeed(0); setBars([]); seek(0); setStatus("Loading history…");
    apiGet<{candles:number[][];source:string}>("/api/klines/"+market+"/"+symbol+"?interval=1m&limit=120&end="+request.end)
      .then(j => {
        if (!active) return;
        const complete=j.candles.filter(b=>b[0]+60 <= (request.end || Date.now()/1000));
        setBars(complete); setStatus(complete.length ? j.source+" · one-minute candles" : "No complete candles here.");
      }).catch(()=> {if(active)setStatus("History unavailable. Try a more recent time.");});
    return () => {active=false;};
  }, [request,market,symbol]);
  useEffect(()=>{
    if (!speed || index >= bars.length-1) return;
    const id=window.setTimeout(()=>seek(index+1),1000/speed);
    return ()=>window.clearTimeout(id);
  },[speed,index,bars.length]);
  const current=bars[index];
  const visible=bars.slice(0,index+1);
  const low=Math.min(...visible.map(b=>b[3])),high=Math.max(...visible.map(b=>b[2]));
  const y=(v:number)=> 152-144*(v-low)/(high-low || 1);
  return <section className="card"><h2>{symbol} · Candle replay</h2>
    <div className="toolbar"><label>End time (local) <input type="datetime-local" min="2017-01-01T00:00" value={end} onChange={e=>setEnd(e.target.value)} /></label>
      <button disabled={!!end && !(Date.parse(end)>0 && Date.parse(end) <= Date.now())} onClick={()=>setRequest({end:end?Math.floor(Date.parse(end)/1000):0})}>Load two hours</button></div>
    <p role="status">{status}</p>
    {current && <>
      <svg viewBox="0 0 720 160" width="100%" role="img" aria-label="Historical candles through the selected minute">
        {visible.map(([t,o,h,l,c],i)=><g key={t} stroke={c>=o?"#18ba90":"#eb6170"}>
          <line x1={i*6+3} x2={i*6+3} y1={y(h)} y2={y(l)} />
          <line x1={i*6+3} x2={i*6+3} y1={y(o)} y2={y(c)+0.2} strokeWidth="4" /></g>)}
      </svg>
      <p>{new Date(current[0]*1000).toLocaleString()} · Close {price(current[4])} USDT</p>
      <input style={{width:"100%"}} aria-label="Replay minute" type="range" min={0} max={bars.length-1} value={index} onChange={e=>{setSpeed(0);seek(Number(e.target.value));}}/>
      <div className="toolbar"><button onClick={()=>setSpeed(0)}>Pause</button>{[1,5,10,50].map(s=><button key={s} onClick={()=>{if(index===bars.length-1)seek(0);setSpeed(s);}}>{s}×</button>)}<small>1× plays one candle per second</small></div>
    </>}
  </section>;
}

type Entry={ time:number; symbol:string; pnl:number; note:string };
function Journal({storageKey,symbol}:{storageKey:string;symbol:string}) {
  const [entries,save]=useState<Entry[]>(()=>{try{return JSON.parse(localStorage.getItem(storageKey) || "[]");}catch{return [];}});
  const [error,show]=useState("");
  const stats=journalStats(entries);
  const afterLoss=entries.filter((_,i)=>i>=2 && entries[i-1].pnl<0 && entries[i-2].pnl<0);
  const average=(list:Entry[])=>list.length?(list.reduce((s,x)=>s+x.pnl,0)/list.length).toFixed(2):"—";
  function change(next:Entry[]){
    try {localStorage.setItem(storageKey,JSON.stringify(next));save(next);show("");}
    catch {show("Could not save in this browser.");}
  }
  return <section className="card"><h2>Trading journal</h2>
    <p className="muted small">Saved in this browser for the current license. Anyone using this browser may be able to read it. Export before changing plans.</p>
    <p>Net {stats.net.toFixed(2)} USDT · Win rate {stats.winRate === null ? "—" : stats.winRate+"%"} · Max drawdown {stats.drawdown.toFixed(2)} USDT</p>
    <details><summary>Review loss streaks</summary>
      <p>Average net per entry {average(entries)} USDT · After two losses {average(afterLoss)} USDT ({afterLoss.length} entries).</p>
      <p>Uses entry order. A small sample may reflect chance. Review your notes for repeated decisions.</p>
    </details>
    <form className="toolbar" onSubmit={e=>{
      e.preventDefault();const f=new FormData(e.currentTarget);const pnl=Number(f.get("pnl"));
      if(!Number.isFinite(pnl))return;
      change([...entries,{symbol,time:Date.now(),pnl,note:String(f.get("note"))}]);e.currentTarget.reset();
    }}>
      <label>{symbol} <input required type="number" step="any" name="pnl" placeholder="Net P&L in USDT" aria-label="Net result after fees"/></label>
      <input name="note" placeholder="Notes" aria-label="Trade notes" maxLength={300}/><button>Add trade</button>
    </form>
    {error && <p role="alert">{error}</p>}
    {!!entries.length && <a download="flowradar-journal.json" href={"data:application/json;charset=utf-8,"+encodeURIComponent(JSON.stringify(entries))}>Export JSON</a>}
    {entries.map((x,i)=><p key={i}>{new Date(x.time).toLocaleDateString()} · {x.symbol} · {x.pnl} USDT · {x.note} <button onClick={()=>{if(window.confirm("Remove this journal entry?"))change(entries.filter((_,j)=>i!==j));}}>Remove</button></p>).reverse()}
  </section>;
}
