import { useEffect, useMemo, useState } from "react";
import { apiGet } from "../api";
import { useZoneFlow, zonesOf } from "../zones";
import ZoneLive from "./ZoneLive";

type Levels = Parameters<typeof zonesOf>[0] & { candles: number[][] };

/** The coin page's own zones: hourly support, resistance, demand and supply with the live trades inside them. */
export default function CoinZones({ symbol }: { symbol: string }) {
  const [d, setD] = useState<{ sym: string; v: Levels } | null>(null);
  useEffect(() => {
    let gone = false;
    const load = () => apiGet<Levels>(`/api/learn/${symbol}?tf=1h`).then((v) => { if (!gone) setD({ sym: symbol, v }); }).catch(() => undefined);
    void load();
    const iv = window.setInterval(load, 60_000);
    return () => { gone = true; window.clearInterval(iv); };
  }, [symbol]);
  const v = d?.sym === symbol ? d.v : null;
  const zones = useMemo(() => { const c = v?.candles[v.candles.length - 1]; return v && c ? zonesOf(v, c[4], { levels: true, zones: true, gaps: false }).slice(0, 6) : []; }, [v]);
  const flow = useZoneFlow(symbol, zones);
  return <ZoneLive d={flow.d} zones={flow.zones} title="Live zones (1-hour chart)" />;
}
