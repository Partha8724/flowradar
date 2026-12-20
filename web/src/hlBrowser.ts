import type { TraderDetail, TraderPosition, TraderRow } from "./topTraders";

/**
 * A trader's card read straight from Hyperliquid in this browser, used only when Hyperliquid refuses FlowRadar's
 * server (it limits requests per address, and the server's address is shared). Same public API and same rules as the
 * server (backend/flowradar/hltraders.py), so the card shows the same numbers either way. Nothing here trades.
 */
export const HL_INFO = "https://api.hyperliquid.xyz/info";

type Obj = Record<string, unknown>;
const num = (v: unknown): number => {
  const x = typeof v === "number" ? v : parseFloat(String(v ?? ""));
  return Number.isFinite(x) ? x : 0;
};
const isObj = (v: unknown): v is Obj => !!v && typeof v === "object" && !Array.isArray(v);
/** Main perpetuals only: spot pairs are "@123" or "PURR/USDC", other markets are "dex:COIN". */
export const perpCoin = (c: string) => !!c && !c.startsWith("@") && !c.includes("/") && !c.includes(":");

export function positions(state: unknown): TraderPosition[] {
  const out: TraderPosition[] = [];
  const aps = isObj(state) && Array.isArray(state.assetPositions) ? state.assetPositions : [];
  for (const ap of aps) {
    const p = isObj(ap) ? ap.position : null;
    if (!isObj(p) || !perpCoin(String(p.coin ?? ""))) continue;
    const szi = num(p.szi);
    if (!szi) continue;
    const lev: Obj = isObj(p.leverage) ? p.leverage : {};
    const value = Math.abs(num(p.positionValue));
    out.push({
      coin: String(p.coin), side: szi > 0 ? "LONG" : "SHORT", size: Math.abs(szi), usd: value,
      entry: num(p.entryPx), mark: value / Math.abs(szi), lev: num(lev.value), lev_type: String(lev.type ?? ""),
      liq: num(p.liquidationPx) || null, upnl: num(p.unrealizedPnl), roe: num(p.returnOnEquity) * 100, margin: num(p.marginUsed),
    });
  }
  return out.sort((a, b) => b.usd - a.usd);
}

export function accountValue(state: unknown): number {
  return isObj(state) && isObj(state.marginSummary) ? num(state.marginSummary.accountValue) : 0;
}

/** Open trigger orders that close a position -> {coin: {stop, tp}}; several of one kind are all kept. */
export function stops(orders: unknown): Record<string, { stop?: number | number[]; tp?: number | number[] }> {
  const lists: Record<string, { stop: number[]; tp: number[] }> = {};
  for (const o of Array.isArray(orders) ? orders : []) {
    if (!isObj(o) || !o.isTrigger || !perpCoin(String(o.coin ?? "")) || !(o.reduceOnly || o.isPositionTpsl)) continue;
    const px = num(o.triggerPx);
    if (px <= 0) continue;
    const kind = String(o.orderType ?? "").toLowerCase();
    const key = kind.includes("take profit") ? "tp" : kind.includes("stop") ? "stop" : null;
    if (!key) continue;
    (lists[String(o.coin)] ??= { stop: [], tp: [] })[key].push(px);
  }
  const out: Record<string, { stop?: number | number[]; tp?: number | number[] }> = {};
  for (const [coin, l] of Object.entries(lists)) {
    out[coin] = {};
    if (l.stop.length) out[coin].stop = l.stop.length === 1 ? l.stop[0] : l.stop;
    if (l.tp.length) out[coin].tp = l.tp.length === 1 ? l.tp[0] : l.tp;
  }
  return out;
}

/** Win rate from real fills: a trade closes when that coin's position goes back to zero or flips. */
export function roundTrips(fills: unknown): TraderDetail["trades"] {
  const rows = (Array.isArray(fills) ? fills : []).filter((x): x is Obj => isObj(x) && perpCoin(String(x.coin ?? "")));
  rows.sort((a, b) => num(a.time) - num(b.time));
  const open: Record<string, number> = {};
  const trades: { coin: string; side: string; pnl: number; time: number }[] = [];
  for (const x of rows) {
    const coin = String(x.coin);
    const start = num(x.startPosition);
    const sz = num(x.sz);
    const end = start + (x.side === "B" ? sz : -sz);
    open[coin] = (open[coin] ?? 0) + num(x.closedPnl) - num(x.fee);
    if (start !== 0 && (Math.abs(end) < 1e-12 || (start > 0) !== (end > 0))) {
      trades.push({ coin, side: start > 0 ? "LONG" : "SHORT", pnl: open[coin], time: num(x.time) });
      open[coin] = 0;
    }
  }
  const wins = trades.filter((t) => t.pnl > 0).length;
  return {
    closed: trades.length, wins, win_rate: trades.length ? Math.round((1000 * wins) / trades.length) / 10 : null,
    since: rows.length ? num(rows[0].time) : 0, fills: rows.length, last: trades.slice(-20).reverse(),
  };
}

export function recentFills(fills: unknown, n = 25): TraderDetail["fills"] {
  const out: TraderDetail["fills"] = [];
  for (const x of Array.isArray(fills) ? fills : []) {
    if (!isObj(x) || !perpCoin(String(x.coin ?? ""))) continue;
    const px = num(x.px), sz = num(x.sz);
    out.push({ coin: String(x.coin), dir: String(x.dir ?? ""), px, sz, usd: px * sz, pnl: num(x.closedPnl), time: num(x.time) });
    if (out.length >= n) break;
  }
  return out;
}

/** Largest fall in trading P&L from a peak in the window, in $ and as % of the account at that peak. */
export function worstDrop(portfolio: unknown, window = "month"): TraderDetail["worst_drop_30d"] {
  const entry = Array.isArray(portfolio) ? portfolio.find((p) => Array.isArray(p) && p[0] === window) : null;
  const data = entry ? entry[1] : null;
  if (!isObj(data)) return null;
  const pnl = (Array.isArray(data.pnlHistory) ? data.pnlHistory : [])
    .filter((p): p is [unknown, unknown] => Array.isArray(p) && p[1] !== null && p[1] !== undefined)
    .map(([t, v]) => [num(t), num(v)] as const);
  const acct = new Map((Array.isArray(data.accountValueHistory) ? data.accountValueHistory : [])
    .filter(Array.isArray).map(([t, v]) => [num(t), num(v)] as const));
  if (pnl.length < 2) return null;
  let [peakT, peakV] = pnl[0], worst = 0, worstT = pnl[0][0];
  for (const [t, v] of pnl) {
    if (v > peakV) [peakT, peakV] = [t, v];
    if (peakV - v > worst) [worst, worstT] = [peakV - v, peakT];
  }
  const base = acct.get(worstT) || Math.max(0, ...acct.values());
  return { usd: worst, pct: base > 0 ? Math.round((1000 * worst) / base) / 10 : null };
}

async function info(body: Obj, fetcher: typeof fetch): Promise<unknown> {
  const r = await fetcher(HL_INFO, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) throw new Error(r.status === 429 ? "Hyperliquid is busy (too many requests); trying again shortly" : `Hyperliquid answered ${r.status}`);
  return r.json();
}

/** Reads one trader's card from this browser. `row` is their leaderboard entry, when they are on the board. */
export async function readTraderInBrowser(addr: string, row: TraderRow | undefined, fetcher: typeof fetch = fetch): Promise<TraderDetail> {
  const user = addr.toLowerCase();
  // one after another: four reads at once from one browser is the kind of burst Hyperliquid refuses
  const state = await info({ type: "clearinghouseState", user }, fetcher);
  const orders = await info({ type: "frontendOpenOrders", user }, fetcher);
  const fills = await info({ type: "userFills", user }, fetcher);
  const pf = await info({ type: "portfolio", user }, fetcher);
  const st = stops(orders);
  const ps = positions(state).map((p) => ({ ...p, ...st[p.coin] }));
  const results = row ? Object.fromEntries(Object.entries(row).filter(([k]) => /^(pnl|roi|vlm)_/.test(k))) as Partial<TraderRow> : null;
  return {
    addr: user, name: row?.name ?? "", rank: row?.rank ?? null, account: accountValue(state) || row?.account || 0,
    results, positions: ps, trades: roundTrips(fills), fills: recentFills(fills), worst_drop_30d: worstDrop(pf),
    time: Date.now(), source: "Hyperliquid public API, read by this browser", via: "browser",
  };
}
