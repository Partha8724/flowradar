import { useEffect, useMemo, useState } from "react";
import LevelMap from "./LevelMap";
import {zoneId,follow} from "../levelMap";
import type { ZoneLayer } from "../zoneLayer";
import { picked, PICKS, useZoneFlow, useZones, zonesOf, type Pick } from "../zones";

const KEY = "fr.chartZones";
type Choice = Pick | "off";
const read = (): Choice => { try { const v = localStorage.getItem(KEY) as Choice | null; return v && (v === "off" || PICKS.some(([k]) => k === v)) ? v : "levels"; } catch { return "levels"; } };

/** The "Live zones" menu of a chart: which zones to draw on it, with the buys and sells inside them. */
export default function ZonePick({ layer, symbol, tf,market,paused=false }: { market?:string;paused?:boolean;layer: ZoneLayer; symbol: string; tf: string }) {
  const [pin,select]=useState("");
  const [win,change]=useState<"1m"|"5m"|"1h">("5m");
  const [pick, setPick] = useState<Choice>(read);
  const { v, err } = useZones(symbol, tf, pick !== "off");
  const zones = useMemo(() => (v && pick !== "off" ? zonesOf(v, v.price ?? 0, picked(pick)).slice(0, market?16:8) : []), [v, pick,market]);
  const flow = useZoneFlow(symbol, zones);
  const d=flow.d;
  const factor=market&&d ? (d.quotes?.[market]??0)/d.price:1;
  const available=!paused&&factor>.97&&factor<1.03;
  const index=zones.findIndex(z=>zoneId(z)===pin);
  const focus=index>=0?index:d&&zones.length?follow(zones,d):-1;
  useEffect(() => {
    const scaled=flow.zones.map(z=>({...z,lo:z.lo*factor,hi:z.hi*factor,anchor:z.anchor?[z.anchor[0],z.anchor[1]*factor,z.anchor[2]] as [number,number,number]:undefined}));
    if(market)layer.labels=false;
    layer.set(pick==="off"||!available?[]:scaled,d,win,focus);
  }, [layer, flow.zones, d, pick,focus,win,factor,available,market]);
  const paid = !!v?.limited && pick !== "off" && pick !== "levels";
  return (
    <><span className="zpick">
      <select value={pick} aria-label="Live zones on this chart" onChange={(e) => { const p = e.target.value as Choice; setPick(p); try { localStorage.setItem(KEY, p); } catch { /* ignore */ } }}>
        <option value="off">Live zones: off</option>
        {PICKS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
      </select>
      {(err === "locked" || paid) && <a className="small" href="#/pricing">In trial, Lite and Pro</a>}
      {flow.err === "none" && <span className="small muted">No live trades for this coin</span>}
    </span>
    {market&&d&&pick!=="off"&&(available?<div style={{minWidth:0}}>
      <div className="toolbar wrap"><span className="muted small">{v?.tf??tf} levels · {market} price scale</span>
        {(["1m","5m","1h"] as const).map(w=><button key={w} aria-pressed={w===win} onClick={()=>change(w)}>{w}</button>)}
        <a href={"#/charts/big/"+symbol.replace(/USDT$/,"")+"/"+(v?.tf??tf)}>Big chart ↗</a></div>
      <LevelMap compact data={{...d,price:d.price*factor}} zones={zones.map(z=>({...z,lo:z.lo*factor,hi:z.hi*factor}))} win={win}
        pin={index<0?"":zoneId({...zones[index],lo:zones[index].lo*factor,hi:zones[index].hi*factor})}
        select={id=>{const match=zones.find(z=>zoneId({...z,lo:z.lo*factor,hi:z.hi*factor})===id);select(match?zoneId(match):"");}}/>
    </div>:<small className="muted">Level overlay paused · matching prices unavailable</small>)}</>
  );
}
