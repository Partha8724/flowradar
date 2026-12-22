import { useSyncExternalStore } from "react";
import type { BigOrderEvent, PositionEvent, WalletMove, WhaleEvent } from "./types";
import { moveLine, traderName, type TraderMove } from "./topTraders";
import { price, qty, usd } from "./format";
import { isStarred } from "./watchlist";
import { haptic } from "./native";

/** In-browser alerts: toast + sound (+ optional desktop notification) for big trades and big orders. */

export interface AlertSettings {
  enabled: boolean;
  sound: boolean;
  desktop: boolean;
  minTradeUsd: number; // big market buy/sell (executed)
  bigOrders: boolean; // big limit orders placed / pulled / filled
  positions: boolean; // big traders opening / closing longs & shorts, liquidations (futures)
  minOrderUsd: number;
  popularOnly: boolean;
  watch: string; // comma separated coins, empty = all
  starredOnly: boolean; // only coins starred in "My coins"
  walletMoves: boolean; // big transfers between wallets on the blockchains
  traders: boolean; // moves of the Hyperliquid traders you follow
  minMoveUsd: number;
}

export interface Toast {
  id: number;
  kind: "buy" | "sell" | "info";
  title: string;
  body: string;
  href: string;
  time: number;
}

const KEY = "fr.alerts.v1";
const DEFAULTS: AlertSettings = {
  enabled: true,
  sound: false,
  desktop: false,
  minTradeUsd: 500_000,
  bigOrders: true,
  positions: true,
  minOrderUsd: 1_000_000,
  popularOnly: false,
  watch: "",
  starredOnly: false,
  walletMoves: true,
  traders: true,
  minMoveUsd: 5_000_000,
};
const POPULAR = new Set(["BTC", "ETH", "XRP", "SOL", "BNB", "DOGE", "ADA", "TRX", "LINK", "AVAX", "SUI", "DOT", "LTC", "BCH", "SHIB", "PEPE", "XLM", "HBAR", "UNI", "XAU", "XAG", "PAXG"]);

function loadSettings(): AlertSettings {
  try {
    return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(KEY) || "{}") };
  } catch {
    return { ...DEFAULTS };
  }
}

let settings = loadSettings();
let toasts: Toast[] = [];
let nextId = 1;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());
const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => {
    listeners.delete(l);
  };
};

export function useAlertSettings(): AlertSettings {
  return useSyncExternalStore(subscribe, () => settings);
}
export function useToasts(): Toast[] {
  return useSyncExternalStore(subscribe, () => toasts);
}

export function updateSettings(p: Partial<AlertSettings>) {
  settings = { ...settings, ...p };
  try {
    localStorage.setItem(KEY, JSON.stringify(settings));
  } catch {
    /* ignore */
  }
  if (p.sound) beep("info"); // also unlocks audio after a click
  if (p.desktop && "Notification" in window && Notification.permission === "default") Notification.requestPermission();
  emit();
}

export function dismiss(id: number) {
  toasts = toasts.filter((t) => t.id !== id);
  emit();
}

// ---------- sound (generated, no files needed) ----------
let ctx: AudioContext | null = null;
function beep(kind: Toast["kind"]) {
  try {
    ctx = ctx ?? new AudioContext();
    if (ctx.state === "suspended") ctx.resume();
    const notes = kind === "buy" ? [660, 990] : kind === "sell" ? [520, 330] : [740];
    notes.forEach((f, i) => {
      const o = ctx!.createOscillator();
      const g = ctx!.createGain();
      o.type = "sine";
      o.frequency.value = f;
      const t = ctx!.currentTime + i * 0.13;
      g.gain.setValueAtTime(0.0001, t);
      g.gain.exponentialRampToValueAtTime(0.25, t + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, t + 0.12);
      o.connect(g).connect(ctx!.destination);
      o.start(t);
      o.stop(t + 0.13);
    });
  } catch {
    /* audio not available */
  }
}

function passesCoinFilter(base: string): boolean {
  if (settings.starredOnly) return isStarred(base);
  const w = settings.watch.split(",").map((s) => s.trim().toUpperCase()).filter(Boolean);
  if (w.length) return w.includes(base.toUpperCase());
  if (settings.popularOnly) return POPULAR.has(base.toUpperCase());
  return true;
}

let lastSoundAt = 0;
function push(t: Omit<Toast, "id" | "time">) {
  const toast: Toast = { ...t, id: nextId++, time: Date.now() };
  toasts = [toast, ...toasts].slice(0, 4);
  emit();
  setTimeout(() => dismiss(toast.id), 9_000);
  haptic(t.kind); // a tap you can feel in the Android app
  if (settings.sound && Date.now() - lastSoundAt > 400) {
    lastSoundAt = Date.now();
    beep(t.kind);
  }
  if (settings.desktop && "Notification" in window && Notification.permission === "granted" && document.hidden) {
    try {
      new Notification(t.title, { body: t.body, icon: "/icon.svg", tag: t.title });
    } catch {
      /* ignore */
    }
  }
}

/** An alert rule the visitor set fired: always shown (they asked for it), with their sound / notification settings. */
export function notify(t: Omit<Toast, "id" | "time">) {
  push(t);
}

/** In a lesson or a practice round the market-wide pop-ups stay quiet (the visitor's own alerts still come). */
const studying = () => typeof location !== "undefined" && /^#\/learn(\/(lesson|practice)|$)/.test(location.hash);

export function onWhale(ev: WhaleEvent) {
  if (!settings.enabled || studying() || ev.usd < settings.minTradeUsd) return;
  const base = ev.symbol.replace(/USDT$/, "");
  if (!passesCoinFilter(base)) return;
  const buy = ev.side === "BUY";
  push({
    kind: buy ? "buy" : "sell",
    title: `${buy ? "BIG BUY" : "BIG SELL"} ${base} ${usd(ev.usd)}`,
    body: `${qty(ev.qty)} ${base} market ${buy ? "bought" : "sold"} at ${price(ev.price)}, ${ev.market === "spot" ? "Spot" : "Futures"}`,
    href: `#/coin/${ev.market}/${ev.symbol}`,
  });
}

export function onBigOrder(ev: BigOrderEvent) {
  if (!settings.enabled || studying() || !settings.bigOrders || ev.usd < settings.minOrderUsd) return;
  if (!passesCoinFilter(ev.base)) return;
  const bid = ev.side === "BID";
  const what = bid ? "buy order" : "sell order";
  const title =
    ev.event === "placed" ? `NEW BIG ${what.toUpperCase()} ${ev.base} ${usd(ev.usd)}`
    : ev.event === "filled" ? `BIG ${what.toUpperCase()} FILLED ${ev.base}`
    : `BIG ${what.toUpperCase()} PULLED ${ev.base}`;
  const body =
    ev.event === "placed" ? `${qty(ev.qty)} ${ev.base} waiting at ${price(ev.price)} (stayed ${ev.age_sec}s - real order)`
    : ev.event === "filled" ? `${usd(ev.usd)} at ${price(ev.price)} was hit by the market`
    : `${usd(ev.usd)} at ${price(ev.price)} removed after ${ev.age_sec}s before price reached it`;
  push({ kind: ev.event === "pulled" ? "info" : bid ? "buy" : "sell", title, body, href: `#/coin/${ev.market}/${ev.symbol}` });
}

export const POSITION_LABEL: Record<string, { title: string; kind: Toast["kind"]; plain: string }> = {
  NEW_LONGS: { title: "BIG TRADERS GOING LONG", kind: "buy", plain: "New long positions opened (betting price goes up)" },
  NEW_SHORTS: { title: "BIG TRADERS GOING SHORT", kind: "sell", plain: "New short positions opened (betting price goes down)" },
  SHORTS_CLOSING: { title: "SHORTS CLOSING", kind: "buy", plain: "Short sellers buying back (can push price up)" },
  LONGS_CLOSING: { title: "LONGS CLOSING", kind: "sell", plain: "Long holders selling out (can push price down)" },
  LONG_LIQUIDATED: { title: "LONG LIQUIDATED", kind: "sell", plain: "A long position was force-closed by Binance" },
  SHORT_LIQUIDATED: { title: "SHORT LIQUIDATED", kind: "buy", plain: "A short position was force-closed by Binance" },
};

export function onPosition(ev: PositionEvent) {
  if (!settings.enabled || !settings.positions || ev.usd < settings.minTradeUsd) return;
  if (!passesCoinFilter(ev.base)) return;
  const l = POSITION_LABEL[ev.kind];
  if (!l) return;
  push({
    kind: l.kind,
    title: `${l.title} ${ev.base} ${usd(ev.usd)}`,
    body: `${l.plain}, ${qty(ev.qty)} ${ev.base} at ${price(ev.price)}`,
    href: `#/coin/futures/${ev.symbol}`,
  });
}

const CHAIN_NAME: Record<string, string> = { btc: "Bitcoin", eth: "Ethereum", xrp: "XRP Ledger", tron: "Tron" };
const shortAddr = (a: string) => (a.length > 14 ? `${a.slice(0, 6)}…${a.slice(-4)}` : a);

export function onWalletMove(ev: WalletMove) {
  if (!settings.enabled || !settings.walletMoves || ev.usd < settings.minMoveUsd) return;
  if (!passesCoinFilter(ev.coin)) return;
  const from = ev.from_label || shortAddr(ev.from), to = ev.to_label || shortAddr(ev.to);
  push({
    kind: "info",
    title: `WHALE MOVE ${qty(ev.amount)} ${ev.coin} (${usd(ev.usd)})`,
    body: `${from} to ${to} on ${CHAIN_NAME[ev.chain] ?? ev.chain}`,
    href: "#/whales/wallets",
  });
}

/** A followed trader opened, added to, cut, closed or flipped a position (always shown: you chose to follow them). */
export function onTraderMove(m: TraderMove) {
  if (!settings.enabled || !settings.traders) return;
  const growing = m.kind === "OPEN" || m.kind === "ADD" || m.kind === "FLIP";
  const kind: Toast["kind"] = !growing ? "info" : m.side === "LONG" ? "buy" : "sell";
  const at = m.entry ? `, entry ${price(m.entry)}` : "";
  const lev = m.lev ? `, ${m.lev}x` : "";
  push({
    kind,
    title: `${traderName(m).toUpperCase()}: ${m.kind} ${m.side} ${m.coin}`,
    body: `${moveLine(m)}${m.kind === "CLOSE" ? "" : `${at}${lev}`}. Open their card to copy it.`,
    href: `#/whales/traders/${m.addr}`,
  });
}
