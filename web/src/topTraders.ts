import { useSyncExternalStore } from "react";
import { ApiError, apiGet } from "./api";
import { readTraderInBrowser } from "./hlBrowser";
import { price, usd } from "./format";

/** Top traders to follow: real Hyperliquid accounts (all public), served by FlowRadar's server. */

export interface TraderRow {
  addr: string;
  name: string;
  rank: number;
  account: number;
  pnl_1d: number; roi_1d: number; vlm_1d: number;
  pnl_7d: number; roi_7d: number; vlm_7d: number;
  pnl_30d: number; roi_30d: number; vlm_30d: number;
  pnl_all: number; roi_all: number; vlm_all: number;
}

export type MoveKind = "OPEN" | "ADD" | "REDUCE" | "CLOSE" | "FLIP";

export interface TraderMove {
  id: string;
  addr: string;
  name: string;
  rank: number | null;
  coin: string;
  kind: MoveKind;
  side: "LONG" | "SHORT";
  before: number;
  after: number;
  usd: number;
  size_usd: number;
  entry: number | null;
  lev: number | null;
  liq: number | null;
  mark: number;
  time: number;
}

export interface TradersView {
  enabled: boolean;
  rows: TraderRow[];
  updated: number;
  moves: TraderMove[];
  error: string;
  free_ranks: number;
  all_open: boolean;
  follow_limit: number;
  ts: number;
  source: string;
  /** when the server last read any account's positions (ms; 0 = not yet) */
  read_at?: number;
}

export interface TraderPosition {
  coin: string;
  side: "LONG" | "SHORT";
  size: number;
  usd: number;
  entry: number;
  mark: number;
  lev: number;
  lev_type: string;
  liq: number | null;
  upnl: number;
  roe: number;
  margin: number;
  stop?: number | number[];
  tp?: number | number[];
}

export interface TraderDetail {
  addr: string;
  name: string;
  rank: number | null;
  account: number;
  results: Partial<TraderRow> | null;
  positions: TraderPosition[];
  trades: { closed: number; wins: number; win_rate: number | null; since: number; fills: number; last: { coin: string; side: string; pnl: number; time: number }[] };
  fills: { coin: string; dir: string; px: number; sz: number; usd: number; pnl: number; time: number }[];
  worst_drop_30d: { usd: number; pct: number | null } | null;
  time: number;
  source: string;
  /** "browser": Hyperliquid refused the server, so this browser read the card itself */
  via?: "server" | "browser";
}

export const loadTraders = () => apiGet<TradersView>("/api/traders");
/**
 * Server first. When the server says Hyperliquid refused it (HTTP 502, usually "too many requests" from its shared
 * address), this browser reads the same public data itself. A locked card (402) stays locked.
 */
export async function loadTrader(addr: string, row?: TraderRow, fetcher: typeof fetch = fetch,
  get: (p: string) => Promise<TraderDetail> = (p) => apiGet<TraderDetail>(p)): Promise<TraderDetail> {
  try {
    return { ...(await get(`/api/traders/${addr}`)), via: "server" };
  } catch (e) {
    if (!(e instanceof ApiError && e.status === 502)) throw e;
    return readTraderInBrowser(addr, row, fetcher);
  }
}

export const shortAddr = (a: string) => `${a.slice(0, 6)}…${a.slice(-4)}`;
export const traderName = (t: { name?: string; addr: string }) => t.name || shortAddr(t.addr);

/** Hyperliquid's small-price coins are quoted per 1,000 ("kPEPE"); Binance lists the same as 1000PEPEUSDT. */
export function binanceSymbol(coin: string): string {
  return /^k[A-Z]/.test(coin) ? `1000${coin.slice(1)}USDT` : `${coin}USDT`;
}
export const binanceLink = (coin: string) => `https://www.binance.com/en/futures/${binanceSymbol(coin)}`;
export const hyperliquidLink = (coin: string) => `https://app.hyperliquid.xyz/trade/${encodeURIComponent(coin)}`;
export const explorerLink = (addr: string) => `https://app.hyperliquid.xyz/explorer/address/${addr}`;

const list = (v: number | number[] | undefined) => (v === undefined ? "" : (Array.isArray(v) ? v : [v]).map(price).join(" / "));

/** The text the Copy button puts on the clipboard: everything needed to place the same trade by hand. */
export function copyText(p: TraderPosition, t: { name?: string; addr: string; pnl_30d?: number }): string {
  const lines = [
    `${p.side} ${p.coin} (copied from a Hyperliquid trader)`,
    `Entry ${price(p.entry)} · now ${price(p.mark)}`,
    `Leverage ${p.lev}x ${p.lev_type}`.trim(),
  ];
  const sl = list(p.stop), tp = list(p.tp);
  lines.push(sl ? `Stop ${sl}` : "Stop: the trader has no stop order set");
  if (tp) lines.push(`Take profit ${tp}`);
  if (p.liq) lines.push(`Their liquidation price ${price(p.liq)}`);
  lines.push(`Their size ${usd(p.usd)}`);
  lines.push(`Trader ${traderName(t)} (${t.addr})${t.pnl_30d !== undefined ? `, 30-day profit ${usd(t.pnl_30d, true)}` : ""}`);
  lines.push("From FlowRadar. Real data, not advice: size the trade for your own account.");
  return lines.join("\n");
}

export const MOVE_TEXT: Record<MoveKind, string> = {
  OPEN: "opened",
  ADD: "added to",
  REDUCE: "cut",
  CLOSE: "closed",
  FLIP: "flipped to",
};

export function moveLine(m: TraderMove): string {
  const what = m.kind === "FLIP" ? `${m.side.toLowerCase()} ${m.coin}` : `a ${m.side.toLowerCase()} ${m.coin}`;
  return `${traderName(m)} ${MOVE_TEXT[m.kind]} ${what}${m.kind === "CLOSE" ? "" : ` (${usd(m.size_usd)} now)`}`;
}

// ---------- followed traders, kept in this browser ----------
export interface Followed {
  addr: string;
  name: string;
}
const KEY = "fr.traders.follow.v1";

function load(): Followed[] {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) || "[]");
    return Array.isArray(v)
      ? v.filter((x) => x && typeof x.addr === "string" && /^0x[0-9a-f]{40}$/.test(x.addr)).map((x) => ({ addr: x.addr, name: String(x.name || "") })).slice(0, 50)
      : [];
  } catch {
    return [];
  }
}

let follows = load();
const listeners = new Set<() => void>();
const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => { listeners.delete(l); };
};
function save() {
  try {
    localStorage.setItem(KEY, JSON.stringify(follows));
  } catch {
    /* ignore */
  }
  listeners.forEach((l) => l());
}

export const getFollows = () => follows;
export const useFollows = () => useSyncExternalStore(subscribe, getFollows, getFollows);
export const isFollowing = (addr: string) => follows.some((f) => f.addr === addr);

/** Follow or unfollow; returns false when following would pass the plan's limit. */
export function toggleFollow(t: { addr: string; name?: string }, limit: number): boolean {
  if (isFollowing(t.addr)) {
    follows = follows.filter((f) => f.addr !== t.addr);
    save();
    return true;
  }
  if (follows.length >= limit) return false;
  follows = [...follows, { addr: t.addr, name: t.name || "" }];
  save();
  return true;
}

// ---------- asking the server for followed traders' moves ----------
interface MovesAnswer { moves: TraderMove[]; watching: string[]; limit: number; error: string; ts: number }

let since = 0;
const seen = new Set<string>();

/** One check: new moves of followed traders, oldest first, each at most once. The first check only sets the start. */
export async function checkMoves(fetcher: (path: string) => Promise<MovesAnswer> = (p) => apiGet<MovesAnswer>(p)): Promise<TraderMove[]> {
  if (!follows.length) return [];
  const first = since === 0;
  const a = await fetcher(`/api/traders/moves?addrs=${follows.map((f) => f.addr).join(",")}&since=${since}`);
  const fresh = a.moves.filter((m) => !seen.has(m.id)).sort((x, y) => x.time - y.time);
  fresh.forEach((m) => seen.add(m.id));
  since = Math.max(since, a.ts - 60_000, ...a.moves.map((m) => m.time));
  return first ? [] : fresh;
}

export function _resetMoves() {
  since = 0;
  seen.clear();
}

/** Runs for the whole visit: every 15 s while someone is followed, hands new moves to `on`. */
export function startFollowing(on: (m: TraderMove) => void): () => void {
  let stop = false;
  let timer = 0;
  const tick = async () => {
    try {
      (await checkMoves()).forEach(on); // also while the tab is hidden: desktop notifications still arrive
    } catch {
      /* the next check tries again; the panel shows the error */
    }
    if (!stop) timer = window.setTimeout(tick, 15_000);
  };
  timer = window.setTimeout(tick, 2_000);
  return () => {
    stop = true;
    window.clearTimeout(timer);
  };
}
