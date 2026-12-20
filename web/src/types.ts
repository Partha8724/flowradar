export type Market = "spot" | "futures";
export type WindowKey = "1m" | "5m" | "15m" | "1h";
export type Signal = "HEAVY_BUY" | "BUYING" | "NEUTRAL" | "SELLING" | "HEAVY_SELL";

export interface Wall {
  price: number;
  usd: number;
  dist_pct: number;
  is_wall: boolean;
}

export interface BookSummary {
  bid?: number;
  ask?: number;
  spread_pct?: number;
  bid_usd?: number;
  ask_usd?: number;
  bid_qty?: number;
  ask_qty?: number;
  imbalance?: number;
  /** imbalance and bid/ask money are averaged over this many seconds (0 = not smoothed yet) */
  smooth_sec?: number;
  bid_wall?: Wall;
  ask_wall?: Wall;
}

export interface WindowStats {
  buy_usd: number;
  sell_usd: number;
  volume_usd: number;
  buy_qty: number;
  sell_qty: number;
  net_qty: number;
  delta_usd: number;
  delta_ratio: number;
  buy_pct: number;
  spike: number;
  trades: number;
  whale_buys: number;
  whale_sells: number;
  whale_buy_usd: number;
  whale_sell_usd: number;
  signal: Signal;
  score: number;
}

export interface ScannerRow extends WindowStats {
  symbol: string;
  base: string;
  price: number;
  chg24h: number;
  vol24h: number;
  book: BookSummary;
  has_full_book: boolean;
  popular: boolean;
  tf: Record<WindowKey, { b: number; s: number; d: number; bq: number; sq: number }>;
  collecting?: Partial<Record<WindowKey, [number, number]>>;
  pos?: { s?: PositionState; oi?: number; oi5?: number; tl?: number } | null;
}

export type PositionState = "NEW_LONGS" | "NEW_SHORTS" | "SHORTS_CLOSING" | "LONGS_CLOSING" | "FLAT";
export type PositionKind = Exclude<PositionState, "FLAT"> | "LONG_LIQUIDATED" | "SHORT_LIQUIDATED";

export interface PositionEvent {
  market: Market;
  symbol: string;
  base: string;
  kind: PositionKind;
  text: string;
  usd: number;
  qty: number;
  price: number;
  time: number;
  oi_change_usd?: number;
  taker_delta_usd?: number;
  interval_sec?: number;
}

export interface PositionsDetail {
  error?: string | null;
  oi_coins?: number;
  oi_usd?: number;
  oi_age_sec?: number;
  oi_chg_5m_usd?: number;
  oi_chg_5m_pct?: number;
  state_5m?: PositionState;
  oi_chg_1h_usd?: number;
  oi_chg_1h_pct?: number;
  state_1h?: PositionState;
  top?: { top_long_pct?: number; top_ratio?: number; all_long_pct?: number; time?: number };
  liq_1h?: { long_usd: number; short_usd: number; count: number };
  events?: PositionEvent[];
}

export interface WhaleEvent {
  market: Market;
  symbol: string;
  side: "BUY" | "SELL";
  price: number;
  qty: number;
  usd: number;
  time: number;
  threshold: number;
}

export type Level = [number, number];
export type Trade = [number, number, number, boolean, number, number?]; // time, price, qty, isBuy, usd, exchange trade id

export interface SymbolDetail {
  market: Market;
  symbol: string;
  price: number;
  chg24h: number;
  vol24h: number;
  cvd: number;
  windows: Record<WindowKey, WindowStats>;
  /** windows that are not complete yet after a restart: {"1h": [12, 60]} = 12 of 60 minutes collected */
  collecting?: Partial<Record<WindowKey, [number, number]>>;
  whale_threshold: number;
  book_summary: BookSummary;
  tick_size: number;
  book: { bids: Level[]; asks: Level[]; full: boolean; partial?: boolean; update_id: number } | null;
  big_orders: BigOrdersSummary | null;
  big_order_threshold: number;
  positions?: PositionsDetail | null;
}

export interface FocusMsg {
  type: "focus";
  market: Market;
  symbol: string;
  detail?: SymbolDetail;
  trades?: Trade[];
  cvd?: [number, number, number][];
  error?: string;
}

export interface FocusInitMsg {
  type: "focus_init";
  market: Market;
  symbol: string;
  full_book: boolean;
  heatmap: [number, number[], number[]][]; // sec, flat bids [p,q,p,q...], flat asks
  cvd: [number, number, number][];
  trades: Trade[];
}

export interface Pressure {
  ticks: number;
  up: number;
  down: number;
  up_pct: number;
}

export interface MT5View {
  symbol: string;
  /** "mt5" = your broker through the MT5 bridge; "okx" / "binance" = a public exchange price (no broker connected) */
  source?: "mt5" | "okx" | "binance";
  broker_symbol: string;
  description: string;
  category: "forex" | "metals" | "indices" | "energy" | "crypto";
  digits: number;
  spread_pips: number | null;
  day_open: number;
  chg_pct: number | null;
  pressure: Record<WindowKey, Pressure>;
  bid: number;
  ask: number;
  mid: number;
  spread: number | null;
  last_tick_age_sec: number | null;
  ticks_1m: number | null; // null: a public price read every few seconds, not a broker's ticks
  tick_activity: number | null;
  broker_buy_ticks: number;
  broker_sell_ticks: number;
  book: { bids: Level[]; asks: Level[] } | null;
  series: [number, number][];
}

export interface MetalsPair {
  mt5: string;
  binance: string; market?: "spot" | "futures";
  binance_price?: number;
  binance_flow?: Record<WindowKey, WindowStats>;
  binance_book?: BookSummary;
  basis?: number;
  basis_pct?: number;
}

export interface MetalsMsg {
  bridge_connected: boolean;
  bridge_info: { broker?: string; server?: string };
  last_seen_sec: number | null;
  symbols: Record<string, MT5View>;
  pairs: MetalsPair[];
  /** gold, silver and EUR/USD from public exchange prices while no MT5 bridge is connected */
  public_feed?: { on: boolean; symbols: string[]; venues: string[]; errors: Record<string, string> };
}

export interface BigOrderEvent {
  market: Market;
  symbol: string;
  base: string;
  time: number;
  event: "placed" | "pulled" | "filled";
  side: "BID" | "ASK";
  price: number;
  usd: number;
  qty: number;
  age_sec: number;
}

export interface TodayRow {
  symbol: string;
  base: string;
  popular: boolean;
  open: number;
  high: number;
  low: number;
  price: number;
  chg_pct: number;
  range_pct: number;
  volume_usd: number;
  buy_usd: number;
  sell_usd: number;
  net_usd: number;
  buy_pct: number;
  buy_qty: number;
  sell_qty: number;
  trades: number;
}

export interface BigOrdersSummary {
  real_placed_1h: number;
  flashed_1h: number;
  resting: { side: "BID" | "ASK"; price: number; usd: number; qty: number; age_sec: number }[];
}

/** A big move between wallets on a blockchain (see backend onchain.py). */
export interface WalletMove {
  id: string; chain: "btc" | "eth" | "xrp" | "tron"; coin: string; amount: number; usd: number;
  from: string; to: string; from_more: number; tx: string; time: number;
  from_label?: string; to_label?: string; tx_url?: string; from_url?: string; to_url?: string;
}

/** Live big-money flow: real whale trades of the last 15 minutes added up per coin (server: flow_msg). */
export interface FlowRow { symbol: string; base: string; buy_usd: number; sell_usd: number; net_usd: number; count: number; last: number }
export interface FlowTrade { s: string; m: Market; side: "BUY" | "SELL"; usd: number; t: number }
export interface FlowMsg { rows: FlowRow[]; trades: FlowTrade[]; ts: number; from: number; live: boolean; locked: number }
