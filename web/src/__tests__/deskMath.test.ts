// @vitest-environment jsdom
import {describe,it,expect} from "vitest";
import {bookChange,defaults,simulate,breakdown} from "../deskMath";
import {confirmed,type FeedCoin,type AlertRule} from "../alertRules";

describe("chart desk",()=>{
  const bars=Array.from({length:18},(_,i)=>[i+1,100,101,99,100,10,5]);
  bars[15]=[16,100,106,99,105,20,18];
  bars[16]=[17,110,120,90,105,15,10];
  const rule={...defaults,trend:false};
  it("enters after the signal and resolves ambiguous bars stop first",()=>{
    expect(simulate(bars,rule,0,16).trades).toEqual([]);
    const a=simulate(bars,rule,0);
    expect(a.trades[0].entry).toBeCloseTo(110*1.0005);
    expect(a.trades[0].reason).toBe("Stop");
    expect(a.trades[0].net).toBeLessThan(-1);
    expect(simulate(bars,rule,17).trades).toHaveLength(0);
  });
  it("never assumes unknown buy-side volume",()=>{
    expect(simulate(bars.map(b=>[...b.slice(0,6),-1]),rule,0).trades).toHaveLength(0);
  });
  it("counts only overlapping prices",()=>{
    expect(bookChange([90,99,100,3,110,2],[100,2,110,3,120,99])).toEqual({added:110,removed:100});
    expect(bookChange([],[])).toBeNull();
  });
  it("orders closed trades and excludes open positions",()=>{
    const t={opened:1000,symbol:"BTC"};
    const a=breakdown([{...t,closed:3000,net:-3},{...t,closed:2000,net:2},{...t,closed:null,net:-100}]);
    expect(a.dd).toBe(3);expect(a.worst).toBe(1);expect(a.payoff).toBeCloseTo(2/3);
  });
  it("fails closed on missing or insufficient flow",()=>{
    const rule={confirm:{share:65,whales:500,spike:2},pressure:"sell"} as AlertRule;
    const c={confirm:{buy:30,whales:500,spike:2}} as FeedCoin;
    expect(confirmed(rule,c)).toBe(true);
    expect(confirmed(rule,{} as FeedCoin)).toBe(false);
    expect(confirmed(rule,{...c,confirm:{buy:30,whales:499,spike:2}})).toBe(false);
  });
});
