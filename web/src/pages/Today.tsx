import { useEffect, useMemo, useState } from "react";
import CoinIcon, { FxIcon } from "../components/CoinIcon";
import { useArena } from "../components/BotArena";
import { TrialOrPro, useAccess, useCan } from "../components/Billing";
import { live, useLive } from "../store";
import { pct, price, qty, usd, plural } from "../format";
import { DeltaBar } from "../components/SignalTag";
import FlowMap, { type FlowTile } from "../components/FlowMap";
import type { Market, MT5View, TodayRow, WindowKey } from "../types";
import { Icon, Rank } from "../components/Icon";
import DataState from "../components/DataState";
import DailyNote from "../components/DailyNote";

type MapSource = "today" | WindowKey;

function Top({ title, icon, hint, rows, value, cls, loaded, locked, emptyText }: {
  title: string; icon?: string; hint: string; rows: TodayRow[]; market: Market;
  value: (r: TodayRow) => JSX.Element | string; cls?: (r: TodayRow) => string;
  loaded: boolean; locked: number; emptyText: string;
}) {
  return (
    <section className="card top10">
      <h2 className="row ct">{icon && <Icon name={icon} size={15} />}{title}</h2>
      <div className="muted small hint">{hint}</div>
      <DataState loaded={loaded} empty={rows.length === 0} locked={locked} emptyText={emptyText} rows={5}>
      {rows.map((r, i) => (
        <a key={r.symbol} className="t10row" href={`#/coin/${(r as TodayRow & { market: Market }).market}/${r.symbol}`}>
          <span className="rank">{i + 1}</span>
          <span className="coincell"><CoinIcon base={r.base} size={22} /><b>{r.base}</b></span>
          <span className={`num ${cls ? cls(r) : ""}`}>{value(r)}</span>
          <DeltaBar buyPct={r.buy_pct} />
        </a>
      ))}
      </DataState>
    </section>
  );
}

/** Binance's day starts at 00:00 UTC; show that moment in the visitor's own clock, e.g. "05:30 (00:00 UTC)". */
const DAY_START = (() => {
  const d = new Date();
  const start = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()));
  const local = start.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
  return local === "00:00" && new Date().getTimezoneOffset() === 0 ? "00:00 UTC" : `${local} your time (00:00 UTC)`;
})();

export default function Today() {
  const markets = useLive((s) => s.markets);
  const today = useLive((s) => s.today);
  const scanner = useLive((s) => s.scanner);
  const metals = useLive((s) => s.metals);
  const owner = useAccess()?.tier === "owner";
  const canFx = useCan("forex");
  const [market, setMarket] = useState<Market>("futures");
  const [popularOnly, setPopularOnly] = useState(false);
  const [src, setSrc] = useState<MapSource>("today");
  const eff: Market = markets.length && !markets.includes(market) ? markets[0] : market;

  useEffect(() => {
    live.watchToday(eff);
    live.watchMetals(true);
    return () => {
      live.watchToday(null);
      live.watchMetals(false);
    };
  }, [eff]);
  useEffect(() => {
    if (src === "today") return;
    live.watchScanner(eff, src);
    return () => live.watchScanner(null);
  }, [eff, src]);

  const rows = useMemo(() => {
    const r = today && today.market === eff ? today.rows : [];
    return r.filter((x) => !popularOnly || x.popular).map((x) => ({ ...x, market: eff }));
  }, [today, eff, popularOnly]);

  const todayLocked = useLive((s) => s.todayLocked);
  const loaded = !!today && today.market === eff;
  const st = { loaded, locked: todayLocked };
  const by = (f: (r: TodayRow) => number, n = 10, positiveOnly = false) =>
    [...rows].filter((r) => !positiveOnly || f(r) > 0).sort((a, b) => f(b) - f(a)).slice(0, n);

  const tiles: FlowTile[] = useMemo(() => {
    if (src === "today") {
      return rows.map((r) => ({ key: r.symbol, label: r.base, net: r.net_usd, volume: r.volume_usd, buyPct: r.buy_pct, chg: r.chg_pct, href: `#/coin/${eff}/${r.symbol}` }));
    }
    const sr = scanner && scanner.market === eff && scanner.window === src ? scanner.rows : [];
    // one price window per screen: this page shows the change Today (UTC) for every coin, whatever the flow window
    const dayChg = new Map(rows.map((r) => [r.symbol, r.chg_pct]));
    return sr.filter((r) => !popularOnly || r.popular).map((r) => ({
      key: r.symbol, label: r.base, net: r.delta_usd, volume: r.volume_usd, buyPct: r.buy_pct, chg: dayChg.get(r.symbol), href: `#/coin/${eff}/${r.symbol}`,
    }));
  }, [src, rows, scanner, eff, popularOnly]);

  const totals = useMemo(() => {
    let b = 0, s = 0;
    rows.forEach((r) => { b += r.buy_usd; s += r.sell_usd; });
    return { b, s };
  }, [rows]);

  const fx: MT5View[] = metals ? Object.values(metals.symbols).filter((s) => s.chg_pct !== null) : [];
  const fxMovers = [...fx].sort((a, b) => Math.abs(b.chg_pct ?? 0) - Math.abs(a.chg_pct ?? 0)).slice(0, 10);
  const fxActive = fx.filter((s) => s.ticks_1m !== null).sort((a, b) => (b.tick_activity ?? 0) - (a.tick_activity ?? 0)).slice(0, 10);

  return (
    <div className="page">
      <div className="pagehead">
        <div>
          <h1>Today</h1>
          <p>Where the money went since {DAY_START}.</p>
        </div>
      </div>
      <DailyNote />
      <div className="toolbar">
        <div className="seg">
          {(["spot", "futures"] as Market[]).map((m) => (
            <button key={m} className={eff === m ? "on" : ""} disabled={markets.length > 0 && !markets.includes(m)} title={markets.length > 0 && !markets.includes(m) ? "Not available on this server - Binance blocks it from here (works when FlowRadar runs on your PC)" : undefined} onClick={() => setMarket(m)}>
              {m === "spot" ? "Spot" : "Futures"}
            </button>
          ))}
        </div>
        <div className="seg">
          <button className={!popularOnly ? "on" : ""} onClick={() => setPopularOnly(false)}>All coins</button>
          <button className={popularOnly ? "on" : ""} onClick={() => setPopularOnly(true)}>Popular</button>
        </div>
        <span className="muted small">
          So far today: <b className="up">{usd(totals.b)}</b> bought and <b className="down">{usd(totals.s)}</b> sold, Binance's own totals
        </span>
      </div>

      <TodayLock />
      <TopBots />

      <section className="card">
        <div className="row between">
          <h2 className="ct">Money flow map</h2>
          <div className="seg small">
            {(["today", "1h", "15m", "5m"] as MapSource[]).map((s) => (
              <button key={s} className={src === s ? "on" : ""} onClick={() => setSrc(s)}>{s === "today" ? "Today" : s}</button>
            ))}
          </div>
        </div>
        <FlowMap tiles={tiles} chgLabel="Today (UTC)" />
      </section>

      <div className="top10grid">
        <Top title="Most buying today" {...st} emptyText="No coin has more buying than selling today." icon="arrowup" hint="Biggest net money in (bought − sold)" rows={by((r) => r.net_usd, 10, true)} market={eff} value={(r) => usd(r.net_usd, true)} cls={() => "up"} />
        <Top title="Most selling today" {...st} emptyText="No coin has more selling than buying today." icon="arrowdown" hint="Biggest net money out" rows={by((r) => -r.net_usd, 10, true)} market={eff} value={(r) => usd(r.net_usd, true)} cls={() => "down"} />
        <Top title="Most active traders" {...st} emptyText="No trades counted yet today." icon="flame" hint="Number of trades today" rows={by((r) => r.trades)} market={eff} value={(r) => `${qty(r.trades)} trades`} />
        <Top title="Highest volume" {...st} emptyText="No volume counted yet today." icon="coins" hint="Total money traded today" rows={by((r) => r.volume_usd)} market={eff} value={(r) => usd(r.volume_usd)} />
        <Top title="Top gainers" {...st} emptyText="No coin is up today." icon="trend" hint={`Price change Today (UTC), since ${DAY_START}`} rows={by((r) => r.chg_pct, 10, true)} market={eff} value={(r) => `${pct(r.chg_pct)}, ${price(r.price)}`} cls={(r) => (r.chg_pct >= 0 ? "up" : "down")} />
        <Top title="Top losers" {...st} emptyText="No coin is down today." icon="trenddown" hint={`Price change Today (UTC), since ${DAY_START}`} rows={by((r) => -r.chg_pct, 10, true)} market={eff} value={(r) => `${pct(r.chg_pct)}, ${price(r.price)}`} cls={(r) => (r.chg_pct >= 0 ? "up" : "down")} />
      </div>

      <h2 className="sectionh">Forex & gold today (MT5)</h2>
      {fx.length === 0 ? (
        <div className="empty small">{!canFx ? <span>Gold &amp; forex movers are part of Pro. <a href="#/pricing">See plans</a></span> : <DataState loaded={metals !== null} empty emptyText={owner ? "No MT5 data. Open MetaTrader 5 and start \"FlowRadar MT5 Bridge\" to see forex movers here." : "Forex data is offline right now."}>{null}</DataState>}</div>
      ) : (
        <div className="cards2">
          <section className="card top10">
            <h3 className="ct">Biggest movers today</h3>
            {fxMovers.map((s, i) => (
              <div key={s.symbol} className="t10row">
                <span className="rank">{i + 1}</span><span className="coincell"><FxIcon symbol={s.symbol} size={22} /><b>{s.symbol}</b></span>
                <span className={`num ${(s.chg_pct ?? 0) >= 0 ? "up" : "down"}`}>{pct(s.chg_pct, 2)}</span>
                <DeltaBar buyPct={s.pressure?.["15m"]?.up_pct ?? 50} />
              </div>
            ))}
          </section>
          <section className="card top10">
            <h3>Most active right now</h3>
            {fxActive.length === 0 && <p className="small muted">Shown when a broker sends live ticks through the MT5 bridge.</p>}
            {fxActive.map((s, i) => (
              <div key={s.symbol} className="t10row">
                <span className="rank">{i + 1}</span><span className="coincell"><FxIcon symbol={s.symbol} size={22} /><b>{s.symbol}</b></span>
                <span className="num">{s.ticks_1m} ticks/min{s.tick_activity ? ` ×${s.tick_activity}` : ""}</span>
                <DeltaBar buyPct={s.pressure?.["5m"]?.up_pct ?? 50} />
              </div>
            ))}
          </section>
        </div>
      )}
      <p className="muted small explain">
        Coin numbers come from Binance's own daily candle: <b>bought</b> = money spent by buyers hitting the market, <b>sold</b> = money from sellers hitting the
        market, so it is complete for the whole day even if you started FlowRadar later. The bar next to each coin shows the buy share. Forex bars show the
        share of up-ticks (no central volume exists for forex).
      </p>
    </div>
  );
}

function TopBots() {
  const a = useArena();
  if (a && !a.available) return null;
  // only bots with 20+ closed trades and a total above zero are ranked - a losing or new bot is never "best"
  const top = a ? a.board.filter((r) => r.status === "ranked" && r.rank !== null && r.pnl_bps > 0).slice(0, 3) : [];
  if (!a) {
    // same size as the real card, so nothing below jumps when it arrives
    return (
      <div className="card topbots" aria-busy="true">
        <div className="row between"><h2 className="row ct" style={{ marginBottom: 0 }}><Icon name="trophy" size={15} /> Best AI bots right now</h2></div>
        <div className="topbotrow">{[0, 1, 2].map((i) => <div key={i} className="topbot"><div className="skel" style={{ height: 18, width: "60%" }} /><div className="skel" style={{ height: 28, width: "45%" }} /><div className="skel" style={{ height: 18, width: "70%" }} /></div>)}</div>
      </div>
    );
  }
  if (!top.length) {
    return (
      <a className="card topbots" href="#/bot/arena">
        <div className="row between">
          <h2 className="row ct" style={{ marginBottom: 0 }}><Icon name="trophy" size={15} /> AI bots</h2>
          <span className="small">Open the Bot Arena</span>
        </div>
        <p className="topbotempty">No bot has enough trades to rank yet. A bot needs {a.min_trades ?? 20} closed trades and a total above zero.</p>
      </a>
    );
  }
  return (
    <a className="card topbots" href="#/bot/arena">
      <div className="row between">
        <h2 className="row ct" style={{ marginBottom: 0 }}><Icon name="trophy" size={15} /> Best AI bots right now</h2>
        <span className="small">Open the Bot Arena</span>
      </div>
      <div className="topbotrow">
        {top.map((r) => (
          <div key={r.key} className="topbot">
            <span className="muted small row"><Rank n={r.rank as number} /> {r.name}</span>
            <b className="up">{r.win_rate === null ? "—" : `${(r.win_rate * 100).toFixed(0)}% wins`}</b>
            <span className="small up">+{(r.pnl_bps / 100).toFixed(2)}%, {plural(r.trades, "trade")}</span>
          </div>
        ))}
      </div>
    </a>
  );
}

function TodayLock() {
  const locked = useLive((s) => s.todayLocked);
  if (!locked) return null;
  return (
    <div className="lockbar">
      <span className="row"><Icon name="lock" /> <span>Today's full ranking of <b>{plural(locked, "more coin")}</b> is in Lite / Pro.</span></span>
      <span className="row"><TrialOrPro small /><a className="small" href="#/pricing">See plans</a></span>
    </div>
  );
}
