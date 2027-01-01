import {describe,it,expect} from "vitest";
import {advance,initial,suspend,filterReason,cap} from "./volumePaper";
import type {TodayRow,ScannerRow} from "../types";
const start=1700000000000;
function quote(price=100,base="DOGE"):ScannerRow{
 return {symbol:base+"USDT",base,price,chg24h:2,buy_usd:80000,sell_usd:40000,volume_usd:120000,spike:3,trades:1000,book:{bid:price-.01,ask:price+.01}} as ScannerRow;
}
const daily=(r:ScannerRow)=>({symbol:r.symbol,volume_usd:1000000,net_usd:50000} as TodayRow);
const active=()=>({...initial(),running:true});
function tick(s:ReturnType<typeof initial>,sec:number,rows=[quote()],only=false){
 const ts=start+sec*1000;
 return advance(s,{ts,rows},{ts,rows:rows.map(daily)},ts,only);
}
function enter(){
 let s=active();
 for(const t of [0,10,20,30])s=tick(s,t,[quote(100+t/100)]);
 return s;
}
describe("spot volume paper session",()=>{
 it("never starts on its own or opens from a single spike",()=>{
  expect(tick(initial(),0).running).toBe(false);
  const s=tick(active(),0);
  expect(tick(s,0,[quote(101)])).toBe(s);
  expect(tick(s,10,[quote(101)]).open).toBeUndefined();
 });
 it("requires buy flow, sufficient liquidity and usable quotes",()=>{
  for(const patch of [{book:{}},{book:{bid:102,ask:100}},{book:{bid:100,ask:100.5}},{sell_usd:100000},{collecting:{"5m":[1,5] as [number,number]}},{spike:1},{trades:80},{chg24h:35},{price:NaN}]){
    const r={...quote(),...patch};expect(filterReason(r,daily(r))).toBeTruthy();
  }
  expect(filterReason(quote(),{...daily(quote()),net_usd:-1})).toBeTruthy();
 });
 it("does not use a stale scanner, yesterday or an old day snapshot",()=>{
  const rows=[quote()],scan={ts:start,rows};
  for(const lag of [20000,86400000])expect(advance(active(),scan,{ts:start-lag,rows:rows.map(daily)},start,false).pending).toEqual({});
  expect(advance(active(),scan,null,start+16000,false).running).toBe(false);
 });
 it("chooses highest eligible turnover and respects meme scope",()=>{
  for(const only of [true,false]){
    let s=active();
    for(const t of [0,10,20,30])s=tick(s,t,[quote(100+t/100),{...quote(100+t/100,"BTC"),volume_usd:400000,buy_usd:360000}],only);
    expect(s.open?.symbol).toBe(only?"DOGEUSDT":"BTCUSDT");
  }
 });
 it("refuses a flat or chased move",()=>{
  for(const change of [0,3]){
    let s=active();
    for(const t of [0,10,20,30])s=tick(s,t,[quote(t===30?100+change:100)]);
    expect(s.open).toBeUndefined();
  }
 });
 it("charges both fees, slippage and spread, including on a manual exit",()=>{
  const s=enter(),ts=start+30000;
  expect(s.open?.stake).toBe(5);
  const x=advance(s,{ts,rows:[quote(100.30)]},null,ts,false,true);
  expect(x.balance).toBeCloseTo(5+5*100.29*.9995*.999/(100.31*1.0005*1.001),8);
  expect(x.running).toBe(false);
  expect(x.closed[0].reason).toBe("Stopped");
 });
 it("takes a target, enforces cooldown, and stops at loss limits",()=>{
  const x=tick(enter(),35,[quote(106)]);
  expect(x.closed[0].reason).toBe("Target");
  expect(tick(x,42).pending).toEqual({});
  const y=tick(enter(),35,[quote(91)]);
  expect(y.closed[0].reason).toBe("Stop");
  expect(y.running).toBe(false);
  expect(cap(y)).toBe(true);
  expect(cap({...initial(),closed:Array(10)})).toBe(true);
 });
 it("does not invent a fill during a data gap",()=>{
  const s=tick(enter(),36,[]);
  expect(s.interrupted).toBe(true);
  expect(s.closed).toHaveLength(0);
  const x=tick(s,70,[quote(95)]);
  expect(x.closed[0].reason).toBe("Data gap");
  expect(x.running).toBe(false);
  expect(suspend(active()).running).toBe(false);
 });
});
