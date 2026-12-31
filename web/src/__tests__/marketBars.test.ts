import { it, expect } from "vitest";
import {cleanBars, gaps} from "../marketBars";

it("orders and corrects repeated candles, discarding malformed data",()=>{
  const a=[60,10,12,8,11,8,3], b=[120,11,12,10,11,3,2];
  expect(cleanBars([b,a,[120,11,13,9,12,9,20],[180,11,10,9,12,8,1],[240,NaN,1,1,1,1,1]])).toEqual([a,[120,11,13,9,12,9,-1]]);
  expect(gaps([a,b],60)).toBe(false);
  expect(gaps([a,[180,1,1,1,1,1,1]],60)).toBe(true);
});
