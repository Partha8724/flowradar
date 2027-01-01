// Isolated forward test. No exchange client, orders, API keys or balance access.
import type {ScannerRow, TodayRow} from "../types";
export const memes = new Set("DOGE SHIB PEPE BONK FLOKI WIF MEME BOME BRETT NEIRO TURBO PENGU TRUMP FARTCOIN PNUT DOGS MOG POPCAT ACT BABYDOGE 1MBABYDOGE TOSHI".split(" "));
const excluded = new Set("USDC FDUSD USDP USD1 DAI TUSD USDE USDS U EUR EURI GBP TRY BRL AUD MXN ZAR XUSD RLUSD".split(" "));
const fee=.001, slip=.0005;
export type Tick={ts:number; rows:ScannerRow[]};
type Watch={start:number; first:number; last:number; count:number};
type Position={symbol:string; entry:number; at:number; stake:number; qty:number};
type Close=Position & {exit:number; end:number; reason:string; pnl:number};
export type Session={
  running:boolean; last:number; balance:number; cool:number; pending:Record<string,Watch>;
  open?:Position; closed:Close[]; message:string; interrupted:boolean; high:number; drawdown:number;
};
export function initial():Session{
  return {running:false,last:0,balance:10,cool:0,pending:{},closed:[],message:"Ready for a paper session",interrupted:false,high:10,drawdown:0};
}
export function fresh(ts:number,now:number){
  return Number.isFinite(ts)&&ts>0&&now>=ts-2000&&now-ts<15000;
}
export function usable(r:ScannerRow){
  const {bid,ask}=r.book??{};
  return !!(bid&&ask&&[bid,ask,r.price].every(x=>Number.isFinite(x)&&x>0)&&ask>=bid&&Math.abs(r.price-ask)/ask<.01);
}
export function filterReason(r:ScannerRow,day?:TodayRow){
  if(!day||day.symbol!==r.symbol)return "No day data";
  if(!r.symbol.endsWith("USDT")||excluded.has(r.base))return "Excluded pair";
  if(r.collecting?.["5m"])return "Warming up";
  if(![r.volume_usd,r.trades,r.buy_usd,r.sell_usd,r.spike,r.chg24h,day.net_usd,day.volume_usd].every(Number.isFinite))return "Missing data";
  if(!usable(r))return "Check quote";
  if((r.book.ask!/r.book.bid!-1)>.001)return "Wide spread";
  if(r.volume_usd<100000||r.trades<100)return "Thin 5m flow";
  if(day.volume_usd<500000||day.net_usd<=0)return "Day flow weak";
  if(r.spike<2)return "Below 2×";
  if(r.buy_usd<=0||r.sell_usd<0||r.buy_usd/(r.buy_usd+r.sell_usd)<.6)return "Buy share <60%";
  if(Math.abs(r.chg24h)>20)return "Extended 24h";
  return "";
}
export function marked(p:Position,r:ScannerRow){
  return p.qty*r.book.bid!*(1-slip)*(1-fee)-p.stake;
}
export function cap(s:Session){
  return s.balance<=9.70||s.closed.length>=10;
}
export function suspend(s:Session):Session{
  if(!s.running)return s;
  return {...s,running:false,pending:{},interrupted:!!s.open,message:s.open?"Feed interrupted. Exit pending at next fresh quote.":"Paused on interruption. Restart manually."};
}
export function advance(s:Session,scan:Tick,day:{ts:number;rows:TodayRow[]}|null,now:number,onlyMemes:boolean,manual=false):Session{
  if(!fresh(scan.ts,now))return suspend(s);
  if(scan.ts<s.last||(!manual&&scan.ts===s.last))return s;
  const ts=scan.ts;
  if(s.last&&ts-s.last>=15000&&s.running)s=suspend(s);
  if(!s.running&&!s.interrupted&&!manual)return s;
  if(s.open){
    const p=s.open,r=scan.rows.find(x=>x.symbol===p.symbol);
    if(!r||!usable(r))return suspend(s);
    const pnl=marked(p,r),ratio=pnl/p.stake;
    const equity=s.balance+pnl,high=Math.max(s.high,equity),drawdown=Math.max(s.drawdown,1-equity/high);
    const reason=s.interrupted?"Data gap":manual?"Stopped":ratio<=-.02?"Stop":ratio>=.04?"Target":
      ts-p.at>=1800000?"30m exit":ts-p.at>=60000&&r.sell_usd>r.buy_usd*1.2?"Sell pressure":"";
    if(!reason)return {...s,last:ts,high,drawdown,message:"Managing paper position"};
    const fill={...p,exit:r.book.bid!*(1-slip),end:ts,pnl,reason};
    const next={...s,open:undefined,last:ts,balance:equity,high,drawdown,cool:ts+300000,closed:[fill,...s.closed],interrupted:false,pending:{}};
    const running=s.running&&!manual&&!cap(next);
    return {...next,running,message:cap(next)?"Session limit reached":running?"Cooling down for five minutes":"Paper session stopped"};
  }
  if(manual||cap(s))return {...s,running:false,pending:{},message:"Paper session stopped"};
  if(ts<s.cool)return {...s,last:ts,message:"Cooling down for five minutes"};
  if(!day||!fresh(day.ts,now)||Math.floor(day.ts/86400000)!==Math.floor(ts/86400000))return {...s,last:ts,pending:{},message:"Waiting for today’s snapshot"};
  const days=new Map(day.rows.map(x=>[x.symbol,x]));
  const pending:Record<string,Watch>={};
  const ready:ScannerRow[]=[];
  for(const r of scan.rows){
    if((onlyMemes&&!memes.has(r.base))||filterReason(r,days.get(r.symbol)))continue;
    const w=s.pending[r.symbol];
    const track=!w||ts-w.start>90000?{start:ts,first:r.price,last:r.price,count:1}:{...w,last:r.price,count:w.count+1};
    pending[r.symbol]=track;
    const change=r.price/track.first-1;
    if(track.count>=3&&ts-track.start>=30000&&change>=.001&&change<=.015)ready.push(r);
  }
  // Require sustained pressure. Rank by actual five-minute turnover, never by promised profits.
  const pick=ready.sort((a,b)=>b.volume_usd-a.volume_usd)[0];
  if(!pick)return {...s,pending,last:ts,message:Object.keys(pending).length?"Confirming price and flow":"Scanning for qualifying flow"};
  const stake=Math.min(5,s.balance/2),entry=pick.book.ask!*(1+slip);
  return {...s,last:ts,pending:{},open:{symbol:pick.symbol,at:ts,entry,stake,qty:stake/(entry*(1+fee))},message:"Paper entry filled"};
}
