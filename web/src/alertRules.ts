import { useSyncExternalStore } from "react";
import { apiGet } from "./api";
import { notify } from "./alerts";
import { pct, price, usd } from "./format";

/**
 * Alert rules the visitor sets (price, % move, whale trade, liquidation, heavy order flow), saved in this browser.
 * While FlowRadar is open (a tab or the app), the engine asks /api/alerts/feed every few seconds for only the coins
 * that have a rule, and fires a toast (+ sound / notification, as set under Alerts) when a rule is met.
 * Plan limits: Free 1 rule on the free coins (BTC, ETH), Lite 5, Pro and the trial 20.
 */

export type RuleKind = "above" | "below" | "move" | "whale" | "liq" | "flow";
/** up = price up / big buy / shorts liquidated / heavy buying; down = the opposite */
export type Dir = "any" | "up" | "down";

export interface AlertRule {
  confirm?: {spike?:number;share?:number;whales?:number};
  pressure?: "buy"|"sell";
  id: string;
  kind: RuleKind;
  symbol: string; // BTCUSDT
  value: number; // price, % or USD, by kind (not used by "flow")
  dir: Dir;
  repeat: boolean; // stays on after it fires
  on: boolean;
  created: number;
  fired?: number;
  touched?: number; // when the person last changed it (so an old "on" never undoes a fired alert)
}

export interface FiredAlert { id: number; rule: string; time: number; title: string; body: string; kind: "buy" | "sell" | "info"; href: string }

export interface FeedCoin {
  confirm?: {spike:number;buy:number;whales:number};
  price: number | null;
  signal: string | null;
  market: string | null;
  whales: { time: number; side: string; usd: number; price: number; market: string }[];
  liqs: { time: number; side: "LONG" | "SHORT"; usd: number; price: number; venue: string }[];
}
export interface Feed { coins: Record<string, FeedCoin>; now: number; locked?: string[] }

/** What the engine remembers between checks (last price, price history, last signal per coin). */
export interface EngineState { last: Record<string, number>; hist: Record<string, [number, number][]>; sig: Record<string, string> }

export const MOVE_WINDOW_MS = 15 * 60_000;
const COOLDOWN_MS = 15 * 60_000; // move / flow rules that repeat: at most once every 15 minutes
export const FREE_COINS_DEFAULT = ["BTCUSDT", "ETHUSDT"];

export const KIND_LABEL: Record<RuleKind, string> = {
  above: "Price goes above",
  below: "Price goes below",
  move: "Price moves by % in 15 min",
  whale: "Whale trade of at least",
  liq: "Liquidation of at least",
  flow: "Heavy buying or selling (5-min order flow)",
};

export const DIR_LABEL: Record<RuleKind, Record<Dir, string>> = {
  above: { any: "", up: "", down: "" },
  below: { any: "", up: "", down: "" },
  move: { any: "Up or down", up: "Up", down: "Down" },
  whale: { any: "Buy or sell", up: "Buy", down: "Sell" },
  liq: { any: "Longs or shorts", up: "Shorts liquidated", down: "Longs liquidated" },
  flow: { any: "Buying or selling", up: "Heavy buying", down: "Heavy selling" },
};

/** How many rules a plan can keep on. */
export function ruleLimit(tier: string | undefined | null): number {
  if (tier === "lite") return 5;
  if (tier === "pro" || tier === "trial" || tier === "owner") return 20;
  return 1;
}

export const base = (s: string) => s.replace(/USDT$/, "");

export function normSymbol(raw: string): string | null {
  let s = raw.trim().toUpperCase().replace(/[^A-Z0-9]/g, "");
  if (!s) return null;
  if (!s.endsWith("USDT")) s += "USDT";
  return /^[A-Z0-9]{2,15}USDT$/.test(s) ? s : null;
}

/** Why a new rule can't be added (null = it can). */
export function cannotAdd(rules: AlertRule[], tier: string, symbol: string | null, freeCoins: string[], paid: boolean): string | null {
  if (!symbol) return "Type a coin, for example BTC.";
  const limit = ruleLimit(tier);
  if (rules.filter((r) => r.on).length >= limit) {
    return limit === 1 ? "The free plan has 1 alert. Turn it off or delete it, or get Lite (5 alerts) or Pro (20)."
      : `Your plan has ${limit} alerts and they are all on. Turn one off or delete it${limit < 20 ? ", or get Pro (20)" : ""}.`;
  }
  if (!paid && !freeCoins.includes(symbol)) return `On the free plan alerts work for ${freeCoins.map(base).join(" and ")}. Every coin is in Lite and Pro.`;
  return null;
}

/** The rules that really run: on, on a coin this plan can use, and within the plan's limit (oldest first). */
export function runnable(rules: AlertRule[], tier: string, freeCoins: string[], paid: boolean): AlertRule[] {
  return rules.filter((r) => r.on && (paid || freeCoins.includes(r.symbol))).sort((a, b) => a.created - b.created).slice(0, ruleLimit(tier));
}

export function confirmed(r:AlertRule, coin:FeedCoin) {
  const f=r.confirm, c=coin.confirm;
  if (!f) return true;
  return !!c && c.spike >= (f.spike??0) && c.whales >= (f.whales??0)
    && (r.pressure==="sell"?100-c.buy:c.buy) >= (f.share??0);
}

export function describe(r: AlertRule): string {
  const f=r.confirm;
  return [triggerName(r), f?.spike && "5m volume ≥ "+f.spike+"×", f?.share && "5m "+(r.pressure||"buy")+" share ≥ "+f.share+"%",
    f?.whales && "5m large trades ≥ "+usd(f.whales)].filter(Boolean).join(" + ");
}

function triggerName(r: AlertRule): string {
  const c = base(r.symbol);
  switch (r.kind) {
    case "above": return `${c} goes above ${price(r.value)}`;
    case "below": return `${c} goes below ${price(r.value)}`;
    case "move": return `${c} moves ${r.dir === "up" ? "up" : r.dir === "down" ? "down" : "up or down"} ${r.value}% within 15 min`;
    case "whale": return `${c} whale ${r.dir === "up" ? "buy" : r.dir === "down" ? "sell" : "trade"} of ${usd(r.value)} or more`;
    case "liq": return `${c} ${r.dir === "up" ? "shorts" : r.dir === "down" ? "longs" : "longs or shorts"} liquidated, ${usd(r.value)} or more`;
    case "flow": return `${c} ${r.dir === "up" ? "heavy buying" : r.dir === "down" ? "heavy selling" : "heavy buying or selling"} (5 min)`;
  }
}

const dirOk = (d: Dir, up: boolean) => d === "any" || (d === "up") === up;

/**
 * Check every rule against one feed answer. Pure: returns the alerts to show, the updated rules and engine state.
 * Price rules need a cross (the price was on the other side at the last check), so a rule never fires on the
 * first look and an alert set "above" a price that is already above waits for the next cross.
 */
export function evaluate(rules: AlertRule[], feed: Feed, prev: EngineState, now: number): { fired: Omit<FiredAlert, "id">[]; rules: AlertRule[]; state: EngineState } {
  const state: EngineState = { last: { ...prev.last }, hist: { ...prev.hist }, sig: { ...prev.sig } };
  const fired: Omit<FiredAlert, "id">[] = [];
  const out = rules.map((r) => ({ ...r }));
  for (const r of out) {
    if (!r.on) continue;
    const c = feed.coins[r.symbol];
    if (!c) continue;
    const p = c.price;
    const href = `#/coin/${c.market ?? "futures"}/${r.symbol}`;
    const coin = base(r.symbol);
    let hit: Omit<FiredAlert, "id"> | null = null;
    if ((r.kind === "above" || r.kind === "below") && p) {
      const before = prev.last[r.symbol];
      if (before !== undefined) {
        if (r.kind === "above" && before < r.value && p >= r.value) hit = { rule: r.id, time: now, kind: "buy", href, title: `${coin} ABOVE ${price(r.value)}`, body: `Price ${price(p)}, crossed up through your level.` };
        if (r.kind === "below" && before > r.value && p <= r.value) hit = { rule: r.id, time: now, kind: "sell", href, title: `${coin} BELOW ${price(r.value)}`, body: `Price ${price(p)}, crossed down through your level.` };
      }
    } else if (r.kind === "move" && p) {
      const h = (prev.hist[r.symbol] ?? []).filter(([t]) => now - t <= MOVE_WINDOW_MS);
      const old = h[0]?.[1];
      if (old && (!r.fired || now - r.fired >= COOLDOWN_MS) && (!r.fired || h[0][0] >= r.fired)) {
        const ch = (p / old - 1) * 100;
        if (Math.abs(ch) >= r.value && dirOk(r.dir, ch > 0)) {
          const mins = Math.max(1, Math.round((now - h[0][0]) / 60_000));
          hit = { rule: r.id, time: now, kind: ch > 0 ? "buy" : "sell", href, title: `${coin} ${ch > 0 ? "UP" : "DOWN"} ${pct(ch)} IN ${mins} MIN`, body: `From ${price(old)} to ${price(p)}.` };
        }
      }
    } else if (r.kind === "whale") {
      const since = r.fired ?? r.created;
      const w = c.whales.filter((x) => x.time > since && x.usd >= r.value && dirOk(r.dir, x.side === "BUY")).sort((a, b) => b.usd - a.usd)[0];
      if (w) hit = { rule: r.id, time: now, kind: w.side === "BUY" ? "buy" : "sell", href, title: `WHALE ${w.side} ${coin} ${usd(w.usd)}`, body: `At ${price(w.price)} on ${w.market === "spot" ? "spot" : "futures"}.` };
    } else if (r.kind === "liq") {
      const since = r.fired ?? r.created;
      const l = c.liqs.filter((x) => x.time > since && x.usd >= r.value && dirOk(r.dir, x.side === "SHORT")).sort((a, b) => b.usd - a.usd)[0];
      if (l) hit = { rule: r.id, time: now, kind: l.side === "SHORT" ? "buy" : "sell", href, title: `${l.side} LIQUIDATED ${coin} ${usd(l.usd)}`, body: `At ${price(l.price)} on ${l.venue}. A ${l.side.toLowerCase()} position was force-closed.` };
    } else if (r.kind === "flow" && c.signal) {
      const before = prev.sig[r.symbol];
      const heavy = c.signal === "HEAVY_BUY" || c.signal === "HEAVY_SELL";
      if (before !== undefined && heavy && before !== c.signal && dirOk(r.dir, c.signal === "HEAVY_BUY") && (!r.fired || now - r.fired >= COOLDOWN_MS)) {
        const buy = c.signal === "HEAVY_BUY";
        hit = { rule: r.id, time: now, kind: buy ? "buy" : "sell", href, title: `HEAVY ${buy ? "BUYING" : "SELLING"} ${coin}`, body: `The last 5 minutes of trades lean strongly to ${buy ? "buyers" : "sellers"}${p ? `, price ${price(p)}` : ""}. Order flow shows what traders did, not what comes next.` };
      }
    }
    if (hit && confirmed(r,c)) {
      if (r.confirm) hit.body += " · 5m filters matched ("+c.market+")";
      fired.push(hit);
      r.fired = now;
      if (!r.repeat) r.on = false;
    }
  }
  for (const [sym, c] of Object.entries(feed.coins)) {
    if (c.price) {
      state.last[sym] = c.price;
      state.hist[sym] = [...(state.hist[sym] ?? []).filter(([t]) => now - t <= MOVE_WINDOW_MS), [now, c.price]];
    }
    if (c.signal) state.sig[sym] = c.signal;
  }
  return { fired, rules: out, state };
}

// ---------- the saved rules, the history and the engine ----------
const RULES_KEY = "fr.alertRules.v1";
const LOG_KEY = "fr.alertLog.v1";

function load<T>(k: string, d: T): T {
  try {
    const v = JSON.parse(localStorage.getItem(k) || "null");
    return v ?? d;
  } catch {
    return d;
  }
}
function save(k: string, v: unknown) {
  try {
    localStorage.setItem(k, JSON.stringify(v));
  } catch {
    /* ignore */
  }
}

interface Store { rules: AlertRule[]; log: FiredAlert[]; feed: Feed | null; error: string | null }
let store: Store = { rules: load<AlertRule[]>(RULES_KEY, []), log: load<FiredAlert[]>(LOG_KEY, []), feed: null, error: null };
const subs = new Set<() => void>();
const set = (p: Partial<Store>) => {
  store = { ...store, ...p };
  if (p.rules) save(RULES_KEY, store.rules);
  if (p.log) save(LOG_KEY, store.log);
  subs.forEach((f) => f());
};
const subscribe = (f: () => void) => {
  subs.add(f);
  return () => {
    subs.delete(f);
  };
};
export function useAlertRules(): Store {
  return useSyncExternalStore(subscribe, () => store);
}

let edited: () => void = () => undefined;
/** telegram.ts listens here, to send the person's own changes to the server. */
export function onRulesEdited(f: () => void) {
  edited = f;
}
export const currentRules = () => store.rules;
/** Take over the list the server keeps for this account (Telegram connected). */
export function adoptRules(rules: AlertRule[]) {
  if (JSON.stringify(rules) !== JSON.stringify(store.rules)) set({ rules });
}

export function addRule(r: Omit<AlertRule, "id" | "created" | "on">): AlertRule {
  const rule: AlertRule = { ...r, id: Math.random().toString(36).slice(2, 10), created: Date.now(), on: true };
  set({ rules: [...store.rules, rule] });
  edited();
  kick();
  return rule;
}
export function updateRule(id: string, p: Partial<AlertRule>) {
  set({ rules: store.rules.map((r) => (r.id === id ? { ...r, ...p, touched: Date.now() } : r)) });
  edited();
  kick();
}
export function deleteRule(id: string) {
  set({ rules: store.rules.filter((r) => r.id !== id) });
  edited();
}
/** Tests only: forget every rule, fired alert and engine memory. */
export function _resetRules() {
  engine = { last: {}, hist: {}, sig: {} };
  since = 0;
  set({ rules: [], log: [], feed: null, error: null });
}
export function clearLog() {
  set({ log: [] });
}

let plan = { tier: "free", freeCoins: FREE_COINS_DEFAULT, paid: false };
/** The app tells the engine the visitor's plan whenever it changes. */
export function setAlertPlan(tier: string, freeCoins: string[] | undefined, paid: boolean) {
  plan = { tier, freeCoins: freeCoins?.length ? freeCoins : FREE_COINS_DEFAULT, paid };
}
export function currentPlan() {
  return plan;
}

let engine: EngineState = { last: {}, hist: {}, sig: {} };
let since = 0;
let busy = false;
let timer: number | undefined;
let nextLogId = Date.now();

async function tick() {
  if (busy) return;
  const run = runnable(store.rules, plan.tier, plan.freeCoins, plan.paid);
  if (!run.length) return;
  busy = true;
  try {
    const syms = [...new Set(run.map((r) => r.symbol))].join(",");
    const feed = await apiGet<Feed>(`/api/alerts/feed?symbols=${encodeURIComponent(syms)}&since=${since}`);
    since = feed.now;
    const runIds = new Set(run.map((r) => r.id));
    const res = evaluate(store.rules.filter((r) => runIds.has(r.id)), feed, engine, feed.now);
    engine = res.state;
    const changed = new Map(res.rules.map((r) => [r.id, r]));
    const patch: Partial<Store> = { feed, error: null };
    if (res.fired.length) {
      patch.rules = store.rules.map((r) => changed.get(r.id) ?? r);
      const items = res.fired.map((f) => ({ ...f, id: nextLogId++ }));
      patch.log = [...items.reverse(), ...store.log].slice(0, 50);
      for (const f of res.fired) notify({ kind: f.kind, title: f.title, body: f.body, href: f.href });
    }
    set(patch);
  } catch (e) {
    set({ error: "Alerts can't reach the server right now. They keep trying." });
    void e;
  } finally {
    busy = false;
  }
}

function kick() {
  window.setTimeout(tick, 50);
}

/** Starts checking (every 5 s; browsers slow hidden tabs down to about once a minute). Returns a stop function. */
export function startAlertEngine(): () => void {
  if (timer !== undefined) return () => undefined;
  tick();
  timer = window.setInterval(tick, 5000);
  return () => {
    window.clearInterval(timer);
    timer = undefined;
  };
}
