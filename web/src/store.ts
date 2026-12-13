import { useSyncExternalStore } from "react";
import type { FocusInitMsg, FocusMsg, Market, MetalsMsg, ScannerRow, WhaleEvent, WindowKey } from "./types";

type Status = "connecting" | "live" | "offline";

interface State {
  status: Status;
  markets: Market[];
  scanner: { market: Market; window: WindowKey; rows: ScannerRow[]; ts: number } | null;
  whales: WhaleEvent[];
  metals: MetalsMsg | null;
  lastMessageAt: number;
}

type FocusListener = (m: FocusMsg | FocusInitMsg) => void;

/**
 * Where the FlowRadar server is. Same host by default (server serves the web app).
 * When the web app is hosted separately (e.g. Vercel), set VITE_SERVER_URL=https://api.yourdomain.com
 */
function serverWsUrl(): string {
  const configured = (import.meta.env.VITE_SERVER_URL as string | undefined)?.trim();
  if (configured) return configured.replace(/^http/, "ws").replace(/\/$/, "") + "/ws";
  const proto = location.protocol === "https:" ? "wss" : "ws";
  return `${proto}://${location.host}/ws`;
}

/** One WebSocket to the FlowRadar server, shared by the whole app. */
class LiveStore {
  state: State = { status: "connecting", markets: [], scanner: null, whales: [], metals: null, lastMessageAt: 0 };
  private ws: WebSocket | null = null;
  private listeners = new Set<() => void>();
  private focusListeners = new Set<FocusListener>();
  private wanted: { scanner?: [Market, WindowKey] | null; focus?: [Market, string] | null; metals?: boolean } = {};
  private retry = 1000;

  connect() {
    const ws = new WebSocket(serverWsUrl());
    this.ws = ws;
    this.set({ status: "connecting" });
    ws.onopen = () => {
      this.retry = 1000;
      this.set({ status: "live" });
      this.resubscribe();
    };
    ws.onclose = () => {
      this.set({ status: "offline" });
      setTimeout(() => this.connect(), this.retry);
      this.retry = Math.min(this.retry * 2, 15000);
    };
    ws.onmessage = (ev) => this.onMessage(JSON.parse(ev.data));
  }

  private onMessage(m: any) {
    const now = Date.now();
    switch (m.type) {
      case "hello":
        this.set({ markets: m.markets, lastMessageAt: now });
        break;
      case "scanner":
        this.set({ scanner: { market: m.market, window: m.window, rows: m.rows, ts: m.ts }, lastMessageAt: now });
        break;
      case "whales":
        this.set({ whales: (m.items as WhaleEvent[]).slice().reverse(), lastMessageAt: now });
        break;
      case "whale": {
        const { type: _t, ...ev } = m;
        void _t;
        this.set({ whales: [ev as WhaleEvent, ...this.state.whales].slice(0, 500), lastMessageAt: now });
        break;
      }
      case "metals": {
        const { type: _t, ...rest } = m;
        void _t;
        this.set({ metals: rest as MetalsMsg, lastMessageAt: now });
        break;
      }
      case "focus":
      case "focus_init":
        this.state.lastMessageAt = now;
        this.focusListeners.forEach((l) => l(m));
        break;
    }
  }

  private send(obj: unknown) {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify(obj));
  }

  private resubscribe() {
    const w = this.wanted;
    if (w.scanner) this.send({ op: "scanner", market: w.scanner[0], window: w.scanner[1] });
    if (w.focus) this.send({ op: "focus", market: w.focus[0], symbol: w.focus[1] });
    if (w.metals) this.send({ op: "metals", on: true });
  }

  watchScanner(market: Market | null, window: WindowKey = "5m") {
    this.wanted.scanner = market ? [market, window] : null;
    this.send({ op: "scanner", market, window });
  }

  watchFocus(market: Market | null, symbol?: string) {
    this.wanted.focus = market && symbol ? [market, symbol] : null;
    this.send({ op: "focus", market, symbol: symbol ?? null });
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

  private set(p: Partial<State>) {
    this.state = { ...this.state, ...p };
    this.listeners.forEach((l) => l());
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
