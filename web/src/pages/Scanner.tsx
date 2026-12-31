import { useEffect, useMemo, useState } from "react";
import { flowSummary, snapshotAge } from "../scannerSummary";
import MoneyFlow from "../components/MoneyFlow";
import { live, useLive } from "../store";
import { collectingText, pct, price, qty, usd, plural } from "../format";
import SignalTag, { DeltaBar } from "../components/SignalTag";
import { FlashNum } from "../components/Flash";
import { TrialOrPro } from "../components/Billing";
import CoinIcon from "../components/CoinIcon";
import type { Market, ScannerRow, Signal, WindowKey } from "../types";
import { Icon } from "../components/Icon";
import DataState from "../components/DataState";
import HeroTerminal from "../components/HeroTerminal";
import TrustStrip from "../components/Trust";
import Star from "../components/Star";
import { useWatchlist } from "../watchlist";

type SortKey = "score" | "delta_usd" | "buy_usd" | "sell_usd" | "spike" | "vol24h" | "chg24h" | "whales" | "imbalance" | "symbol" | "d1m" | "d5m" | "d15m" | "d1h";

const WINDOWS: WindowKey[] = ["1m", "5m", "15m", "1h"];

function load<T>(k: string, d: T): T {
  try {
    const v = localStorage.getItem(k);
    return v ? (JSON.parse(v) as T) : d;
  } catch {
    return d;
  }
}
function save(k: string, v: unknown) {
  try {
    localStorage.setItem(k, JSON.stringify(v));
  } catch {
    /* storage may be unavailable */
  }
}

function SnapshotTime({ ts }: { ts: number }) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  const age = snapshotAge(ts, now);
  return age.warning
    ? <span className="warnline"><strong>{age.label}</strong> <button className="small" onClick={() => live.reconnect()}>Reconnect</button></span>
    : <span title={new Date(ts).toLocaleString()}>{age.label}</span>;
}

export default function Scanner() {
  const [simple, changeView]=useState(()=>load("fr.guided",true));
  const markets = useLive((s) => s.markets);
  const scanner = useLive((s) => s.scanner);
  const locked = useLive((s) => s.scannerLocked);
  const [market, setMarket] = useState<Market>(() => load("fr.market", "futures"));
  const [win, setWin] = useState<WindowKey>(() => load("fr.window", "5m"));
  const [sort, setSort] = useState<SortKey>("score");
  const [desc, setDesc] = useState(true);
  const [q, setQ] = useState("");
  const [only, setOnly] = useState<Signal | "ALL">("ALL");
  const [popularOnly, setPopularOnly] = useState<boolean>(() => load("fr.popular", false));
  useEffect(() => save("fr.popular", popularOnly), [popularOnly]);
  const [mineOnly, setMineOnly] = useState<boolean>(() => load("fr.mine", false));
  useEffect(() => save("fr.mine", mineOnly), [mineOnly]);
  const stars = useWatchlist();

  const effMarket: Market = markets.length && !markets.includes(market) ? markets[0] : market;

  useEffect(() => {
    live.watchScanner(effMarket, win);
    save("fr.market", effMarket);
    save("fr.window", win);
    return () => live.watchScanner(null);
  }, [effMarket, win]);

  const loaded = !!scanner && scanner.market === effMarket && scanner.window === win;
  const rows: ScannerRow[] = loaded ? scanner.rows : [];

  const sorted = useMemo(() => {
    const key = (r: ScannerRow): number | string => {
      switch (sort) {
        case "whales":
          return r.whale_buy_usd - r.whale_sell_usd;
        case "imbalance":
          return r.book?.imbalance ?? 0;
        case "symbol":
          return r.symbol;
        case "d1m":
        case "d5m":
        case "d15m":
        case "d1h":
          return r.tf?.[sort.slice(1) as WindowKey]?.d ?? 0;
        default:
          return r[sort];
      }
    };
    const f = q.trim().toUpperCase();
    return rows
      .filter((r) => (!f || r.symbol.includes(f)) && (only === "ALL" || r.signal === only) && (!popularOnly || r.popular) && (!mineOnly || stars.includes(r.base.toUpperCase())))
      .sort((a, b) => {
        // starred coins always first, then the chosen sort
        const sa = stars.includes(a.base.toUpperCase()), sb = stars.includes(b.base.toUpperCase());
        if (sa !== sb) return sa ? -1 : 1;
        const x = key(a), y = key(b);
        const c = typeof x === "string" ? String(x).localeCompare(String(y)) : (x as number) - (y as number);
        return desc ? -c : c;
      });
  }, [rows, sort, desc, q, only, popularOnly, mineOnly, stars]);

  const winCollecting = rows.find((r) => r.collecting?.[win])?.collecting?.[win];
  const topBuy = useMemo(() => rows.filter((r) => r.delta_usd > 0).sort((a, b) => b.score - a.score).slice(0, 5), [rows]);
  const topSell = useMemo(() => rows.filter((r) => r.delta_usd < 0).sort((a, b) => a.score - b.score).slice(0, 5), [rows]);
  const totals = useMemo(() => {
    let buy = 0, sell = 0, heavy = 0, whales = 0;
    rows.forEach((r) => {
      buy += r.buy_usd;
      sell += r.sell_usd;
      if (r.signal === "HEAVY_BUY" || r.signal === "HEAVY_SELL") heavy++;
      whales += r.whale_buys + r.whale_sells;
    });
    return { buy, sell, heavy, whales };
  }, [rows]);

  const placeholder = loaded ? "—" : <span className="skel" aria-hidden style={{ display: "inline-block", width: "60%", height: "0.8em" }} />;

  const head = (k: SortKey, label: string, cls = "") => (
    <th className={`${cls} sortable ${sort === k ? "sorted" : ""}`} onClick={() => (sort === k ? setDesc(!desc) : (setSort(k), setDesc(true)))}>
      {label}
      {sort === k ? (desc ? " ▾" : " ▴") : ""}
    </th>
  );

  return (
    <>
    <div className="marketCover">
      <div className="marketHeadline">See where the <strong>money moves</strong></div>
      <p>Compare buying and selling across price levels.</p>
      <a className="btn-white" href="#/radar">Market radar <span aria-hidden="true">→</span></a>
    </div>
    <div className="marketGuide">
      <div>
        <svg viewBox="0 0 40 40" aria-hidden="true"><path d="M3 36V25h7v11z M16 36V15h7v21z M29 36V4h7v32z"/></svg>
        <span><b>Order flow</b>Compare buyers and sellers</span>
      </div>
      <div>
        <svg viewBox="0 0 40 40" aria-hidden="true"><path d="M2 12 20 3l18 9-18 9z M2 20l18 9 18-9 M2 28l18 9 18-9"/></svg>
        <span><b>Key levels</b>Find support and resistance</span>
      </div>
      <div>
        <svg viewBox="0 0 40 40" aria-hidden="true"><circle cx="20" cy="20" r="15"/><path d="M20 0v10m0 20v10M0 20h10m20 0h10M14 20l4 4 8-9"/></svg>
        <span><b>Signal checks</b>Review each confirmation</span>
      </div>
    </div>
    <div className={simple ? "page scannerPage guided" : "page scannerPage"}>
      <section className="hero hero3d">
        <div className="herotext">
          <div>
            <div className="marketKicker">BINANCE / {effMarket.toUpperCase()}</div>
            <h1 className="display">Market overview</h1>
          </div>
          <div className="herocta">
            <div className="seg" role="group" aria-label="Scanner detail">
              {["Guided","Advanced"].map((name,i)=><button key={name} aria-pressed={simple===(i===0)} className={simple===(i===0)?"on":""} onClick={()=>{changeView(i===0);save("fr.guided",i===0);}}>{name}</button>)}
            </div>
            <a href="#/study" className="chartOpen">Study a move</a>
            <a className="btn-white" href="#/radar">Market radar ↗</a>
          </div>
        </div>
        {simple && <p className="deskTip">Choose a coin above the chart. A green candle closed higher than it opened. The bars below show trading volume. <a href="#/learn">Chart basics ↗</a> · <a href="#/study">Study a move ↗</a></p>}
        <HeroTerminal rows={rows} market={effMarket} win={win} locked={loaded ? locked : 0} />
      </section>
      {!simple && <div className="depth mfdash"><MoneyFlow compact /></div>}
      <div className="sectiontitle depth" id="scanner-table">
        <h2>{effMarket === "futures" ? "Futures" : "Spot"} order flow · {win}</h2>
        {loaded ? <p>{plural(rows.length, "coin")} in totals
          {locked > 0 && <> · <a href="#/pricing">Unlock {locked} more</a></>}
          {" · "}<SnapshotTime ts={scanner.ts} />
        </p> : <p role="status">Loading market data…</p>}
        {winCollecting && <p className="small warnline">The {win} window is still filling after a server restart: {collectingText(winCollecting).toLowerCase()}.</p>}
      </div>
      <div className="stats depth">
        <div className="card stat">
          <div className="label">Bought ({win})</div>
          <div className="value up">{rows.length ? usd(totals.buy) : placeholder}</div>
          <div className="foot2">market buy orders</div>
        </div>
        <div className="card stat">
          <div className="label">Sold ({win})</div>
          <div className="value down">{rows.length ? usd(totals.sell) : placeholder}</div>
          <div className="foot2">market sell orders</div>
        </div>
        <div className="card stat">
          <div className="label">Net flow ({win})</div>
          <div className={`value ${totals.buy >= totals.sell ? "up" : "down"}`}>{rows.length ? usd(totals.buy - totals.sell, true) : placeholder}</div>
          <div className="foot2">{rows.length ? flowSummary(totals.buy, totals.sell) : "Waiting for trades"}</div>
        </div>
        <div className="card stat">
          <div className="label">Heavy movers</div>
          <div className="value">{rows.length ? totals.heavy : placeholder}</div>
          <div className="foot2">{rows.length ? plural(totals.whales, "whale trade") : loaded ? "No coins available" : "Loading…"}</div>
        </div>
      </div>
      <div className="toolbar">
        <div className="seg">
          {(["spot", "futures"] as Market[]).map((m) => (
            <button key={m} className={effMarket === m ? "on" : ""} disabled={markets.length > 0 && !markets.includes(m)} title={markets.length > 0 && !markets.includes(m) ? "Not available on this server - Binance blocks it from here (works when FlowRadar runs on your PC)" : undefined} onClick={() => setMarket(m)}>
              {m === "spot" ? "Spot" : "Futures"}
            </button>
          ))}
        </div>
        <div className="seg">
          {WINDOWS.map((w) => (
            <button key={w} className={win === w ? "on" : ""} onClick={() => setWin(w)}>{w}</button>
          ))}
        </div>
        <div className="seg">
          <button className={!popularOnly && !mineOnly ? "on" : ""} onClick={() => { setPopularOnly(false); setMineOnly(false); }}>All coins</button>
          <button className={popularOnly && !mineOnly ? "on" : ""} onClick={() => { setPopularOnly(true); setMineOnly(false); }} title="BTC, ETH, XRP, SOL, gold, silver and other popular coins">Popular</button>
          <button className={mineOnly ? "on" : ""} onClick={() => { setMineOnly(true); setPopularOnly(false); }} title="Coins you starred. Tap the star on any coin to add it.">My coins{stars.length ? ` (${stars.length})` : ""}</button>
        </div>
        <input className="search" type="search" aria-label="Search coin" placeholder="Search coin…" value={q} onChange={(e) => setQ(e.target.value)} />
        <select aria-label="Filter by signal" value={only} onChange={(e) => setOnly(e.target.value as Signal | "ALL")}>
          <option value="ALL">All signals</option>
          <option value="HEAVY_BUY">Heavy buying</option>
          <option value="BUYING">Buying</option>
          <option value="SELLING">Selling</option>
          <option value="HEAVY_SELL">Heavy selling</option>
        </select>
      </div>

      {simple && <p className="deskTip">Net flow is aggressive buys minus aggressive sells over {win}. A positive value means buyers took more liquidity. Tap a coin for its order book.</p>}
      <div className="cards2 depth">
        <Leaders title={`Heaviest buying (${win})`} rows={topBuy} market={effMarket} side="buy" loaded={loaded} locked={0} />
        <Leaders title={`Heaviest selling (${win})`} rows={topSell} market={effMarket} side="sell" loaded={loaded} locked={0} />
      </div>

      {rows.length === 0 ? (
        <div className="card">
          <DataState loaded={loaded} empty locked={locked} rows={8} emptyText="No coins are live on this market right now.">{null}</DataState>
        </div>
      ) : (
        <div className="tablewrap depth">
          <table className="grid" aria-label="Coin order flow">
            <thead>
              <tr>
                {head("symbol", "Coin", "left")}
                <th>Price</th>
                {head("chg24h", "24h %")}
                {(simple ? [win] : WINDOWS).map(k=><th key={k} className="sortable" onClick={()=>{const field=("d"+k) as SortKey;setDesc(sort===field?!desc:true);setSort(field);}}>Net {k}{sort==="d"+k?(desc?" ▾":" ▴"):""}</th>)}
                {head("buy_usd", `Bought ${win}`)}
                {head("sell_usd", `Sold ${win}`)}
                <th>Buy / sell</th>
                {head("spike", "Volume vs normal")}
                {head("whales", "Whales B/S")}
                {head("imbalance", "Orders waiting (top 20)")}
                <th>Biggest wall</th>
                {effMarket === "futures" && <th title="What big futures traders did in the last 5 minutes">Big traders 5m</th>}
                {head("score", "Signal")}
              </tr>
            </thead>
            <tbody>
              {sorted.map((r) => (
                <tr key={r.symbol} onClick={() => (location.hash = `#/coin/${effMarket}/${r.symbol}`)}>
                  <td className="left">
                    <div className="coincell">
                      <Star base={r.base} />
                      <CoinIcon base={r.base} />
                      <div>
                        <a href={"#/coin/"+effMarket+"/"+r.symbol} onClick={event=>event.stopPropagation()}><b>{r.base}</b></a>
                        {r.has_full_book && <span className="pill" title="Full order book + heatmap available">L2</span>}
                        <div className="sub">{r.symbol.endsWith("USDT") ? "USDT" : ""}</div>
                      </div>
                    </div>
                  </td>
                  <td className="num"><FlashNum value={r.price} text={price(r.price)} /></td>
                  <td className={`num ${r.chg24h >= 0 ? "up" : "down"}`}>{pct(r.chg24h)}</td>
                  {(simple ? [win] : WINDOWS).map((k) => {
                    const t = r.tf?.[k];
                    const c = r.collecting?.[k];
                    if (c) {
                      return <td key={k} className={`num muted small ${k === win ? "selcol" : ""}`} title="The server restarted recently and Binance history was not available, so this window is still filling">{collectingText(c)}</td>;
                    }
                    return (
                      <td key={k} className={`num ${!t || t.d === 0 ? "muted" : t.d > 0 ? "up" : "down"} ${k === win ? "selcol" : ""}`}
                        title={t ? `${k}: bought ${usd(t.b)} (${qty(t.bq)} ${r.base}), sold ${usd(t.s)} (${qty(t.sq)} ${r.base})` : ""}>
                        {t ? usd(t.d, true) : "—"}
                      </td>
                    );
                  })}
                  <td className="num up">
                    {usd(r.buy_usd)}
                    <div className="sub">{qty(r.buy_qty)} {r.base}</div>
                  </td>
                  <td className="num down">
                    {usd(r.sell_usd)}
                    <div className="sub">{qty(r.sell_qty)} {r.base}</div>
                  </td>
                  <td><DeltaBar buyPct={r.buy_pct} /></td>
                  <td className={`num ${r.spike >= 2 ? "hot" : ""}`}>{r.spike ? `×${r.spike.toFixed(1)}` : "—"}</td>
                  <td className="num">
                    <span className="up">{r.whale_buys}</span> / <span className="down">{r.whale_sells}</span>
                  </td>
                  <td className="num" title={r.book?.bid_usd !== undefined ? `Buy orders ${usd(r.book.bid_usd)}, Sell orders ${usd(r.book.ask_usd)}${r.book.smooth_sec ? `, averaged over the last ${r.book.smooth_sec} s` : ""}` : ""}>
                    {r.book?.bid_qty !== undefined ? (
                      <>
                        <span className="up">{qty(r.book.bid_qty)}</span> / <span className="down">{qty(r.book.ask_qty ?? 0)}</span>
                        <div className={`sub ${(r.book.imbalance ?? 0) >= 0 ? "up" : "down"}`}>
                          {usd(r.book.bid_usd)} / {usd(r.book.ask_usd)}, {pct((r.book.imbalance ?? 0) * 100, 0)}
                        </div>
                      </>
                    ) : "—"}
                  </td>
                  <td className="num small">
                    {r.book?.bid_wall && r.book?.ask_wall
                      ? (r.book.bid_wall.usd >= r.book.ask_wall.usd
                          ? <span className="up">{usd(r.book.bid_wall.usd)} bid @ {price(r.book.bid_wall.price)}</span>
                          : <span className="down">{usd(r.book.ask_wall.usd)} ask @ {price(r.book.ask_wall.price)}</span>)
                      : "—"}
                  </td>
                  {effMarket === "futures" && <td className="num small"><PosCell p={r.pos} /></td>}
                  <td><SignalTag s={r.signal} /></td>
                </tr>
              ))}
              {sorted.length === 0 && mineOnly && (
                <tr style={{ cursor: "default" }}><td colSpan={99} className="left muted">No starred coins yet. Tap the star next to a coin to add it to My coins.</td></tr>
              )}
              {locked > 0 && (
                <tr className="lockrow">
                  <td colSpan={99} className="left">
                    <span className="row"><Icon name="lock" /> <span><b>{plural(locked, "more coin")}</b> with live buying and selling, heatmaps and whales are in Lite and Pro.</span>
                      <TrialOrPro small /><a className="small" href="#/pricing">See plans</a></span>
                  </td>
                </tr>
              )}
            </tbody>
          </table>
          {sorted.length === 0 && <div className="datastate emptymsg muted small" style={{ padding: 14 }}>No coin matches your search or filter.</div>}
        </div>
      )}
      <p className="muted small explain">
        <b>Net</b> = aggressive buy volume minus aggressive sell volume (market orders that hit the book) in that timeframe; hover a cell to see
        the amount bought and sold in USD and in coins. <b>Bought / Sold</b> show the selected timeframe in USD and coin quantity. <b>Volume vs normal</b> compares this window with the
        coin's average for the same length of time over the last 24h. <b>Orders waiting</b> = coins waiting to be bought (green) vs sold (red) in the 20 price levels closest to the price, with their dollar value. <b>Whales</b> = single trades
        above the coin's size threshold.
      </p>
      <div className="sectiontitle trusttitle depth">
        <h2>Why traders trust it</h2>
      </div>
      <TrustStrip />
    </div>
    </>
  );
}

function Leaders({ title, rows, market, side, loaded, locked }: { title: string; rows: ScannerRow[]; market: Market; side: "buy" | "sell"; loaded: boolean; locked: number }) {
  return (
    <section className="card">
      <h2 className="ct"><span className={side === "buy" ? "up" : "down"} aria-hidden>{side === "buy" ? "▲" : "▼"}</span> {title}</h2>
      <DataState loaded={loaded} empty={rows.length === 0} locked={locked} emptyText={`No clear ${side === "buy" ? "buying" : "selling"} right now.`}>
      {rows.map((r) => (
        <a key={r.symbol} className="leader" href={`#/coin/${market}/${r.symbol}`}>
          <span className="coincell"><CoinIcon base={r.base} size={22} /><b>{r.base}</b></span>
          <span className={side === "buy" ? "up" : "down"}>{usd(r.delta_usd, true)}</span>
          <span className="muted">×{r.spike.toFixed(1)} vol</span>
          <span className="muted">{r.buy_pct.toFixed(0)}% buys</span>
          <SignalTag s={r.signal} />
        </a>
      ))}
      </DataState>
    </section>
  );
}

const POS_SHORT: Record<string, [string, string]> = {
  NEW_LONGS: ["Opening longs", "up"],
  NEW_SHORTS: ["Opening shorts", "down"],
  SHORTS_CLOSING: ["Shorts closing", "up"],
  LONGS_CLOSING: ["Longs closing", "down"],
  FLAT: ["Quiet", "muted"],
};

function PosCell({ p }: { p?: ScannerRow["pos"] }) {
  if (!p || !p.s) return <span className="muted">—</span>;
  const [label, cls] = POS_SHORT[p.s] ?? ["—", "muted"];
  return (
    <>
      <span className={cls}>{label}</span>
      <div className="sub">
        OI {p.oi5 !== undefined ? pct(p.oi5) : "—"}{p.tl !== undefined ? `, top ${p.tl.toFixed(0)}% long` : ""}
      </div>
    </>
  );
}
