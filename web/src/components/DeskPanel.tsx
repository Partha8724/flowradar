import {useState} from "react";
import {normSymbol} from "../alertRules";
import {price,usd} from "../format";
import type {Pane} from "../pages/Charts";
import type {ScannerRow} from "../types";
import {useDeskFeed} from "./useDeskFeed";
import DepthDesk from "./DepthDesk";
import StrategyDesk from "./StrategyDesk";
import Journal from "./Journal";

type Row=ScannerRow&{funding?:number|null};
type News={stale:boolean;asof:number;items:{title:string;url:string;time:number}[]};
type Pool={id:string;pair:string;liquidity:number|null;volume:number|null};

const metrics=["Unusual volume","Buy pressure","Sell pressure","Whale activity","Open interest","Funding extremes","Squeeze watch","Momentum"];
function rank(r:Row,i:number){
  if(r.collecting?.["5m"])return null;
  if(i===7)return r.spike>=2 && (r.buy_pct>=65||r.buy_pct<=35)?r.spike*Math.abs(r.delta_ratio):null;
  if(i===0)return r.spike;
  if(i===1)return r.delta_usd>0?r.delta_usd:null;
  if(i===2)return r.delta_usd<0?-r.delta_usd:null;
  if(i===3)return r.whale_buy_usd+r.whale_sell_usd;
  if(i===4)return r.pos?.oi5==null?null:Math.abs(r.pos.oi5);
  if(i===5)return r.funding==null?null:Math.abs(r.funding);
  if(r.funding==null||r.pos?.oi5==null||r.pos.oi5<=0||r.funding===0)return null;
  return ((r.funding<0&&r.buy_pct>=65)||(r.funding>0&&r.buy_pct<=35))?r.pos.oi5:null;
}
function Discovery({pick}:{pick:(s:string)=>void}){
  const [mode,sort]=useState(0);
  const feed=useDeskFeed<{rows:Row[];ts:number}>("/api/scanner?market=futures&window=5m&limit=500&desk=1",15000);
  const news=useDeskFeed<News>("/api/desk/listings",300000);
  const meme=useDeskFeed<{pools:Pool[]}>("/api/memes",61000);
  const rows=(feed.value?.rows||[]).filter(r=>r.volume_usd>0&&Number.isFinite(rank(r,mode))).sort((a,b)=>rank(b,mode)!-rank(a,mode)!).slice(0,15);
  return <>
    <div className="deskRow">{metrics.map((m,i)=><button key={m} aria-pressed={mode===i} onClick={()=>sort(i)}>{m}</button>)}</div>
    <small>Futures · 5m windows · {feed.value?new Date(feed.value.ts).toLocaleTimeString():"Waiting for scanner"} · Select a symbol to load the active chart.</small>
    {mode===7&&<p>At least twice normal volume with at least 65% one-sided flow. Ranked by volume multiple × absolute imbalance.</p>}
    {mode===6&&<p>Watch only. Rising open interest with negative funding and at least 65% buys, or positive funding with at least 65% sells. Direction is inferred.</p>}
    <div className="tablewrap"><table className="grid"><thead><tr>{["Symbol","Last","Volume ×","Buy share","Net flow","Large trades","OI Δ","Funding"].map(t=><th key={t}>{t}</th>)}</tr></thead>
      <tbody>{rows.map(r=><tr key={r.symbol}>
        <td><button onClick={()=>pick(r.symbol.slice(0,-4))}>{r.base}</button></td>
        <td>{price(r.price)}</td><td>{r.spike.toFixed(2)}×</td>
        <td className={r.buy_pct>=50?"up":"down"}>{r.buy_pct.toFixed(1)}%</td>
        <td className={r.delta_usd>=0?"up":"down"}>{usd(r.delta_usd,true)}</td>
        <td>{usd(r.whale_buy_usd+r.whale_sell_usd)}</td>
        <td>{r.pos?.oi5==null?"—":r.pos.oi5.toFixed(2)+"%"}</td>
        <td>{r.funding==null?"—":(100*r.funding).toFixed(4)+"%"}</td>
      </tr>)}</tbody></table></div>
    {!rows.length&&<p>{feed.error||"No qualifying rows. Full windows, accessible symbols and relevant data are required."}</p>}
    <div className="deskTiles">
      <article className="deskTile"><h3>Exchange listings · Bybit</h3>
        {news.value?.asof?<small>{news.value.stale?"Cached · ":""}Checked {new Date(news.value.asof).toLocaleString()}</small>:null}
        {!news.value?.items.length&&<small>{news.error||"No verified announcements available"}</small>}
        {news.value?.items.slice(0,6).map(n=><a key={n.url} href={n.url} target="_blank" rel="noopener noreferrer">{new Date(n.time).toLocaleDateString()} · {n.title} ↗</a>)}
        <a href="https://www.binance.com/en/support/announcement/list/48" target="_blank" rel="noopener noreferrer">Binance listing notices ↗</a>
      </article>
      <article className="deskTile"><h3>Meme pool liquidity</h3>
        <small>Low means under $10,000. Unknown pools need review.</small>
        {!meme.value?.pools.length&&<small>{meme.error||"No pool data available"}</small>}
        {meme.value?.pools.slice(0,8).map(p=><div className="deskLine" key={p.id}><b>{p.pair}</b><span className={p.liquidity==null||p.liquidity<10000?"down":""}>{p.liquidity==null?"Unknown":(p.liquidity<10000?"Low · ":"")+usd(p.liquidity)}</span></div>)}
        <a href="#/memes">Inspect pools and swaps ↗</a>
      </article>
    </div>
  </>
}
export default function DeskPanel({tab,pane,pick}:{tab:string;pane:Pane;pick:(s:string)=>void}){
  return <section className="deskPanel card">
    <div className="deskLine"><h2>{tab}</h2>{tab!=="Performance"&&tab!=="Discovery"&&<b>{pane.coin} / USDT · {pane.market} · {tab==="Liquidity"?"1m":pane.interval}</b>}</div>
    {tab==="Discovery"?<Discovery pick={pick}/>:tab==="Performance"?<><p>Connected account fills · <a href="#/account">Manage account</a> · <a href="#/bot/arena">Paper bot results</a></p><Journal/></>:
      !normSymbol(pane.coin)?<p>Choose a valid coin.</p>:tab==="Liquidity"?<DepthDesk pane={pane}/>:<StrategyDesk pane={pane}/>}
  </section>
}
