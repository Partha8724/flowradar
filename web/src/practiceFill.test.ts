import {describe,it,expect} from "vitest";
import {freshPrint,paperFill} from "./practiceFill";
import {newPaper,stats} from "./replay";
import type {Trade} from "./types";

const tick:Trade=[20000,100,1,true,100];
describe("practice fills",()=>{
  it("blocks delayed, missing, future and invalid prints",()=>{
    expect(freshPrint(tick,30000)).toBe(true);
    for(const t of [undefined,tick,[31000,10,1,true,10] as Trade,[29999,NaN,1,true,10] as Trade])
      expect(()=>paperFill(newPaper(),"spot","buy",100,t,30001)).toThrow();
  });
  it("charges both sides and keeps the journal in balance",()=>{
    for(const side of ["buy","sell"] as const){
      const open=paperFill(newPaper(),"futures",side,100,tick,20000);
      expect(open.pos?.side).toBe(side==="buy"?"long":"short");
      expect(()=>paperFill(open,"futures",side,100,tick,20000)).toThrow();
      const flat=paperFill(open,"futures","close",0,tick,20000);
      expect(flat.pos).toBeNull();
      expect(stats(flat).net).toBeCloseTo(-0.20,2);
      expect(flat.cash).toBeCloseTo(10000+stats(flat).net);
    }
  });
  it("rejects spot shorts and invalid sizes",()=>{
    expect(()=>paperFill(newPaper(),"spot","sell",10,tick,20000)).toThrow();
    for(const size of [0,NaN,Infinity,10001])
      expect(()=>paperFill(newPaper(),"spot","buy",size,tick,20000)).toThrow();
  });
});
