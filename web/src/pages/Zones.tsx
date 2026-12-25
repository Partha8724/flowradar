import { useEffect, useMemo, useRef, useState } from "react";
import type { IChartApi, ISeriesApi, UTCTimestamp } from "lightweight-charts";
import { ApiError, apiGet } from "../api";
import { Paywall } from "../components/Billing";
import CoinIcon from "../components/CoinIcon";
import Footprint from "../components/Footprint";
import ZonePositions from "../components/ZonePositions";
import ZoneLive, { zoneSays } from "../components/ZoneLive";
import { price, usd } from "../format";
import { tok, tokA } from "../theme";
import { ZoneLayer } from "../zoneLayer";
import { picked, PICKS, useZoneFlow, zonesOf, type Levels, type Pick, type Win } from "../zones";

type Data = Levels & { symbol: string; candles: number[][]; live: number[] | null };
const COINS = ["BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "ADA", "SUI", "LINK", "AVAX"];
const TFS = ["5m", "15m", "1h", "4h", "1d"];
const WINS: [Win, string][] = [["1m", "Last minute"], ["5m", "5 minutes"], ["1h", "1 hour"]];
const KEY = "fr.zonePage";

/** #/zones/BTC/15m: one big chart that shows the real buys and sells inside every zone, live. */
export default function Zones({ parts, base = "#/zones", head }: { parts: string[]; base?: string; head?: React.ReactNode }) {
  const coin = (parts[0] || "BTC").toUpperCase().replace(/USDT$/, "").replace(/[^A-Z0-9]/g, "") || "BTC";
  const tf = TFS.includes(parts[1]) ? parts[1] : "15m";
  const sym = `${coin}USDT`;
  const [saved] = useState(() => { try { return JSON.parse(localStorage.getItem(KEY) || "{}") as { pick?: Pick; win?: Win }; } catch { return {}; } });
  const [pick, setPick] = useState<Pick>(PICKS.some(([k]) => k === saved.pick) ? saved.pick! : "all");
  const [win, setWin] = useState<Win>(WINS.some(([k]) => k === saved.win) ? saved.win! : "5m");
  const [q, setQ] = useState("");
  const [r, setR] = useState<{ k: string; d: Data } | null>(null);
  const [err, setErr] = useState("");
  const [locked, setLocked] = useState(false);
  const key = `${sym}|${tf}`;
  useEffect(() => { try { localStorage.setItem(KEY, JSON.stringify({ pick, win })); } catch { /* ignore */ } }, [pick, win]);
  useEffect(() => {
    let gone = false;
    setErr(""); setLocked(false);
    const load = () => { if (document.visibilityState === "hidden") return; apiGet<Data>(`/api/learn/${sym}?tf=${tf}`).then((d) => { if (!gone) { setR({ k: key, d }); setErr(""); } })
      .catch((e: unknown) => { if (gone) return; if (e instanceof ApiError && e.status === 402) setLocked(true); else setErr(e instanceof ApiError && e.status === 404 ? `${coin} was not found on Binance.` : "The chart can't load right now. Trying again."); }); };
    load();
    const iv = window.setInterval(load, 8000);
    return () => { gone = true; window.clearInterval(iv); };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  const d = r?.k === key ? r.d : null;
  const last = d ? d.live ?? d.candles[d.candles.length - 1] : null;
  const sig = d ? JSON.stringify([d.support, d.resistance, d.zones, d.gaps, d.blocks]) : "";
  const zones = useMemo(() => (d && last ? zonesOf(d, last[4], picked(pick)) : []), [sig, pick, key]); // eslint-disable-line react-hooks/exhaustive-deps
  const flow = useZoneFlow(sym, zones, 1000);
  const px = flow.d?.price ?? last?.[4] ?? 0;
  const go = (c: string, t = tf) => { location.hash = `${base}/${c}/${t}`; };
  const needs = !!d?.limited && pick !== "all" && pick !== "levels";

  return (
    <div className="page zonespage">
      {head ?? <div className="pagehead"><div><h1>Live Zones</h1><p>Real buys and sells inside every zone, right now. Pick the zones you trade.</p></div></div>}
      <div className="toolbar wrap">
        <div className="seg">{COINS.map((c) => <button key={c} className={c === coin ? "on" : ""} onClick={() => go(c)}>{c}</button>)}</div>
        <form onSubmit={(e) => { e.preventDefault(); const c = q.trim().toUpperCase().replace(/USDT$/, ""); if (/^[A-Z0-9]{1,15}$/.test(c)) { go(c); setQ(""); } }}>
          <input className="search" placeholder="Any coin, e.g. PEPE" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Coin" /></form>
        <div className="seg">{TFS.map((t) => <button key={t} className={t === tf ? "on" : ""} onClick={() => go(coin, t)}>{t}</button>)}</div>
      </div>
      <div className="zpicks" role="group" aria-label="Which zones">
        {PICKS.map(([k, l]) => <button key={k} className={pick === k ? "on" : ""} aria-pressed={pick === k} onClick={() => setPick(k)}>{l}</button>)}
      </div>
      {locked ? <div style={{ maxWidth: 640 }}><Paywall feature="learn" title={`Live Zones on ${coin} and every coin`} /></div> : (
        <>
          <section className="card zbig">
            <div className="row between wrap" style={{ gap: 12 }}>
              <div className="row" style={{ gap: 10 }}><CoinIcon base={coin} size={30} /><b className="zsym">{coin}/USDT</b><b className="num zpx">{px ? price(px) : ""}</b></div>
              <div className="seg" role="group" aria-label="Count trades from">{WINS.map(([k, l]) => <button key={k} className={win === k ? "on" : ""} aria-pressed={win === k} onClick={() => setWin(k)}>{l}</button>)}</div>
            </div>
            <Now flow={flow} win={win} />
            {err && <p className="small warnline">{err}</p>}
            {flow.err === "none" && <p className="small warnline">{coin} is not among the busiest coins this server follows live, so there are no live trades to count. The chart and its zones still work.</p>}
            {needs && <p className="small">These zones come with the free trial, Lite and Pro. <a href="#/pricing">See plans</a></p>}
            {flow.d?.positions === "locked" && <p className="small">Longs and shorts in each zone come with Pro and the free trial. <a href="#/pricing">See plans</a></p>}
            {flow.d?.positions === "none" && <p className="small muted">Longs and shorts are not available for this coin right now.</p>}
            {d && !needs && zones.length === 0 && <p className="small muted">No open {PICKS.find(([k]) => k === pick)?.[1].toLowerCase()} on this time frame right now. Try another time frame.</p>}
            {d ? <BigChart id={key} d={d} px={flow.d ? px : 0} flow={flow} win={win} /> : !err && <div className="skel" style={{ height: "60vh" }} />}
            {d?.limited && <p className="small muted" style={{ margin: 0 }}>Free: support and resistance on BTC and ETH. Demand, supply, order blocks, gaps and every coin: free trial, Lite and Pro. <a href="#/pricing">See plans</a></p>}
          </section>
          <Footprint symbol={sym} flow={flow} win={win} />
          <ZoneLive d={flow.d} zones={flow.zones} title="Every zone in detail" />
        </>
      )}
      <p className="small muted disclaimer">Live trades from Binance spot and futures. A buy is a trade where the buyer took the price, a sell is one where the seller did. Every trade has both sides, and one person can make many trades. Longs and shorts are estimated from how the number of open futures contracts changes. Not financial advice.</p>
    </div>
  );
}

/** The headline: the zone the price is in, or the next one above and below. */
function Now({ flow, win }: { flow: ReturnType<typeof useZoneFlow>; win: Win }) {
  const { d, zones } = flow;
  if (!d) return <div className="znow"><p className="muted">Waiting for live trades.</p></div>;
  const at = zones.map((z, i) => ({ z, f: d.zones[i] })).filter((x) => x.f), inn = at.find((x) => x.f.inside);
  if (inn) {
    const s = inn.f.win[win], all = s.buy + s.sell;
    return (
      <div className={`znow in ${inn.z.kind}`}>
        <p><b>Price is inside: {inn.z.label}</b> <span className="muted num">{price(inn.z.lo)} to {price(inn.z.hi)}</span></p>
        <div className="znowgrid">
          <span className="up"><b className="num">{s.buys === null ? usd(s.buy) : s.buys.toLocaleString("en-US")}</b><small>{s.buys === null ? "bought" : `buys, ${usd(s.buy)}`}</small></span>
          <span className="down"><b className="num">{s.sells === null ? usd(s.sell) : s.sells.toLocaleString("en-US")}</b><small>{s.sells === null ? "sold" : `sells, ${usd(s.sell)}`}</small></span>
          <span><b>{zoneSays(inn.f, win)}</b><small>{usd(all)} in total</small></span>
        </div>
        <ZonePositions p={inn.f.pos?.[win]} big />
        {all > 0 && <div className="zbar big" aria-hidden="true"><i style={{ flexGrow: (s.buy / all) * 100 }} /><i style={{ flexGrow: (s.sell / all) * 100 }} /></div>}
      </div>
    );
  }
  const up = at.filter((x) => x.z.lo > d.price).sort((a, b) => a.z.lo - b.z.lo)[0], dn = at.filter((x) => x.z.hi < d.price).sort((a, b) => b.z.hi - a.z.hi)[0];
  return (
    <div className="znow">
      <p><b>The price is between zones.</b></p>
      <p className="muted">{up && <>Next above: <b className="plain">{up.z.label}</b> at {price(up.z.lo)} (+{((up.z.lo / d.price - 1) * 100).toFixed(2)}%). </>}{dn && <>Next below: <b className="plain">{dn.z.label}</b> at {price(dn.z.hi)} ({((dn.z.hi / d.price - 1) * 100).toFixed(2)}%).</>}</p>
    </div>
  );
}

function BigChart({ id, d, px, flow, win }: { id: string; d: Data; px: number; flow: ReturnType<typeof useZoneFlow>; win: Win }) {
  const box = useRef<HTMLDivElement>(null);
  const [layer] = useState(() => new ZoneLayer(true));
  const api = useRef<{ ch: IChartApi; s: ISeriesApi<"Candlestick">; all: ISeriesApi<"Histogram">; bought: ISeriesApi<"Histogram"> } | null>(null);
  const shown = useRef(""), bar = useRef<number[] | null>(null);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    let gone = false;
    import("lightweight-charts").then((lc) => {
      if (gone) return;
      const ch = lc.createChart(el, { autoSize: true, layout: { background: { type: lc.ColorType.Solid, color: "transparent" }, textColor: tok("text-2"), fontSize: 12, fontFamily: "Inter, sans-serif", attributionLogo: false },
        grid: { vertLines: { visible: false }, horzLines: { color: tokA("text", 0.04) } }, rightPriceScale: { borderColor: tok("hair"), scaleMargins: { top: 0.06, bottom: 0.18 } },
        timeScale: { borderColor: tok("hair"), timeVisible: true, rightOffset: el.clientWidth < 560 ? 3 : 52 }, localization: { priceFormatter: (p: number) => price(p) } });
      const s = ch.addCandlestickSeries({ upColor: tok("up"), downColor: tok("down"), borderVisible: false, wickUpColor: tok("up"), wickDownColor: tok("down") });
      const hist = () => ch.addHistogramSeries({ priceScaleId: "vol", priceFormat: { type: "volume" }, lastValueVisible: false, priceLineVisible: false });
      const all = hist(), bought = hist();
      ch.priceScale("vol").applyOptions({ scaleMargins: { top: 0.87, bottom: 0 } });
      s.attachPrimitive(layer as unknown as Parameters<typeof s.attachPrimitive>[0]);
      api.current = { ch, s, all, bought };
      shown.current = "";
      setReady(true);
    });
    return () => { gone = true; api.current?.ch.remove(); api.current = null; };
  }, [layer]);
  useEffect(() => {
    const a = api.current;
    if (!a) return;
    const rows = d.live ? [...d.candles, d.live] : d.candles, known = (r: number[]) => r.length > 7 && r[7] >= 0, T = (r: number[]) => (r[0] / 1000) as UTCTimestamp;
    a.s.setData(rows.map((r) => ({ time: T(r), open: r[1], high: r[2], low: r[3], close: r[4] })));
    a.all.setData(rows.map((r) => ({ time: T(r), value: r[6] ?? 0, color: known(r) ? tokA("down", 0.45) : tokA("text", 0.25) })));
    a.bought.setData(rows.filter(known).map((r) => ({ time: T(r), value: r[7], color: tokA("up", 0.7) })));
    bar.current = d.live ? [...d.live] : null;
    if (shown.current !== id) { // a new coin or time frame: the newest 110 candles, big enough to read
      shown.current = id;
      const wide = (box.current?.clientWidth ?? 900) >= 560;
      a.s.priceScale().applyOptions({ autoScale: true });
      a.ch.timeScale().setVisibleLogicalRange({ from: rows.length - (wide ? 110 : 55), to: rows.length + (wide ? 52 : 3) });
    }
  }, [d, id, ready]);
  useEffect(() => { // the last candle moves with every answer
    const a = api.current, b = bar.current;
    if (!a || !b || !px) return;
    b[4] = px; b[2] = Math.max(b[2], px); b[3] = Math.min(b[3], px);
    a.s.update({ time: (b[0] / 1000) as UTCTimestamp, open: b[1], high: b[2], low: b[3], close: b[4] });
  }, [px, ready, d]);
  useEffect(() => { layer.set(flow.zones, flow.d, win); }, [layer, flow.zones, flow.d, win, ready]);
  return <div ref={box} className="zchart" role="img" aria-label="Candle chart with live buys and sells in each zone" />;
}
