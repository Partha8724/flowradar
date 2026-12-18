/**
 * Big traders on Binance futures: what the biggest accounts hold, next to everyone else.
 * Data comes from the FlowRadar server; when Binance refuses the server's location (HTTP 451), this browser asks
 * Binance's public futures data itself (same three addresses, read only). Same maths as backend/flowradar/bigtraders.py.
 */
import { apiGet } from "./api";

export interface BigTraderRow {
  symbol: string;
  base: string;
  time: number;
  top_pos_long: number;
  lean: "LONG" | "SHORT" | "EVEN";
  top_acc_long?: number;
  all_long?: number;
  gap?: number;
  chg_1h?: number;
  chg_24h?: number;
  chart: [number, number, number | null][];
}

export interface BigTradersView {
  enabled: boolean;
  symbols: string[];
  free: string[];
  allowed: string[];
  locked: string[];
  rows: BigTraderRow[];
  blocked: boolean;
  error: string | null;
  updated: number;
  ts: number;
  source: string;
  /** set here: the rows were read by this browser from Binance, because Binance refuses the server */
  via?: "server" | "browser";
}

export const BINANCE_FAPI = "https://fapi.binance.com";
const PATHS = {
  pos: "/futures/data/topLongShortPositionRatio",
  acc: "/futures/data/topLongShortAccountRatio",
  all: "/futures/data/globalLongShortAccountRatio",
} as const;
type Key = keyof typeof PATHS;
type Series = Map<number, number>;
const STEP = 300_000;
const HOUR = 3_600_000;
const CHART_EVERY = 1_800_000;

export function parse(rows: unknown): Series {
  const out: Series = new Map();
  if (!Array.isArray(rows)) return out;
  for (const r of rows) {
    const t = Number((r as { timestamp?: unknown }).timestamp);
    const v = Number((r as { longAccount?: unknown }).longAccount);
    if (Number.isFinite(t) && Number.isFinite(v) && (r as { longAccount?: unknown }).longAccount !== undefined) out.set(t, v);
  }
  return out;
}

export function lean(longPct: number): BigTraderRow["lean"] {
  return longPct >= 55 ? "LONG" : longPct <= 45 ? "SHORT" : "EVEN";
}

const r1 = (v: number) => Math.round(v * 10) / 10;

function at(s: Series, ts: number): number | null {
  let best: number | null = null;
  for (const t of [...s.keys()].sort((a, b) => a - b)) {
    if (t <= ts) best = t;
    else break;
  }
  if (best === null || ts - best > 2 * STEP) return null;
  return s.get(best) ?? null;
}

const newest = (s: Series) => Math.max(...s.keys());

/** One coin's row from its three series (share long 0..1 per 5-minute timestamp). */
export function buildRow(symbol: string, d: Partial<Record<Key, Series>>): BigTraderRow | null {
  const pos = d.pos;
  if (!pos || !pos.size) return null;
  const last = newest(pos);
  const now = (pos.get(last) ?? 0) * 100;
  const row: BigTraderRow = { symbol, base: symbol.replace(/USDT$/, ""), time: last, top_pos_long: r1(now), lean: lean(now), chart: [] };
  if (d.acc?.size) row.top_acc_long = r1((d.acc.get(newest(d.acc)) ?? 0) * 100);
  const crowd = d.all;
  if (crowd?.size) {
    row.all_long = r1((crowd.get(newest(crowd)) ?? 0) * 100);
    row.gap = r1(now - row.all_long);
  }
  const h1 = at(pos, last - HOUR);
  if (h1 !== null) row.chg_1h = r1(now - h1 * 100);
  const h24 = at(pos, last - 24 * HOUR);
  if (h24 !== null) row.chg_24h = r1(now - h24 * 100);
  for (const t of [...pos.keys()].sort((a, b) => a - b)) {
    if ((last - t) % CHART_EVERY === 0) {
      const c = crowd?.size ? at(crowd, t) : null;
      row.chart.push([t, r1((pos.get(t) ?? 0) * 100), c === null ? null : r1(c * 100)]);
    }
  }
  return row;
}

// ---------- browser fallback: ask Binance from this browser ----------
const cache = new Map<string, Partial<Record<Key, Series>>>();
let lastRead = 0;

async function readSeries(symbol: string, key: Key, fetcher: typeof fetch): Promise<Series> {
  const have = cache.get(symbol)?.[key];
  const limit = have?.size ? 6 : 289;
  const r = await fetcher(`${BINANCE_FAPI}${PATHS[key]}?symbol=${encodeURIComponent(symbol)}&period=5m&limit=${limit}`);
  if (!r.ok) throw new Error(`Binance answered ${r.status}`);
  const fresh = parse(await r.json());
  const s: Series = have ?? new Map();
  fresh.forEach((v, t) => s.set(t, v));
  if (s.size) {
    const cut = newest(s) - 24 * HOUR - STEP;
    for (const t of [...s.keys()]) if (t < cut) s.delete(t);
  }
  return s;
}

/** Reads the allowed coins straight from Binance in this browser. Throws when Binance can't be reached from here. */
export async function readFromBrowser(symbols: string[], fetcher: typeof fetch = fetch): Promise<{ rows: BigTraderRow[]; updated: number }> {
  for (const sym of symbols) {
    const d: Partial<Record<Key, Series>> = cache.get(sym) ?? {};
    for (const key of Object.keys(PATHS) as Key[]) d[key] = await readSeries(sym, key, fetcher);
    cache.set(sym, d);
  }
  lastRead = Date.now();
  return { rows: symbols.map((s) => buildRow(s, cache.get(s) ?? {})).filter((r): r is BigTraderRow => !!r), updated: lastRead };
}

/** Server first; if Binance refuses the server, this browser reads Binance itself. */
export async function loadBigTraders(fetcher: typeof fetch = fetch): Promise<BigTradersView> {
  const v = await apiGet<BigTradersView>("/api/bigtraders");
  if (!v.blocked || !v.allowed.length) return { ...v, via: "server" };
  const b = await readFromBrowser(v.allowed, fetcher);
  return { ...v, rows: b.rows, updated: b.updated, error: null, via: "browser" };
}

/** For tests. */
export function _resetBrowserCache() {
  cache.clear();
  lastRead = 0;
}
