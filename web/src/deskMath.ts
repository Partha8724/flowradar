export type Rule={entry:"breakout"|"cross"|"dip";length:number;volume:number;buy:number;stop:number;target:number;hold:number;trend:boolean;exit:boolean};
export const defaults:Rule={entry:"breakout",length:12,volume:1.4,buy:55,stop:1,target:2,hold:12,trend:true,exit:true};
export function valid(r:Rule){
  return Number.isInteger(r.length)&&r.length>=3&&r.length<=60&&Number.isInteger(r.hold)&&r.hold>=1&&r.hold<=100&&
    r.volume>=0&&r.volume<=20&&r.buy>=0&&r.buy<=100&&r.stop>=.1&&r.stop<=50&&r.target>=.1&&r.target<=100;
}
export type Fill={at:number;end:number;entry:number;exit:number;net:number;reason:string;regime:string};
type Position={at:number;entry:number;age:number;regime:string};
const fee=.001,slip=.0005;
const mean=(bars:number[][],col:number)=>bars.reduce((v,b)=>v+b[col],0)/bars.length;
export function simulate(rows:number[][],rule:Rule,start:number,end=rows.length){
  let position:Position|undefined,capital=100,peak=100,dd=0;
  const trades:Fill[]=[];
  if(!valid(rule))throw Error("Invalid settings");
  for(let i=Math.max(start,rule.length+2);i<end;i++){
    const prev=rows[i-1],bar=rows[i];
    const prior=rows.slice(i-rule.length-1,i-1);
    const avg=mean(prior,4);
    const older=mean(rows.slice(i-rule.length-2,i-2),4);
    const regime=avg>older?"Rising average":avg<older?"Falling average":"Flat average";
    const breakout=prev[4]>Math.max(...prior.map(x=>x[2]));
    const cross=prev[4]>avg&&rows[i-2][4]<=older;
    const dip=prev[3]<avg&&prev[4]>avg&&prev[4]>prev[1];
    const signal=rule.entry==="cross"?cross:rule.entry==="dip"?dip:breakout;
    if(!position && signal && (!rule.trend||avg>older) && prev[5]>0 &&
      prev[5]>=rule.volume*mean(prior,5) && (!rule.buy || prev[6]>=0&&100*prev[6]/prev[5]>=rule.buy)){
      position={at:bar[0],entry:bar[1]*(1+slip),age:0,regime};
    }
    if(!position)continue;
    const {at,entry}=position;
    const stop=entry*(1-rule.stop/100),target=entry*(1+rule.target/100);
    let fill=0,reason="";
    if(bar[1]<=stop){fill=bar[1];reason="Gap stop"}
    else if(bar[1]>=target){fill=target;reason="Target"}
    else if(rule.exit&&position.age>0&&prev[4]<avg){fill=bar[1];reason="Below average"}
    else if(bar[3]<=stop){fill=stop;reason="Stop"}
    else if(bar[2]>=target){fill=target;reason="Target"}
    else if(position.age+1>=rule.hold){fill=bar[4];reason="Time"}
    if(!fill){position.age++;continue}
    const exit=fill*(1-slip);
    const net=100*(exit*(1-fee)/(entry*(1+fee))-1);
    capital*=1+net/100;
    peak=Math.max(peak,capital);dd=Math.max(dd,100*(1-capital/peak));
    trades.push({at,end:bar[0],entry,exit,net,reason,regime:position.regime});
    position=undefined;
  }
  return {trades,position,net:capital-100,dd,wins:trades.filter(t=>t.net>0).length};
}

export type Profitable={opened:number;closed:number|null;net:number;symbol:string};
export function breakdown(trips:Profitable[]){
  const closed=trips.filter(t=>t.closed&&Number.isFinite(t.net)).sort((a,b)=>a.closed!-b.closed!);
  const daily=new Map<string,number>(),hours=new Map<string,number>(),symbols=new Map<string,number>();
  let total=0,peak=0,dd=0,wins=0,losses=0,won=0,lost=0,streak=0,worst=0;
  for(const t of closed){
    const date=new Date(t.closed!).toISOString().slice(0,10),hour=new Date(t.opened).toISOString().slice(11,13)+":00";
    daily.set(date,(daily.get(date)||0)+t.net);
    hours.set(hour,(hours.get(hour)||0)+t.net);
    symbols.set(t.symbol,(symbols.get(t.symbol)||0)+t.net);
    total+=t.net;peak=Math.max(total,peak);dd=Math.max(dd,peak-total);
    if(t.net>0){wins++;won+=t.net}
    if(t.net<0){losses++;lost-=t.net;streak++}else streak=0;
    worst=Math.max(streak,worst);
  }
  const rank=(map:Map<string,number>)=>Array.from(map).sort((a,b)=>b[1]-a[1]);
  return {daily:Array.from(daily),hours:rank(hours),symbols:rank(symbols),dd,worst,payoff:wins&&losses?(won/wins)/(lost/losses):null};
}

export type Frame=[number,number[],number[]];
export function bookLevels(flat:number[]){
  const result=new Map<number,number>();
  for(let i=0;i+1<flat.length;i+=2){
    const p=flat[i],qty=flat[i+1];
    if(p>0&&qty>0&&Number.isFinite(p*qty))result.set(p,p*qty);
  }
  return result;
}
// Only compare prices inside the overlapping portion of the two depth snapshots.
export function bookChange(before:number[],after:number[]){
  const a=bookLevels(before),b=bookLevels(after);
  const keys=[...new Set([...a.keys(),...b.keys()])];
  const lo=Math.max(Math.min(...a.keys()),Math.min(...b.keys()));
  const hi=Math.min(Math.max(...a.keys()),Math.max(...b.keys()));
  if(lo>hi)return null;
  let added=0,removed=0;
  for(const p of keys)if(p>=lo&&p<=hi){
    const change=(b.get(p)||0)-(a.get(p)||0);
    if(change>0)added+=change;else removed-=change;
  }
  return {added,removed};
}
