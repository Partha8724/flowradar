import { POSITION_LABEL } from "../alerts";
import { pct, price, qty, time, usd } from "../format";
import { useLive } from "../store";
import type { Market, PositionsDetail, PositionState } from "../types";

const STATE: Record<PositionState, { text: string; cls: string; hint: string }> = {
  NEW_LONGS: { text: "Big money is opening LONGS", cls: "up", hint: "More positions opened while buyers pushed — new bets on price going up." },
  NEW_SHORTS: { text: "Big money is opening SHORTS", cls: "down", hint: "More positions opened while sellers pushed — new bets on price going down." },
  SHORTS_CLOSING: { text: "Shorts are closing", cls: "up", hint: "Positions closed while buyers pushed — short sellers buying back." },
  LONGS_CLOSING: { text: "Longs are closing", cls: "down", hint: "Positions closed while sellers pushed — long holders taking profit or exiting." },
  FLAT: { text: "No big position change", cls: "muted", hint: "Open positions barely moved in the last 5 minutes." },
};

function SplitBar({ long, label }: { long?: number; label: string }) {
  if (long === undefined) return null;
  return (
    <div className="lsrow">
      <div className="row between small">
        <span className="muted">{label}</span>
        <span><b className="up">{long.toFixed(0)}% long</b>, <b className="down">{(100 - long).toFixed(0)}% short</b></span>
      </div>
      <div className="lsbar"><span style={{ width: `${long}%` }} /></div>
    </div>
  );
}

export default function BigTraders({ market, symbol, base, p }: { market: Market; symbol: string; base: string; p?: PositionsDetail | null }) {
  // futures can be switched off on this server: then the futures page only bounces back here
  const hasFutures = useLive((s) => s.markets).includes("futures");
  if (market === "spot") {
    return (
      <section className="card bigtraders">
        <h3>Big traders</h3>
        <p className="muted small">Long and short positions only exist on futures.</p>
        {hasFutures ? (
          <a href={`#/coin/futures/${symbol}`} className="small">See who is going long or short on {base} futures</a>
        ) : (
          <a href="#/whales/bigtraders" className="small">See who is going long or short on BTC and ETH</a>
        )}
      </section>
    );
  }
  const st = STATE[p?.state_5m ?? "FLAT"];
  const ready = p && p.oi_usd !== undefined;
  return (
    <section className="card bigtraders">
      <div className="row between">
        <h3>Big traders</h3>
        <span className="muted small">futures positions</span>
      </div>
      {!ready ? (
        <div className="muted small">
          {p?.error ?? "Loading open positions from Binance…"}
        </div>
      ) : (
        <>
          <div className={`stateline ${st.cls}`}>
            <b>{st.text}</b>
            <div className="small muted">{st.hint}</div>
          </div>
          <SplitBar long={p.top?.top_long_pct} label="Top traders" />
          <SplitBar long={p.top?.all_long_pct} label="All traders" />
          <div className="kv">
            <div><span className="muted">Open now</span><b>{usd(p.oi_usd)}</b><span className="muted small">{qty(p.oi_coins ?? 0)} {base}</span></div>
            <div>
              <span className="muted">Change 5m</span>
              <b className={(p.oi_chg_5m_usd ?? 0) >= 0 ? "up" : "down"}>{p.oi_chg_5m_usd !== undefined ? usd(p.oi_chg_5m_usd, true) : "—"}</b>
              <span className="muted small">{p.oi_chg_5m_pct !== undefined ? pct(p.oi_chg_5m_pct) : "collecting…"}</span>
            </div>
            <div>
              <span className="muted">Change 1h</span>
              <b className={(p.oi_chg_1h_usd ?? 0) >= 0 ? "up" : "down"}>{p.oi_chg_1h_usd !== undefined ? usd(p.oi_chg_1h_usd, true) : "—"}</b>
              <span className="muted small">{p.oi_chg_1h_pct !== undefined ? pct(p.oi_chg_1h_pct) : "collecting…"}</span>
            </div>
          </div>
          {p.liq_1h && (
            <div className="row between small liqline">
              <span className="muted">Liquidated 1h</span>
              <span><span className="down">Longs {usd(p.liq_1h.long_usd)}</span>, <span className="up">Shorts {usd(p.liq_1h.short_usd)}</span></span>
            </div>
          )}
          <h4 style={{ marginTop: 12 }}>Latest big moves</h4>
          {(p.events?.length ?? 0) === 0 && <div className="muted small">Nothing big yet — new moves appear here live.</div>}
          {p.events?.slice().reverse().slice(0, 8).map((e) => {
            const l = POSITION_LABEL[e.kind];
            return (
              <div key={`${e.time}${e.kind}`} className="posrow">
                <span className="muted">{time(e.time)}</span>
                <span className={`postag ${l?.kind === "buy" ? "up" : "down"}`}>{l?.title.replace("BIG TRADERS ", "") ?? e.kind}</span>
                <span className="posval"><b>{usd(e.usd)}</b><span className="muted">{price(e.price)}</span></span>
              </div>
            );
          })}
        </>
      )}
    </section>
  );
}
