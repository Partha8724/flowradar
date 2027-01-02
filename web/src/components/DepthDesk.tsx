import {useEffect,useRef,useState} from "react";
import {bookChange,bookLevels,type Frame} from "../deskMath";
import {cleanBars,chartTime} from "../marketBars";
import {price,usd} from "../format";
import type {Pane} from "../pages/Charts";
import type {SymbolDetail} from "../types";
import {useDeskFeed} from "./useDeskFeed";

type Event={side:string;price:number;usd:number;time:number};
type Derivs={liquidations?:{recent:Event[]}|null};

function MapPlot({frames,bars}:{frames:Frame[];bars:number[][]}){
  const el=useRef<HTMLCanvasElement>(null);
  const [readout,read]=useState("");
  useEffect(()=>{
    const canvas=el.current;
    if(!canvas||!frames.length)return;
    const start=frames[0][0],end=frames[frames.length-1][0]+1;
    const visible=bars.filter(b=>b[0]+60>start&&b[0]<end);
    const levels=frames.map(([t,b,a])=>({t,b:bookLevels(b),a:bookLevels(a)}));
    let high=0,low=Infinity,top=0;
    for(const f of levels)for(const side of [f.b,f.a])for(const [p,v] of side){
      high=Math.max(high,p);low=Math.min(low,p);top=Math.max(top,v);
    }
    if(high<=low||!top)return;
    for(const b of visible){high=Math.max(high,b[2]);low=Math.min(low,b[3])}
    const pad=(high-low)*.04;high+=pad;low-=pad;
    const height=305;
    const y=(p:number)=>height*(high-p)/(high-low);
    const draw=()=>{
      const width=canvas.clientWidth,dpr=Math.min(window.devicePixelRatio||1,2);
      const ctx=canvas.getContext("2d");
      if(!ctx||width<150)return;
      canvas.width=width*dpr;canvas.height=340*dpr;ctx.scale(dpr,dpr);
      const span=width-84,x=(t:number)=>span*(t-start)/(end-start);
      ctx.save();ctx.beginPath();ctx.rect(0,0,span,height);ctx.clip();
      for(const f of levels)for(const side of [f.b,f.a])for(const [p,v] of side){
        ctx.fillStyle=side===f.b?"#23d6a2":"#ff596e";
        ctx.globalAlpha=.04+.84*Math.sqrt(v/top);
        ctx.fillRect(x(f.t),y(p)-1,Math.max(1,span/(end-start)+.35),2);
      }
      ctx.globalAlpha=1;
      for(const [t,o,h,l,c] of visible){
        const left=x(Math.max(t,start)),right=x(Math.min(end,t+60));
        const mid=(left+right)/2;
        ctx.fillStyle=c>=o?"#b0ffe8":"#ffc3ca";
        ctx.fillRect(mid,y(h),1.25,y(l)-y(h));
        const w=Math.min(18,(right-left)*.5);
        ctx.fillRect(mid-w/2,y(Math.max(o,c)),w,Math.max(1,Math.abs(y(o)-y(c))));
      }
      ctx.restore();
      ctx.font="11px monospace";ctx.fillStyle="#b3bfc8";
      for(let i=1;i<7;i++)ctx.fillText(price(high-(high-low)*i/7),span+6,height*i/7);
      const labels=Math.max(2,Math.floor(span/90));
      for(let i=0;i<labels;i++){
        const t=start+(end-start)*i/labels;
        ctx.fillText(new Date(t*1000).toISOString().slice(11,19),x(t),326);
      }
    };
    const move=(e:PointerEvent)=>{
      const fraction=e.offsetX/(canvas.clientWidth-84);
      if(fraction<0||fraction>1||e.offsetY>height)return read("");
      const ts=Math.floor(start+fraction*(end-start));
      const near=levels.find(f=>f.t===ts);
      if(!near)return read("No snapshot at this second");
      const p=high-e.offsetY*(high-low)/height;
      const [level,size]=[...near.b,...near.a].sort((a,b)=>Math.abs(a[0]-p)-Math.abs(b[0]-p))[0]||[];
      read(level?new Date(ts*1000).toISOString().slice(11,19)+" UTC · nearest "+(near.b.has(level)?"bid ":"ask ")+price(level)+" · "+usd(size):"No visible orders");
    };
    const ro=new ResizeObserver(draw);ro.observe(canvas);draw();canvas.addEventListener("pointermove",move);
    return ()=>{ro.disconnect();canvas.removeEventListener("pointermove",move)};
  },[frames,bars]);
  return <><canvas className="deskCanvas" aria-label="Recorded bid and ask depth with one-minute candles" ref={el}/>
    <small>{readout||"Move over the map to inspect a recorded level. Times in UTC."}</small></>
}

export default function DepthDesk({pane}:{pane:Pane}){
  const sym=pane.coin+"USDT",pair=pane.market+"/"+sym;
  const history=useDeskFeed<{frames:Frame[]}>("/api/heatmap/"+pair+"?seconds=300&desk=1",15000);
  const detail=useDeskFeed<SymbolDetail>("/api/symbol/"+pair,10000);
  const candles=useDeskFeed<{candles:number[][];source:string}>("/api/klines/"+pair+"?interval=1m&limit=60",15000);
  const d=useDeskFeed<Derivs>(pane.market==="futures"?"/api/derivs/"+sym:"",45000);
  const frames=history.value?.frames||[];
  const rows=cleanBars(candles.value?.candles||[]);
  const bars=rows.filter(b=>b[0]+60<=Date.now()/1000);
  const tail=bars[bars.length-1],book=detail.value?.book_summary;
  const prev=frames[frames.length-2],last=frames[frames.length-1];
  const recent=last&&Date.now()/1000-last[0]<20;
  const changes=prev&&recent&&last[0]-prev[0]===1?[bookChange(prev[1],last[1]),bookChange(prev[2],last[2])]:[];
  const cvd=bars.length&&bars.every(b=>b[6]>=0)?bars.reduce((v,b)=>v+2*b[6]-b[5],0):null;
  const recentBars=bars.slice(-11,-1);
  const min=Math.min(...recentBars.map(b=>b[3])),max=Math.max(...recentBars.map(b=>b[2]));
  const sweep=recentBars.length===10&&tail[2]>max&&tail[4]<max?"High swept and reclaimed":recentBars.length===10&&tail[3]<min&&tail[4]>min?"Low swept and reclaimed":"No confirmed sweep";
  const absorb=tail&&tail[5]>0&&tail[6]>=0&&Math.abs(tail[6]/tail[5]-.5)>.2&&Math.abs(tail[4]-tail[1])<.0005*tail[1];
  const profile=new Map<number,number>(),clusters=new Map<number,number>();
  const step=Math.max(detail.value?.tick_size||0,(tail?.[4]||1)*.001);
  for(const b of bars){const k=Math.round(b[4]/step)*step;profile.set(k,(profile.get(k)||0)+b[5])}
  for(const t of d.value?.liquidations?.recent||[]){const k=Math.round(t.price/step)*step;clusters.set(k,(clusters.get(k)||0)+t.usd)}
  const levels=(map:Map<number,number>)=>Array.from(map).sort((a,b)=>b[1]-a[1]).slice(0,5).map(([k,v])=><div className="deskLine" key={k}><span>{price(k)}</span><b>{usd(v)}</b></div>);
  const native=["live","binance"].includes(candles.value?.source||"");
  return <>
    <div className="deskLine"><h3>Recorded liquidity · 5 minutes</h3><a href={"#/coin/"+pair}>Open full order book ↗</a></div>
    <div className="deskRow"><b className="up">Bids</b><b className="down">Asks</b><small>Brighter bands show larger resting value · {frames.length} snapshots · {detail.value?.book?.partial?"partial depth":"visible depth"}</small></div>
    {(history.error||candles.error||detail.error||!recent)&&<p role="status">{history.error||candles.error||detail.error||"Waiting for fresh depth"}</p>}
    {frames.length>1&&<MapPlot frames={frames} bars={native?rows:[]}/>}
    <div className="deskTiles">
      {([book?.bid_wall,book?.ask_wall]).map((w,i)=><article key={i} className="deskTile"><small>Largest {i?"ask":"bid"} · top book</small>
        <strong className={i?"down":"up"}>{w?usd(w.usd)+" @ "+price(w.price):"—"}</strong>
        <small>{changes[i]?"Added "+usd(changes[i]!.added)+" · removed "+usd(changes[i]!.removed)+" / 1s":"Waiting for overlapping levels"}</small></article>)}
      <article className="deskTile"><small>{bars.length} × 1m · {candles.value?.source} · cumulative delta</small><strong>{cvd==null?"Unavailable":usd(cvd,true)}</strong>
        {tail&&<small>{chartTime(tail[0])} · {sweep}{absorb?" · Possible absorption":""}</small>}</article>
      <article className="deskTile"><small>Volume profile · estimated by candle close</small>{levels(profile)}</article>
      {pane.market==="futures"&&<article className="deskTile"><small>OKX liquidations · last 15 sampled events</small>{clusters.size?levels(clusters):d.error||"No events available"}</article>}
    </div>
    <small>Depth changes include fills and cancellations. The data cannot distinguish the two. Sweep compares ten previous bars. Absorption flags over 70% one-sided volume with under 0.05% body movement. These are estimates.</small>
  </>
}
