import { useMemo } from "react";
import { useZoneFlow, useZones, zonesOf } from "../zones";
import ZoneLive from "./ZoneLive";

/** The coin page's own zones: hourly support, resistance, demand, supply and order blocks with the live trades inside them. */
export default function CoinZones({ symbol }: { symbol: string }) {
  const { v } = useZones(symbol, "1h");
  const zones = useMemo(() => (v ? zonesOf(v, v.price ?? 0, { levels: true, zones: true, blocks: true, gaps: false }).slice(0, 8) : []), [v]);
  const flow = useZoneFlow(symbol, zones);
  return (
    <>
      <a className="card stcta" href={`#/zones/${symbol.replace(/USDT$/, "")}/15m`}><span><b>Big live zone chart</b><small className="muted">Real buys and sells inside each zone and order block.</small></span><span className="btn-white">Open</span></a>
      <ZoneLive d={flow.d} zones={flow.zones} title="Live zones (1-hour chart)" />
    </>
  );
}
