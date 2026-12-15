import { usd } from "../format";

export interface FlowTile {
  key: string;
  label: string;
  net: number;
  volume: number;
  buyPct: number;
  chg?: number;
  href: string;
}

/** Money-flow map: one tile per coin. Size = how much traded, colour = who is winning (green buyers, red sellers). */
export default function FlowMap({ tiles, max = 60 }: { tiles: FlowTile[]; max?: number }) {
  const list = tiles.filter((t) => t.volume > 0).sort((a, b) => b.volume - a.volume).slice(0, max);
  if (!list.length) return <div className="empty">Waiting for data…</div>;
  const top = Math.sqrt(list[0].volume);
  return (
    <>
      <div className="flowmap">
        {list.map((t) => {
          const strength = Math.min(1, Math.abs(t.buyPct - 50) / 20); // 70%+ buys = full green
          const buy = t.buyPct >= 50;
          const bg = buy ? `rgba(46,229,157,${0.12 + strength * 0.6})` : `rgba(255,84,112,${0.12 + strength * 0.6})`;
          const w = Math.sqrt(t.volume) / top;
          return (
            <a key={t.key} href={t.href} className="tile" style={{ background: bg, flexGrow: Math.max(w * 10, 1), minWidth: 74 + w * 120, minHeight: 54 + w * 46 }}
              title={`${t.label}: ${usd(t.volume)} traded · ${t.buyPct.toFixed(1)}% buys · net ${usd(t.net, true)}`}>
              <b style={{ fontSize: 12 + w * 8 }}>{t.label}</b>
              <span>{usd(t.net, true)}</span>
              <span className="tile-sub">{t.buyPct.toFixed(0)}% buy{t.chg !== undefined ? ` · ${t.chg > 0 ? "+" : ""}${t.chg.toFixed(1)}%` : ""}</span>
            </a>
          );
        })}
      </div>
      <div className="maplegend small muted">
        <span>Tile size = money traded</span>
        <span className="lg"><i style={{ background: "rgba(255,84,112,.72)" }} />Sellers winning</span>
        <span className="lg"><i style={{ background: "rgba(255,255,255,.12)" }} />Balanced</span>
        <span className="lg"><i style={{ background: "rgba(46,229,157,.72)" }} />Buyers winning</span>
      </div>
    </>
  );
}
