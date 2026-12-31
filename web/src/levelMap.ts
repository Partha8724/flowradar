import {liquidity, trendlines} from "./indicators";
import type {Win,ZoneDef,ZoneAnswer,ZoneFlow} from "./zones";

export function structuralBands(rows:number[][],half:number,show:{trend?:boolean;liquidity?:boolean}){
  const out:ZoneDef[]=[];
  const b=rows.slice(-160).map(([t,o,h,l,c])=>({t,o,h,l,c,v:0}));
  if(b.length<17)return out;
  const step=b[1].t-b[0].t;
  if(step<=0||b.some((x,i)=>i>0&&x.t-b[i-1].t!==step))return out;
  if(show.liquidity)for(const p of liquidity(b)){
    if(p.swept!==null)continue;
    out.push({key:"liq"+b[p.i].t+p.high,label:p.high?"Liquidity high":"Liquidity low",
      kind:"warn",lo:p.price-half,hi:p.price+half,t:b[p.i].t});
  }
  if(show.trend)for(const {a,b:p,broken} of trendlines(b)){
    if(broken)continue;
    const y=a.price+(p.price-a.price)*(b.length-1-a.i)/(p.i-a.i);
    out.push({key:"trend"+a.high+b[a.i].t,label:a.high?"Falling trend":"Rising trend",
      kind:a.high?"down":"up",lo:y-half,hi:y+half,t:b[b.length-1].t,anchor:[b[a.i].t,a.price,b[b.length-1].t]});
  }
  return out;
}
export const zoneId=(z:ZoneDef)=>[z.key,z.lo,z.hi].join("/");
export function follow(zones:ZoneDef[],data:ZoneAnswer){
  const inside=data.zones.findIndex(z=>z.inside);
  const gap=(x:ZoneDef)=>Math.max(x.lo-data.price,data.price-x.hi,0);
  return inside>=0?inside:zones.reduce((best,z,j)=>gap(z)<gap(zones[best])?j:best,0);
}
export function evidence(data:ZoneAnswer,f:ZoneFlow,w:Win){
  const s=f.win[w],p=f.pos?.[w], now=data.now;
  const fresh=(t?:number|null,ms=15000)=>!!t && now>=t-1500 && now-t<=ms;
  const markets=Object.values(data.ticks??{});
  const live=markets.length>0 && markets.every(t=>fresh(t));
  const oi=fresh(data.oi_time,60000)&&fresh(data.ticks?.futures)&&p?.long_pressure!=null&&p.short_pressure!=null;
  const tilt=(a:number,b:number)=>a+b<=0?0:a>=1.5*b?1:b>=1.5*a?-1:0;
  const checks=[
    {name:"Trade value",v:live&&s.trades>=20?tilt(s.buy,s.sell):null},
    {name:"Large trades",v:live&&f.large?.[w]&&f.large[w][0]+f.large[w][1]>0?tilt(...f.large[w]):null},
    {name:"Resting orders",v:live&&f.wait&&f.wait[0]+f.wait[1]>0?tilt(...f.wait):null},
    {name:"New exposure",v:oi&&p&&p.new_long+p.new_short>0?tilt(p.new_long,p.new_short):null}
  ];
  // Large trades overlap total volume. Require separate book and OI agreement.
  const [trades,large,book,positions]=checks.map(c=>c.v);
  const bias=f.inside&&live&&fresh(data.ticks?.futures)&&trades&&trades===book&&trades===positions&&large!==-trades?trades:0;
  return {checks,bias,live,oi};
}
export function nextLevels(zones:ZoneDef[],z:ZoneDef){
  const above=zones.filter(a=>a.lo>z.hi).sort((a,b)=>a.lo-b.lo)[0];
  const below=zones.filter(a=>a.hi<z.lo).sort((a,b)=>b.hi-a.hi)[0];
  return {above,below};
}
