import { useEffect, useMemo, useState } from "react";
import type { ZoneLayer } from "../zoneLayer";
import { picked, PICKS, useZoneFlow, useZones, zonesOf, type Pick } from "../zones";

const KEY = "fr.chartZones";
type Choice = Pick | "off";
const read = (): Choice => { try { const v = localStorage.getItem(KEY) as Choice | null; return v && (v === "off" || PICKS.some(([k]) => k === v)) ? v : "levels"; } catch { return "levels"; } };

/** The "Live zones" menu of a chart: which zones to draw on it, with the buys and sells inside them. */
export default function ZonePick({ layer, symbol, tf }: { layer: ZoneLayer; symbol: string; tf: string }) {
  const [pick, setPick] = useState<Choice>(read);
  const { v, err } = useZones(symbol, tf, pick !== "off");
  const zones = useMemo(() => (v && pick !== "off" ? zonesOf(v, v.price ?? 0, picked(pick)).slice(0, 8) : []), [v, pick]);
  const flow = useZoneFlow(symbol, zones);
  useEffect(() => { layer.set(pick === "off" ? [] : flow.zones, flow.d, "5m"); }, [layer, flow.zones, flow.d, pick]);
  const paid = !!v?.limited && pick !== "off" && pick !== "levels";
  return (
    <span className="zpick">
      <select value={pick} aria-label="Live zones on this chart" onChange={(e) => { const p = e.target.value as Choice; setPick(p); try { localStorage.setItem(KEY, p); } catch { /* ignore */ } }}>
        <option value="off">Live zones: off</option>
        {PICKS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
      </select>
      {(err === "locked" || paid) && <a className="small" href="#/pricing">In trial, Lite and Pro</a>}
      {flow.err === "none" && <span className="small muted">No live trades for this coin</span>}
    </span>
  );
}
