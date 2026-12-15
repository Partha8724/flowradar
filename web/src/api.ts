import { apiUrl } from "./store";

const KEY = "fr.token";

export function getToken(): string {
  try {
    return localStorage.getItem(KEY) || "";
  } catch {
    return "";
  }
}

export function setToken(t: string) {
  try {
    if (t) localStorage.setItem(KEY, t);
    else localStorage.removeItem(KEY);
  } catch {
    /* ignore */
  }
}

const ACCOUNT = "fr.account";

/** Token of the Binance DEMO key this browser connected on the website. */
export function getAccount(): string {
  try {
    return localStorage.getItem(ACCOUNT) || "";
  } catch {
    return "";
  }
}

export function setAccount(t: string) {
  try {
    if (t) localStorage.setItem(ACCOUNT, t);
    else localStorage.removeItem(ACCOUNT);
  } catch {
    /* ignore */
  }
  window.dispatchEvent(new Event("fr-account"));
  window.dispatchEvent(new Event("fr-login")); // refresh trade views
}

export class ApiError extends Error {
  status: number;
  constructor(msg: string, status: number) {
    super(msg);
    this.status = status;
  }
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  const t = getToken();
  if (t) headers.Authorization = `Bearer ${t}`;
  const acc = getAccount();
  if (acc) headers["X-FR-Account"] = acc;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const r = await fetch(apiUrl(path), { method, headers, body: body !== undefined ? JSON.stringify(body) : undefined });
  let j: any = null;
  try {
    j = await r.json();
  } catch {
    /* not json */
  }
  if (r.status === 401 && path !== "/api/login" && !path.startsWith("/api/trade/") && !path.startsWith("/api/bot") && !path.startsWith("/api/accounts")) {
    setToken("");
    window.dispatchEvent(new Event("fr-logout"));
  }
  if (!r.ok) throw new ApiError(j?.error || `Request failed (${r.status})`, r.status);
  return j as T;
}

export const apiGet = <T,>(path: string) => call<T>("GET", path);
export const apiPost = <T,>(path: string, body: unknown) => call<T>("POST", path, body);
export const apiDelete = <T,>(path: string) => call<T>("DELETE", path);

export interface TradeStatus {
  enabled: boolean;
  problem: string | null;
  mode: "testnet" | "live";
  max_order_usd: number;
  max_orders_per_day: number;
  orders_today: number;
  max_leverage: number;
  has_spot_key: boolean;
  has_futures_key: boolean;
  symbols: string[];
  account?: { id: string; key: string; label: string; created: number } | null;
}
