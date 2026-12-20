import { useEffect, useMemo, useRef, useState } from "react";
import { ApiError } from "../api";
import { price, time, usd } from "../format";
import {
  binanceLink, copyText, explorerLink, hyperliquidLink, isFollowing, loadTrader, loadTraders, moveLine, shortAddr,
  toggleFollow, traderName, useFollows,
  type TraderDetail, type TraderMove, type TraderPosition, type TraderRow, type TradersView,
} from "../topTraders";
import CoinIcon from "./CoinIcon";
import { Paywall, useAccess } from "./Billing";
import { LiveBadge } from "./MoneyFlow";
import { Icon } from "./Icon";

type Sort = "pnl_30d" | "pnl_7d" | "roi_30d" | "account";
const SORTS: [Sort, string][] = [["pnl_30d", "30-day profit"], ["pnl_7d", "7-day profit"], ["roi_30d", "30-day return"], ["account", "Account size"]];

const sign = (v: number) => (v > 0 ? "up" : v < 0 ? "down" : "");
const roi = (v: number | undefined) => (v === undefined ? "" : `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(1)}%`);
const date = (ms: number) => new Date(ms).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
const ago = (ms: number) => {
  const s = Math.max(0, Math.round((Date.now() - ms) / 1000));
  return s < 60 ? `${s}s ago` : s < 3600 ? `${Math.round(s / 60)} min ago` : `${Math.round(s / 3600)} h ago`;
};

/** The trader picked in the address: #/whales/traders/0x… */
function addrFromHash(): string {
  const p = location.hash.replace(/^#\/?/, "").split("/");
  return p[1] === "traders" && /^0x[0-9a-fA-F]{40}$/.test(p[2] ?? "") ? p[2].toLowerCase() : "";
}
function openTrader(addr: string) {
  history.replaceState(null, "", addr ? `#/whales/traders/${addr}` : "#/whales/traders");
  window.dispatchEvent(new Event("fr-trader"));
}

async function copy(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand("copy");
    ta.remove();
    return ok;
  }
}

function CopyButton({ text, label = "Copy trade" }: { text: string; label?: string }) {
  const [done, setDone] = useState<"" | "ok" | "fail">("");
  return (
    <button className={`copybtn ${done === "ok" ? "on" : ""}`} onClick={async () => {
      setDone((await copy(text)) ? "ok" : "fail");
      window.setTimeout(() => setDone(""), 2500);
    }}>
      {done === "ok" ? <><Icon name="check" /> Copied</> : done === "fail" ? "Copy failed" : label}
    </button>
  );
}

function FollowButton({ t, limit, small }: { t: { addr: string; name?: string }; limit: number; small?: boolean }) {
  useFollows();
  const [full, setFull] = useState(false);
  const on = isFollowing(t.addr);
  return (
    <span className="followwrap">
      <button className={`followbtn ${on ? "on" : ""} ${small ? "small" : ""}`} aria-pressed={on}
        onClick={() => {
          setFull(!toggleFollow(t, limit));
        }}>
        <Icon name={on ? "bell" : "belloff"} /> {on ? "Following" : "Follow"}
      </button>
      {full && <span className="small warnline">You can follow {limit} {limit === 1 ? "trader" : "traders"} on your plan. <a href="#/pricing">More with a plan</a></span>}
    </span>
  );
}

function prices(v: number | number[] | undefined) {
  if (v === undefined) return null;
  return (Array.isArray(v) ? v : [v]).map(price).join(" / ");
}

function PositionRow({ p, t }: { p: TraderPosition; t: TraderDetail }) {
  const stop = prices(p.stop), tp = prices(p.tp);
  return (
    <tr>
      <td className="left"><span className="coincell"><CoinIcon base={p.coin.replace(/^k(?=[A-Z])/, "")} size={20} /><b>{p.coin}</b></span></td>
      <td className="left"><b className={p.side === "LONG" ? "up" : "down"}>{p.side}</b> <span className="muted small">{p.lev}x {p.lev_type}</span></td>
      <td className="num">{usd(p.usd)}</td>
      <td className="num">{price(p.entry)}<div className="muted small">now {price(p.mark)}</div></td>
      <td className="num">{stop ?? <span className="muted small">none set</span>}{tp && <div className="small up">TP {tp}</div>}</td>
      <td className="num">{p.liq ? price(p.liq) : "—"}</td>
      <td className={`num ${sign(p.upnl)}`}>{usd(p.upnl, true)}<div className="small">{roi(p.roe)}</div></td>
      <td className="left">
        <div className="row gap wrap">
          <CopyButton text={copyText(p, { ...t, pnl_30d: t.results?.pnl_30d })} />
          <a className="small" href={binanceLink(p.coin)} target="_blank" rel="noopener noreferrer">Binance</a>
          <a className="small" href={hyperliquidLink(p.coin)} target="_blank" rel="noopener noreferrer">Hyperliquid</a>
        </div>
      </td>
    </tr>
  );
}

function TraderCard({ addr, row, limit, onClose }: { addr: string; row?: TraderRow; limit: number; onClose: () => void }) {
  const rowRef = useRef(row);
  rowRef.current = row;
  const [d, setD] = useState<TraderDetail | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [locked, setLocked] = useState(false);
  const [, tick] = useState(0);
  const box = useRef<HTMLElement>(null);

  useEffect(() => {
    box.current?.scrollIntoView?.({ behavior: "smooth", block: "start" });
    let stop = false;
    setD(null);
    setErr(null);
    setLocked(false);
    const load = () => loadTrader(addr, rowRef.current)
      .then((x) => { if (!stop) { setD(x); setErr(null); } })
      .catch((e) => {
        if (stop) return;
        if (e instanceof ApiError && e.status === 402) setLocked(true);
        else setErr(e instanceof Error ? e.message : "Could not load this trader");
      });
    load();
    const iv = window.setInterval(load, 30_000);
    const t = window.setInterval(() => tick((n) => n + 1), 10_000);
    return () => { stop = true; window.clearInterval(iv); window.clearInterval(t); };
  }, [addr]);

  const r = d?.results;
  const state = err && !d ? "offline" : !d ? "none" : Date.now() - d.time < 90_000 ? "live" : "stale";
  return (
    <section ref={box} className="card tradercard" aria-label="Trader details">
      <div className="row between wrap mfhead">
        <div>
          <h3>{d ? traderName(d) : shortAddr(addr)} {d?.rank ? <span className="muted small">#{d.rank} by 30-day profit</span> : null}</h3>
          <p className="small muted mono">
            {addr} <CopyButton text={addr} label="Copy address" />{" "}
            <a href={explorerLink(addr)} target="_blank" rel="noopener noreferrer">See it on Hyperliquid</a>
          </p>
        </div>
        <div className="row gap">
          <LiveBadge state={state} at={d?.time ?? 0} />
          <FollowButton t={{ addr, name: d?.name }} limit={limit} />
          <button className="ghost" onClick={onClose} aria-label="Close trader"><Icon name="close" /></button>
        </div>
      </div>
      {locked && <Paywall feature="positions" compact title="This trader's full card" />}
      {err && <div className="warnline small">{err}. Nothing is shown rather than old numbers.</div>}
      {!d && !err && !locked && <div className="muted small">Reading this account from Hyperliquid…</div>}
      {d && (
        <>
          <div className="statgrid">
            <div><span className="muted small">Account value</span><b>{usd(d.account)}</b></div>
            <div><span className="muted small">Profit 7 days</span><b className={sign(r?.pnl_7d ?? 0)}>{r ? usd(r.pnl_7d, true) : "—"}</b><span className="small muted">{roi(r?.roi_7d)}</span></div>
            <div><span className="muted small">Profit 30 days</span><b className={sign(r?.pnl_30d ?? 0)}>{r ? usd(r.pnl_30d, true) : "—"}</b><span className="small muted">{roi(r?.roi_30d)}</span></div>
            <div><span className="muted small">Profit all time</span><b className={sign(r?.pnl_all ?? 0)}>{r ? usd(r.pnl_all, true) : "—"}</b><span className="small muted">{roi(r?.roi_all)}</span></div>
            <div>
              <span className="muted small">Win rate</span>
              <b>{d.trades.win_rate === null ? "—" : `${d.trades.win_rate}%`}</b>
              <span className="small muted">{d.trades.closed ? `${d.trades.wins} of ${d.trades.closed} closed trades since ${date(d.trades.since)}` : "no closed trades in their latest fills"}</span>
            </div>
            <div>
              <span className="muted small">Worst drop, 30 days</span>
              <b className={d.worst_drop_30d?.usd ? "down" : ""}>{d.worst_drop_30d ? usd(-d.worst_drop_30d.usd) : "—"}</b>
              <span className="small muted">{d.worst_drop_30d?.pct != null ? `${d.worst_drop_30d.pct}% of the account at its peak` : ""}</span>
            </div>
          </div>
          {!r && <p className="small muted">This account is not on the top-trader list, so 7 / 30 day and all-time profit aren't shown.</p>}

          <h4>Open positions</h4>
          {d.positions.length === 0 ? <p className="muted small">No open positions right now. Follow to get an alert when this trader opens one.</p> : (
            <div className="tablewrap">
              <table className="grid traderpos">
                <thead><tr><th className="left">Coin</th><th className="left">Side</th><th>Size</th><th>Entry</th><th>Stop</th><th>Liquidation</th><th>Profit now</th><th className="left">Copy</th></tr></thead>
                <tbody>{d.positions.map((p) => <PositionRow key={p.coin} p={p} t={d} />)}</tbody>
              </table>
            </div>
          )}

          {d.trades.last.length > 0 && (
            <>
              <h4>Latest closed trades</h4>
              <div className="closedlist">
                {d.trades.last.slice(0, 12).map((c, i) => (
                  <span key={i} className={`chip ${c.pnl > 0 ? "up" : "down"}`} title={new Date(c.time).toLocaleString()}>
                    {c.side === "LONG" ? "Long" : "Short"} {c.coin} {usd(c.pnl, true)}
                  </span>
                ))}
              </div>
            </>
          )}

          {d.fills.length > 0 && (
            <details className="small">
              <summary>Latest fills ({d.fills.length})</summary>
              <ul className="filllist">
                {d.fills.map((x, i) => (
                  <li key={i}><span className="muted">{date(x.time)} {time(x.time)}</span> {x.dir} {x.coin} {usd(x.usd)} at {price(x.px)}{x.pnl ? <b className={sign(x.pnl)}> {usd(x.pnl, true)}</b> : null}</li>
                ))}
              </ul>
            </details>
          )}

          <p className="small muted btfoot">
            Read from Hyperliquid's public data {ago(d.time)}{d.via === "browser" ? " by your browser, because Hyperliquid is limiting FlowRadar's server right now" : ""}; every account there is public. Win rate counts a trade when the position goes back to zero, fees included, over the fills Hyperliquid returns (latest 2,000).
            {" "}Worst drop uses trading profit only, so deposits and withdrawals don't count. Copy puts the trade's details on your clipboard; you place it yourself.
            {" "}Past results don't predict future ones. Market data, not advice.
          </p>
        </>
      )}
    </section>
  );
}

function MovesFeed({ moves }: { moves: TraderMove[] }) {
  if (!moves.length) return <p className="muted small">No position changes yet. Moves of the top 25 traders show here as they happen.</p>;
  return (
    <ul className="movefeed">
      {moves.slice(0, 8).map((m) => (
        <li key={m.id}>
          <button className="linklike" onClick={() => openTrader(m.addr)}>
            <span className={m.kind === "CLOSE" || m.kind === "REDUCE" ? "muted" : m.side === "LONG" ? "up" : "down"}>●</span> {moveLine(m)}
          </button>
          <span className="muted small"> {ago(m.time)}</span>
        </li>
      ))}
    </ul>
  );
}

export default function TopTraders() {
  const access = useAccess();
  const follows = useFollows();
  const [v, setV] = useState<TradersView | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [sort, setSort] = useState<Sort>("pnl_30d");
  const [sel, setSel] = useState(addrFromHash());
  const [lookup, setLookup] = useState("");
  const [, tick] = useState(0);
  const tier = access?.tier ?? "";
  const feats = access?.features.join(",") ?? "";

  useEffect(() => {
    const on = () => setSel(addrFromHash());
    window.addEventListener("hashchange", on);
    window.addEventListener("fr-trader", on);
    return () => { window.removeEventListener("hashchange", on); window.removeEventListener("fr-trader", on); };
  }, []);

  useEffect(() => {
    let stop = false;
    const load = () => loadTraders()
      .then((d) => { if (!stop) { setV(d); setErr(null); } })
      .catch((e) => !stop && setErr(e instanceof Error ? e.message : "FlowRadar's server can't be reached"));
    load();
    const iv = window.setInterval(load, 20_000);
    const t = window.setInterval(() => tick((n) => n + 1), 10_000);
    return () => { stop = true; window.clearInterval(iv); window.clearInterval(t); };
  }, [tier, feats]);

  const rows = useMemo(() => [...(v?.rows ?? [])].sort((a, b) => (b[sort] as number) - (a[sort] as number)), [v, sort]);
  const limit = v?.follow_limit ?? 1;
  const canOpen = (r: TraderRow) => !!v && (v.all_open || r.rank <= v.free_ranks);
  const fresh = !!v && !v.error && v.rows.length > 0 && Date.now() - v.updated < 20 * 60_000;
  const state = err && !v ? "offline" : !v ? "none" : fresh ? "live" : "stale";

  return (
    <div className="toptraders">
      {sel && <TraderCard addr={sel} row={v?.rows.find((r) => r.addr === sel)} limit={limit} onClose={() => openTrader("")} />}
      <section className="card" aria-label="Top traders to follow">
        <div className="row between wrap mfhead">
          <div>
            <h3>Top traders to follow</h3>
            <p className="muted small">
              The most profitable big accounts on Hyperliquid, an exchange where every account is public. Accounts worth $250K or more, ranked by real profit.
              {" "}Follow one to get an alert the moment they open, add to, cut or close a position, then copy the trade's details.
            </p>
          </div>
          <LiveBadge state={state} at={v?.updated ?? 0} />
        </div>
        {err && <div className="warnline small">{err}. Nothing is shown rather than old or made-up numbers.</div>}
        {v && v.error && <div className="warnline small">{v.error}.{v.rows.length ? ` Showing the list from ${time(v.updated)}.` : ""}</div>}
        {v && !v.enabled && <div className="muted small">Top traders are switched off on this server.</div>}
        {!v && !err && <div className="muted small">Loading Hyperliquid's top traders…</div>}

        {follows.length > 0 && (
          <div className="followstrip small">
            <b>Following:</b>{" "}
            {follows.map((f) => (
              <button key={f.addr} className="chip" onClick={() => openTrader(f.addr)}>{traderName(f)}</button>
            ))}
            <span className="muted"> Alerts come while FlowRadar is open in a tab. Turn on desktop notifications in Alerts to get them in the background.</span>
          </div>
        )}

        {v && v.rows.length > 0 && (
          <>
            <h4>Latest moves</h4>
            <MovesFeed moves={v.moves} />
            <div className="row between wrap">
              <div className="seg small" role="group" aria-label="Sort traders">
                {SORTS.map(([k, label]) => <button key={k} className={sort === k ? "on" : ""} onClick={() => setSort(k)}>{label}</button>)}
              </div>
              {v.all_open && (
                <form className="row gap small" onSubmit={(e) => {
                  e.preventDefault();
                  const a = lookup.trim().toLowerCase();
                  if (/^0x[0-9a-f]{40}$/.test(a)) { openTrader(a); setLookup(""); }
                }}>
                  <input value={lookup} onChange={(e) => setLookup(e.target.value)} placeholder="Any Hyperliquid address (0x…)" aria-label="Hyperliquid address" />
                  <button type="submit">Open</button>
                </form>
              )}
            </div>
            <div className="tablewrap">
              <table className="grid tradertable">
                <thead>
                  <tr>
                    <th>#</th><th className="left">Trader</th><th>Account</th><th>7 days</th><th>30 days</th><th>All time</th><th className="left"></th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => {
                    const open = canOpen(r);
                    return (
                      <tr key={r.addr} className={sel === r.addr ? "sel" : ""}>
                        <td className="num muted">{r.rank}</td>
                        <td className="left">
                          <button className="linklike" onClick={() => openTrader(r.addr)}>
                            <b>{traderName(r)}</b>{r.name && <span className="muted small mono"> {shortAddr(r.addr)}</span>}
                          </button>
                        </td>
                        <td className="num">{usd(r.account)}</td>
                        <td className={`num ${sign(r.pnl_7d)}`}>{usd(r.pnl_7d, true)}<div className="small">{roi(r.roi_7d)}</div></td>
                        <td className={`num ${sign(r.pnl_30d)}`}>{usd(r.pnl_30d, true)}<div className="small">{roi(r.roi_30d)}</div></td>
                        <td className={`num ${sign(r.pnl_all)}`}>{usd(r.pnl_all, true)}</td>
                        <td className="left">
                          <div className="row gap">
                            <button className="small" onClick={() => openTrader(r.addr)}>{open ? "Details" : <><Icon name="lock" /> Details</>}</button>
                            {open && <FollowButton t={r} limit={limit} small />}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <p className="small muted btfoot">
              From Hyperliquid's public leaderboard, list updated {time(v.updated)}; positions of the top 25 and of every followed trader are read every 20 seconds.
              {" "}Profit is what Hyperliquid reports for each account. Past results don't predict future ones. Market data, not advice.
            </p>
            {!v.all_open && <Paywall feature="positions" compact title={`Full cards for all ${v.rows.length} traders (the top ${v.free_ranks} are free)`} />}
          </>
        )}
      </section>
    </div>
  );
}
