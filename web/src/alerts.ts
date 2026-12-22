import { useSyncExternalStore } from "react";
import type { BigOrderEvent, PositionEvent, WalletMove, WhaleEvent } from "./types";
import { moveLine, traderName, type TraderMove } from "./topTraders";
import { price, qty, usd } from "./format";
import { isStarred } from "./watchlist";
import { haptic } from "./native";

/** In-browser alerts: toast + sound (+ optional desktop notification) for big trades and big orders. */

export interface AlertSettings {
  enabled: boolean;
  sound: boolean; // market pop-ups (whales, big orders)
  ruleSound: boolean; // your own alerts
  volume: "soft" | "loud" | "max";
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
  own?: boolean; // the visitor asked for this one: bigger, louder and longer on screen
}

const KEY = "fr.alerts.v1";
const DEFAULTS: AlertSettings = {
  enabled: true,
  sound: false,
  ruleSound: true,
  volume: "loud",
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
  if (p.sound || p.volume) ring("info", false); // also unlocks audio after a click
  if (p.ruleSound) ring("buy", true);
  if (p.desktop && "Notification" in window && Notification.permission === "default") Notification.requestPermission();
  emit();
}

export function dismiss(id: number) {
  toasts = toasts.filter((t) => t.id !== id);
  emit();
}

// ---------- sound (generated, no files needed) ----------
let ctx: AudioContext | null = null, out: AudioNode | null = null;
const LEVEL: Record<AlertSettings["volume"], number> = { soft: 0.25, loud: 0.7, max: 1.4 };

/** Which notes to play: [start s, frequency, length s]. Up = buy, down = sell; a visitor's own alert rings three times. */
export function tune(kind: Toast["kind"], own: boolean): [number, number, number][] {
  const step = kind === "buy" ? [659, 880, 1175] : kind === "sell" ? [784, 587, 392] : [880, 880, 1047];
  const once = step.map((f, i): [number, number, number] => [i * 0.13, f, i === 2 ? 0.42 : 0.2]);
  return own ? [0, 0.75, 1.5].flatMap((at) => once.map(([t, f, l]): [number, number, number] => [t + at, f, l])) : once;
}

function ring(kind: Toast["kind"], own: boolean) {
  try {
    ctx = ctx ?? new AudioContext();
    if (ctx.state === "suspended") void ctx.resume();
    if (!out) { // the compressor keeps a loud ring clean instead of crackling
      const c = ctx.createDynamicsCompressor();
      c.threshold.value = -14; c.ratio.value = 8;
      c.connect(ctx.destination);
      out = c;
    }
    const level = LEVEL[settings.volume] ?? LEVEL.loud;
    for (const [at, f, len] of tune(kind, own)) {
      // a bell: the note, plus higher tones that fade sooner and carry well on small phone speakers
      for (const [mul, part, fade] of [[1, 1, 1], [2, 0.45, 0.7], [3, 0.22, 0.45]]) {
        const o = ctx.createOscillator(), g = ctx.createGain(), t = ctx.currentTime + 0.02 + at;
        o.type = mul === 1 ? "triangle" : "sine";
        o.frequency.value = f * mul;
        g.gain.setValueAtTime(0.0001, t);
        g.gain.exponentialRampToValueAtTime(level * part, t + 0.012);
        g.gain.exponentialRampToValueAtTime(0.0001, t + len * fade);
        o.connect(g).connect(out);
        o.start(t);
        o.stop(t + len * fade + 0.02);
      }
    }
  } catch {
    /* audio not available */
  }
}
/** The "Test the sound" button (a click also allows sound in the browser). */
export const testSound = () => ring("buy", true);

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
  toasts = [toast, ...toasts].sort((x, y) => Number(!!y.own) - Number(!!x.own) || y.id - x.id).slice(0, 4); // your own alerts stay on top
  emit();
  setTimeout(() => dismiss(toast.id), t.own ? 20_000 : 9_000);
  haptic(t.kind); // a tap you can feel in the Android app
  if (t.own ? settings.ruleSound : settings.sound && Date.now() - lastSoundAt > 400) {
    lastSoundAt = Date.now() + (t.own ? 2000 : 0); // market sounds wait until your own alert has finished ringing
    ring(t.kind, !!t.own);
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
  push({ ...t, own: true });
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
