import { usd } from "../format";
import { zoneSignal, type Pos } from "../zones";

/** Estimated longs and shorts of one zone, and what they say in plain words. */
export default function ZonePositions({ p, big = false }: { p: Pos | null | undefined; big?: boolean }) {
  if (!p) return null;
  const sig = zoneSignal(p);
  return (
    <div className={`zpos ${big ? "big" : ""}`}>
      {sig && <b className={`zsig ${sig.kind}`}>{sig.text}</b>}
      <div className="znums">
        <span><b className="num up">{usd(p.new_long)}</b><small>new longs</small></span>
        <span><b className="num down">{usd(p.new_short)}</b><small>new shorts</small></span>
        <span><b className="num">{usd(p.long_close)}</b><small>longs closed</small></span>
        <span><b className="num">{usd(p.short_close)}</b><small>shorts closed</small></span>
      </div>
      <small className="muted">Estimated from futures open interest.</small>
    </div>
  );
}
