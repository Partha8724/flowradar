import { gaps } from "./marketBars";

export type Rule = {
  side: "up" | "down"; multiple:number; pressure:number; streak:number; breakout:boolean;
  start:number; end:number; horizon:number; costs:number;
};
export const baseline:Rule={side:"up",multiple:1.5,pressure:55,streak:1,breakout:true,start:0,end:24,horizon:3,costs:0.2};
export function statsAt(bars:number[][], i:number, step:number) {
  if(i<20 || i>=bars.length) return null;
  const b=bars[i], last=bars.slice(i-20,i);
  if(gaps([...last,b],step)) return null;
  const high=Math.max(...last.map(x=>x[2])),low=Math.min(...last.map(x=>x[3]));
  const avg=last.reduce((v,r)=>v+r[5],0)/20;
  const buy=b[5]>0 && b[6]>=0 ? 100*b[6]/b[5] : null;
  const multiple=avg>0?b[5]/avg:0;
  const direction=b[4]>high?1:b[4]<low?-1:0;
  const rejected=!direction && (b[2]>high || b[3]<low);
  const backed=direction!==0 && buy!==null && multiple>=1.5 && (buy-50)*direction>=10;
  return {buy,multiple,high,low,direction,rejected,backed,change:100*(b[4]/b[1]-1)};
}
export function matches(bars:number[][],i:number,step:number,r:Rule) {
  const s=statsAt(bars,i,step);
  if(!s || s.multiple<r.multiple)return false;
  const sign=r.side==="up"?1:-1;
  if(r.breakout && s.direction!==sign)return false;
  if(r.pressure>0 && (s.buy===null || (sign===1?s.buy:100-s.buy)<r.pressure))return false;
  const hour=new Date((bars[i][0]+step+19800)*1000).getUTCHours();
  if(!(r.start<r.end?hour>=r.start&&hour<r.end:hour>=r.start||hour<r.end))return false;
  for(let j=0;j<r.streak;j++)if((bars[i-j][4]-bars[i-j][1])*sign<=0)return false;
  return true;
}

export function evaluateRule(bars:number[][],step:number,r:Rule){
  const events:{time:number; change:number; net:number}[]=[];
  for(let i=20;i+r.horizon<bars.length;i++){
    if(!matches(bars,i,step,r) || gaps(bars.slice(i,i+r.horizon+1),step))continue;
    // Use the next open after a confirmed close; never include future prices in the trigger.
    const change=(bars[i+r.horizon][4]/bars[i+1][1]-1)*100;
    events.push({time:bars[i][0]+step,change,net:change*(r.side==="up"?1:-1)-r.costs});
    i+=r.horizon-1;
  }
  return events;
}

export function outcomes(bars:number[][], t:number) {
  // First complete minute following an event, never the already-open bar.
  const start=Math.ceil(t/60000)*60;
  const i=bars.findIndex(b=>b[0]===start);
  return [5,15,60].map(n=>i<0 || i+n>bars.length || gaps(bars.slice(i,i+n),60)
    ? null : (bars[i+n-1][4]/bars[i][1]-1)*100);
}

export function simulateINR(events:{net:number}[], capital:number){
  let cash=capital, peak=cash, drawdown=0, count=0;
  for(const event of events){
    if(cash<=0)break;
    cash=Math.max(0,cash*(1+event.net/100));
    peak=Math.max(peak,cash);
    drawdown=Math.max(drawdown,100*(1-cash/peak));
    count++;
  }
  return {cash,drawdown,count};
}
