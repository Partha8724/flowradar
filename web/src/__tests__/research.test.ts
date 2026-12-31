import { it, expect } from "vitest";
import { simulateINR, statsAt, baseline, matches, evaluateRule, outcomes } from "../research";
const bars=Array.from({length:85},(_,i)=>[60*(i+1),100,103,99,102,100,50]);
bars[20]=[1260,102,110,101,108,200,150];
it("tests completed candles against prior highs and exits after the selected horizon",()=>{
  expect(statsAt(bars,20,60)?.backed).toBe(true);
  expect(matches(bars,20,60,baseline)).toBe(true);
  expect(evaluateRule(bars,60,baseline)[0].net).toBeCloseTo(1.8);
  expect(evaluateRule(bars.slice(0,23),60,baseline)).toHaveLength(0);
  expect(matches(bars,20,60,{...baseline,start:22,end:5})).toBe(false);
});
it("refuses gaps and missing pressure while supporting independent price tests",()=>{
  const b=bars.map(x=>x.slice());b[20][6]=-1;
  expect(matches(b,20,60,baseline)).toBe(false);
  expect(matches(b,20,60,{...baseline,pressure:0})).toBe(true);
  expect(statsAt(bars.filter((_,i)=>i!==5),20,60)).toBeNull();
  expect(outcomes(bars,1260001)[0]).toBeCloseTo(2);
  expect(outcomes(bars,99999999)).toEqual([null,null,null]);
});
it("compounds net changes and stops at depletion",()=>{
  const result=simulateINR([{net:10},{net:-10}],10000);
  expect(result.cash).toBeCloseTo(9900);
  expect(result.drawdown).toBeCloseTo(10);
  expect(simulateINR([{net:-120},{net:1}],10000)).toEqual({cash:0,drawdown:100,count:1});
});
