import { usd } from "../format";
import CoinIcon from "./CoinIcon";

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
  if (!list.length) return <div className="flowmap">{Array.from({ length: 18 }, (_, i) => <div key={i} className="skel" style={{ flexGrow: 18 - i, minWidth: 80, height: 60 + (i < 4 ? 40 : 0), borderRadius: 12 }} />)}</div>;
  const top = Math.sqrt(list[0].volume);
  return (
    <>
      <div className="flowmap">
        {list.map((t) => {
          const strength = Math.min(1, Math.abs(t.buyPct - 50) / 20); // 70%+ buys = full green
          const buy = t.buyPct >= 50;
          const a = 0.1 + strength * 0.55;
          const bg = buy
            ? `linear-gradient(160deg, rgba(48,209,88,${a + 0.08}), rgba(48,209,88,${a * 0.6}))`
            : `linear-gradient(160deg, rgba(255,69,58,${a + 0.08}), rgba(255,69,58,${a * 0.6}))`;
          const w = Math.sqrt(t.volume) / top;
          return (
            <a key={t.key} href={t.href} className="tile" style={{ background: bg, flexGrow: Math.max(w * 10, 1), minWidth: 74 + w * 120, minHeight: 54 + w * 46 }}
              title={`${t.label}: ${usd(t.volume)} traded · ${t.buyPct.toFixed(1)}% buys · net ${usd(t.net, true)}`}>
              <span className="tilehead"><CoinIcon base={t.label} size={Math.round(16 + w * 10)} /><b style={{ fontSize: 12 + w * 8 }}>{t.label}</b></span>
              <span>{usd(t.net, true)}</span>
              <span className="tile-sub">{t.buyPct.toFixed(0)}% buy{t.chg !== undefined ? ` · ${t.chg > 0 ? "+" : ""}${t.chg.toFixed(1)}%` : ""}</span>
            </a>
          );
        })}
      </div>
      <div className="maplegend small muted">
        <span>Tile size = money traded</span>
        <span className="lg"><i style={{ background: "rgba(255,69,58,.65)" }} />Sellers winning</span>
        <span className="lg"><i style={{ background: "rgba(255,255,255,.12)" }} />Balanced</span>
        <span className="lg"><i style={{ background: "rgba(48,209,88,.65)" }} />Buyers winning</span>
      </div>
    </>
  );
}
