import {describe,expect,it} from "vitest";
import {evidence,follow,nextLevels,structuralBands} from "../levelMap";
import type {ZoneAnswer,ZoneDef,ZoneFlow} from "../zones";

const now=1800000000000;
const live:ZoneAnswer={symbol:"BTCUSDT",minutes:60,zones:[],now,ticks:{spot:now,futures:now},oi_time:now,price:101};
const zone={inside:true,win:{"5m":{buy:900,sell:100,trades:60}},large:{"5m":[150,30]},
  pos:{"5m":{new_long:500,new_short:10,long_pressure:32,short_pressure:5}},wait:[800,120]} as unknown as ZoneFlow;
const bias=(f:ZoneFlow,d=live)=>evidence(d,f,"5m").bias;
describe("level map",()=>{
  it("requires agreement and declines delayed or incomplete readings",()=>{
    expect(bias(zone)).toBe(1);
    expect(bias({...zone,inside:false})).toBe(0);
    expect(bias({...zone,wait:null})).toBe(0);
    expect(bias({...zone,wait:[100,800]})).toBe(0);
    expect(bias({...zone,pos:null})).toBe(0);
    expect(bias({...zone,large:{...zone.large!,"5m":[5,500]}})).toBe(0);
    expect(bias(zone,{...live,oi_time:now-70000})).toBe(0);
    expect(bias(zone,{...live,ticks:{spot:now-20000,futures:now}})).toBe(0);
  });
  it("shows selling pressure symmetrically",()=>{
    expect(bias({...zone,wait:[50,400],large:undefined,win:{...zone.win,"5m":{...zone.win["5m"],buy:200,sell:900}},
      pos:{...zone.pos!,"5m":{...zone.pos!["5m"],new_long:10,new_short:800}}})).toBe(-1);
  });
  it("skips overlapping zones and follows the closest one between levels",()=>{
    const levels=[[98,100],[103,105],[99,102],[90,95]].map(([lo,hi])=>({lo,hi} as ZoneDef));
    expect(nextLevels(levels,levels[0])).toEqual({above:levels[1],below:levels[3]});
    expect(follow(levels,{...live,zones:[]})).toBe(2);
  });
  it("rejects gaps and finds an unswept high",()=>{
    const b=Array.from({length:30},(_,i)=>[60000*(i+1),100,i===10?112:101,99,100]);
    expect(structuralBands(b,1,{liquidity:true}).some(x=>x.hi===113)).toBe(true);
    expect(structuralBands(b.filter((_,i)=>i!==4),1,{liquidity:true})).toEqual([]);
  });
});
