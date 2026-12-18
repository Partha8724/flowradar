import { useSyncExternalStore } from "react";
import type { BigOrderEvent, PositionEvent, FocusInitMsg, FocusMsg, FlowMsg, FlowTrade, Market, MetalsMsg, ScannerRow, TodayRow, WhaleEvent, WindowKey, WalletMove } from "./types";
import { onBigOrder, onPosition, onWhale, onWalletMove } from "./alerts";
import { apiPost, getLicense, getToken, setToken } from "./api";

type Status = "connecting" | "live" | "offline";

export interface Access { tier: "owner" | "pro" | "lite" | "trial" | "free"; features: string[]; exp: number; id: string }

interface State {
  status: Status;
  auth: "checking" | "needed" | "ok";
  markets: Market[];
  scanner: { market: Market; window: WindowKey; rows: ScannerRow[]; ts: number } | null;
  whales: WhaleEvent[];
  metals: MetalsMsg | null;
  today: { market: Market; rows: TodayRow[]; ts: number } | null;
  bigorders: BigOrderEvent[];
  positions: PositionEvent[];
  chain: WalletMove[];
  problem: string | null;
  problemSoft: boolean;
  access: Access;
  scannerLocked: number;
  todayLocked: number;
  lastMessageAt: number;
  /** "socket" = normal live connection; "backup" = the network blocks live sockets, data comes by polling every 2s */
  via: "socket" | "backup";
  /** the first answer from the server is taking long: a free server is probably waking up */
  waking: boolean;
  /** true once the server told us this visitor's plan (until then `access` is only a placeholder) */
  accessKnown: boolean;
  /** true once data has arrived at least once: before that a lost connection reads "Connecting", after it "Reconnecting" */
  everLive: boolean;
  /** live big-money flow (real whale trades per coin), while a page watches it */
  flow: FlowMsg | null;
  /** when (this browser's clock) the last flow message arrived */
  flowAt: number;
}

type FocusListener = (m: FocusMsg | FocusInitMsg) => void;
type FlowListener = (trades: FlowTrade[]) => void;

/**
 * Where the FlowRadar server is. Same host by default (server serves the web app).
 * When the web app is hosted separately (e.g. Vercel), set VITE_SERVER_URL=https://api.yourdomain.com
 */
function serverWsUrl(): string {
  const configured = (import.meta.env.VITE_SERVER_URL as string | undefined)?.trim();
  const t = getToken();
  const lic = getLicense();
  const parts = [t ? `token=${encodeURIComponent(t)}` : "", lic ? `lic=${encodeURIComponent(lic)}` : ""].filter(Boolean);
  const q = parts.length ? "?" + parts.join("&") : "";
  if (configured) return configured.replace(/^http/, "ws").replace(/\/$/, "") + "/ws" + q;
  const proto = location.protocol === "https:" ? "wss" : "ws";
  return `${proto}://${location.host}/ws${q}`;
}

/** Full URL for a REST call to the FlowRadar server. */
export function apiUrl(path: string): string {
  const configured = (import.meta.env.VITE_SERVER_URL as string | undefined)?.trim();
  return configured ? configured.replace(/\/$/, "") + path : path;
}

/** One WebSocket to the FlowRadar server, shared by the whole app. */
class LiveStore {
  state: State = { status: "connecting", auth: "checking", markets: [], scanner: null, whales: [], metals: null, today: null, bigorders: [], positions: [], chain: [], problem: null, problemSoft: false, lastMessageAt: 0,
    access: { tier: "pro", features: ["data", "alerts", "forex", "positions", "signals"], exp: 0, id: "" }, scannerLocked: 0, todayLocked: 0, via: "socket", accessKnown: false, waking: false, everLive: false, flow: null, flowAt: 0 };
  private ws: WebSocket | null = null;
  private listeners = new Set<() => void>();
  private focusListeners = new Set<FocusListener>();
  private flowListeners = new Set<FlowListener>();
  private wanted: { scanner?: [Market, WindowKey] | null; focus?: [Market, string] | null; metals?: boolean; today?: Market | null; flow?: number } = {};
  /** newest whale trade (ms) already handed to the flow animation */
  private flowSince = 0;
  private retry = 1000;
  /** 1, 2, 4, 8 … 30 s, each with ±30% random jitter so many browsers don't reconnect in the same second */
  private nextDelay(): number {
    const d = this.retry * (0.7 + Math.random() * 0.6);
    this.retry = Math.min(this.retry * 2, 30000);
    return Math.round(d);
  }
  private watchdog: number | undefined;
  // backup mode (polling) for networks/browsers that block WebSockets
  private polling = false;
  private pollTimer: number | undefined;
  private pollN = 0;
  private wsFails = 0;
  private focusInit = true;
  private ft = 0;
  private fs = 0;

  private timer: number | undefined;

  constructor() {
    // a new license (trial / payment / restore): tell the server, it unlocks data on this same connection
    window.addEventListener("fr-license", () => {
      if (this.ws && this.ws.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify({ op: "license", token: getLicense() }));
      this.resubscribe();
    });
    window.addEventListener("fr-logout", () => {
      // re-check with the server: in public mode visitors can keep viewing without a login
      const old = this.ws;
      this.ws = null;
      old?.close();
      this.connect();
    });
  }

  /** Log in with the APP_PASSWORD; returns an error message or null. */
  async login(password: string, code = ""): Promise<string | null> {
    try {
      const r = await fetch(apiUrl("/api/login"), { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ password, code }) });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) return j.error || "Login failed";
      setToken(j.token);
      this.set({ auth: "ok" });
      window.dispatchEvent(new Event("fr-login"));
      this.connect();
      return null;
    } catch {
      return "Can't reach the FlowRadar server.";
    }
  }

  logout() {
    setToken("");
    window.dispatchEvent(new Event("fr-logout"));
  }

  async connect() {
    window.clearTimeout(this.timer);
    if (this.ws && this.ws.readyState <= WebSocket.OPEN) return;
    try {
      const headers: Record<string, string> = {};
      const t = getToken();
      if (t) headers.Authorization = `Bearer ${t}`;
      const slow = window.setTimeout(() => this.set({ waking: true }), 3000);
      const r = await fetch(apiUrl("/api/auth"), { headers }).finally(() => window.clearTimeout(slow));
      if (this.state.waking) this.set({ waking: false });
      const a = await r.json();
      if (a.required && !a.ok) {
        setToken("");
        this.set({ auth: "needed", status: "offline" });
        return;
      }
      this.set({ auth: "ok" });
    } catch {
      this.set({ status: "offline" });
      this.timer = window.setTimeout(() => this.connect(), this.nextDelay());
      return;
    }
    let ws: WebSocket;
    try {
      ws = new WebSocket(serverWsUrl());
    } catch {
      this.startPolling();
      return;
    }
    this.ws = ws;
    if (!this.polling) this.set({ status: "connecting" });
    let opened = false;
    // no live socket after 8 seconds: switch to the backup connection so the page still fills with data
    const guard = window.setTimeout(() => {
      if (!opened && this.ws === ws) this.startPolling();
    }, 8000);
    window.clearInterval(this.watchdog);
    this.watchdog = window.setInterval(() => {
      // the server pushes data every second; silence for 45 s means a dead connection the browser didn't notice
      if (this.ws === ws && ws.readyState === WebSocket.OPEN && this.state.lastMessageAt && Date.now() - this.state.lastMessageAt > 45000) {
        ws.close();
      }
    }, 15000);
    ws.onopen = () => {
      opened = true;
      window.clearTimeout(guard);
      this.retry = 1000;
      this.wsFails = 0;
      this.stopPolling();
      this.set({ status: "live", via: "socket" });
      this.resubscribe();
    };
    ws.onclose = () => {
      window.clearTimeout(guard);
      if (this.ws !== ws) return; // an older connection we replaced on purpose
      this.ws = null;
      if (!opened && ++this.wsFails >= 2) this.startPolling();
      if (this.polling) {
        // keep data flowing by polling; try the live socket again now and then
        this.timer = window.setTimeout(() => this.connect(), 60000);
        return;
      }
      this.set({ status: "offline" });
      if (this.state.auth === "needed") return;
      this.timer = window.setTimeout(() => this.connect(), this.nextDelay());
    };
    ws.onmessage = (ev) => this.onMessage(JSON.parse(ev.data));
  }

  private onMessage(m: any) {
    const now = Date.now();
    switch (m.type) {
      case "access":
        this.set({ access: { tier: m.tier, features: m.features, exp: m.exp, id: m.id }, accessKnown: true, lastMessageAt: now });
        break;
      case "hello":
        this.set({ markets: m.markets, problem: m.problem ?? null, problemSoft: !!m.soft, lastMessageAt: now });
        break;
      case "problem":
        this.set({ problem: m.problem ?? null, problemSoft: !!m.soft, ...(m.markets ? { markets: m.markets } : {}), lastMessageAt: now });
        break;
      case "markets":
        this.set({ markets: m.markets, lastMessageAt: now });
        break;
      case "scanner":
        this.set({ scanner: { market: m.market, window: m.window, rows: m.rows, ts: m.ts }, scannerLocked: m.locked ?? 0, lastMessageAt: now });
        break;
      case "whales":
        this.set({ whales: (m.items as WhaleEvent[]).slice().reverse(), lastMessageAt: now });
        break;
      case "whale": {
        const { type: _t, ...ev } = m;
        void _t;
        this.set({ whales: [ev as WhaleEvent, ...this.state.whales].slice(0, 500), lastMessageAt: now });
        onWhale(ev as WhaleEvent);
        break;
      }
      case "bigorders":
        this.set({ bigorders: (m.items as BigOrderEvent[]).slice().reverse(), lastMessageAt: now });
        break;
      case "bigorder": {
        const { type: _t, ...ev } = m;
        void _t;
        this.set({ bigorders: [ev as BigOrderEvent, ...this.state.bigorders].slice(0, 300), lastMessageAt: now });
        onBigOrder(ev as BigOrderEvent);
        break;
      }
      case "chain": {
        const { type: _t, ...ev } = m;
        void _t;
        const mv = ev as WalletMove;
        if (this.state.chain.some((x) => x.id === mv.id)) break;
        this.set({ chain: [mv, ...this.state.chain].slice(0, 300), lastMessageAt: now });
        onWalletMove(mv);
        break;
      }
      case "positions":
        this.set({ positions: (m.items as PositionEvent[]).slice().reverse(), lastMessageAt: now });
        break;
      case "position": {
        const { type: _t, ...ev } = m;
        void _t;
        this.set({ positions: [ev as PositionEvent, ...this.state.positions].slice(0, 300), lastMessageAt: now });
        onPosition(ev as PositionEvent);
        break;
      }
      case "today":
        this.set({ today: { market: m.market, rows: m.rows, ts: m.ts }, todayLocked: m.locked ?? 0, lastMessageAt: now });
        break;
      case "metals": {
        const { type: _t, ...rest } = m;
        void _t;
        this.set({ metals: rest as MetalsMsg, lastMessageAt: now });
        break;
      }
      case "flow": {
        const { type: _t, ...rest } = m;
        void _t;
        const f = rest as FlowMsg;
        // the first message brings trades of the last minutes: they show in the totals, only newer ones are animated
        const fresh = this.flowSince ? f.trades.filter((t) => t.t > this.flowSince) : [];
        if (f.trades.length) this.flowSince = Math.max(this.flowSince, ...f.trades.map((t) => t.t));
        else if (!this.flowSince) this.flowSince = f.ts;
        this.set({ flow: f, flowAt: now, lastMessageAt: now });
        if (fresh.length) this.flowListeners.forEach((l) => l(fresh));
        break;
      }
      case "focus":
      case "focus_init":
        this.state.lastMessageAt = now;
        this.focusListeners.forEach((l) => l(m));
        break;
    }
  }

  private startPolling() {
    if (this.polling) return;
    this.polling = true;
    this.focusInit = true;
    this.pollN = 0;
    this.set({ via: "backup" });
    this.pollLoop();
  }

  private stopPolling() {
    this.polling = false;
    window.clearTimeout(this.pollTimer);
  }

  private async pollLoop() {
    if (!this.polling) return;
    const w = this.wanted;
    const first = this.pollN === 0;
    try {
      const r = await apiPost<{ messages: any[]; ft: number; fs: number }>("/api/poll", {
        hello: first || this.pollN % 15 === 0,
        scanner: w.scanner ?? null, today: w.today ?? null, metals: !!w.metals,
        events: first || this.pollN % 3 === 0,
        focus: w.focus ?? null, focus_init: this.focusInit, ft: this.ft, fs: this.fs,
        flow: !!w.flow, flow_since: this.flowSince,
      });
      if (!this.polling) return;
      this.pollN++;
      if (w.focus) {
        this.focusInit = false;
        this.ft = r.ft;
        this.fs = r.fs;
      }
      for (const m of r.messages) this.onMessage(m);
      if (this.state.status !== "live") this.set({ status: "live" });
    } catch {
      if (this.polling) this.set({ status: "offline" });
    }
    const hidden = typeof document !== "undefined" && document.visibilityState !== "visible";
    this.pollTimer = window.setTimeout(() => this.pollLoop(), hidden ? 10000 : 2000);
  }

  /** Retry button: drop the current connection and start fresh. */
  reconnect() {
    this.retry = 1000;
    window.clearTimeout(this.timer);
    if (this.polling) this.pollSoon();
    const old = this.ws;
    this.ws = null;
    old?.close();
    this.connect();
  }

  /** Ask for fresh data now (after the page changes what it watches). */
  private pollSoon() {
    if (!this.polling) return;
    window.clearTimeout(this.pollTimer);
    this.pollTimer = window.setTimeout(() => this.pollLoop(), 50);
  }

  private send(obj: unknown) {
    if (this.polling && !(this.ws && this.ws.readyState === WebSocket.OPEN)) {
      this.pollSoon();
      return;
    }
    if (this.ws && this.ws.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify(obj));
  }

  resubscribe() {
    const w = this.wanted;
    if (w.scanner) this.send({ op: "scanner", market: w.scanner[0], window: w.scanner[1] });
    if (w.focus) this.send({ op: "focus", market: w.focus[0], symbol: w.focus[1] });
    if (w.metals) this.send({ op: "metals", on: true });
    if (w.today) this.send({ op: "today", market: w.today });
    if (w.flow) this.send({ op: "flow", on: true });
  }

  /** A page starts (true) or stops (false) watching the live big-money flow. Counted, so two widgets can share it. */
  watchFlow(on: boolean) {
    const n = Math.max(0, (this.wanted.flow ?? 0) + (on ? 1 : -1));
    const was = this.wanted.flow ?? 0;
    this.wanted.flow = n;
    if (n > 0 && was === 0) this.send({ op: "flow", on: true });
    if (n === 0 && was > 0) {
      this.send({ op: "flow", on: false });
      this.flowSince = 0;
      this.set({ flow: null, flowAt: 0 });
    }
  }

  /** New real whale trades for the animation, as they arrive. */
  onFlowTrades(l: FlowListener) {
    this.flowListeners.add(l);
    return () => {
      this.flowListeners.delete(l);
    };
  }

  watchScanner(market: Market | null, window: WindowKey = "5m") {
    this.wanted.scanner = market ? [market, window] : null;
    this.send({ op: "scanner", market, window });
  }

  watchFocus(market: Market | null, symbol?: string) {
    this.wanted.focus = market && symbol ? [market, symbol] : null;
    this.focusInit = true;
    this.ft = 0;
    this.fs = 0;
    this.send({ op: "focus", market, symbol: symbol ?? null });
  }

  watchToday(market: Market | null) {
    this.wanted.today = market;
    this.send({ op: "today", market });
  }

  watchMetals(on: boolean) {
    this.wanted.metals = on;
    this.send({ op: "metals", on });
  }

  onFocus(l: FocusListener) {
    this.focusListeners.add(l);
    return () => {
      this.focusListeners.delete(l);
    };
  }

  private queued = false;
  private lastFlush = 0;
  private set(p: Partial<State>) {
    if (p.status === "live" && !this.state.everLive) p = { ...p, everLive: true };
    this.state = { ...this.state, ...p };
    // live data arrives many times a second: repaint at most 4 times a second, on an animation frame,
    // and not at all while the tab is hidden (it catches up the moment you come back)
    if (this.queued) return;
    this.queued = true;
    const flush = () => {
      this.queued = false;
      this.lastFlush = performance.now();
      this.listeners.forEach((l) => l());
    };
    const hidden = typeof document !== "undefined" && document.visibilityState === "hidden";
    if (hidden) {
      const onShow = () => {
        if (document.visibilityState !== "visible") return;
        document.removeEventListener("visibilitychange", onShow);
        requestAnimationFrame(flush);
      };
      document.addEventListener("visibilitychange", onShow);
      return;
    }
    const wait = Math.max(0, 250 - (performance.now() - this.lastFlush));
    // status / login changes should feel instant; data ticks wait for the next 250 ms slot
    const urgent = "status" in p || "auth" in p || "access" in p;
    if (urgent || wait === 0) requestAnimationFrame(flush);
    else setTimeout(() => requestAnimationFrame(flush), wait);
  }

  subscribe = (l: () => void) => {
    this.listeners.add(l);
    return () => {
      this.listeners.delete(l);
    };
  };
}

export const live = new LiveStore();

export function useLive<T>(select: (s: State) => T): T {
  return useSyncExternalStore(live.subscribe, () => select(live.state));
}
