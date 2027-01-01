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

const LICENSE = "fr.license";

/** Subscription license (signed key from the server), kept in this browser. */
export function getLicense(): string {
  try {
    return localStorage.getItem(LICENSE) || "";
  } catch {
    return "";
  }
}

export function setLicense(t: string) {
  try {
    if (t) localStorage.setItem(LICENSE, t);
    else localStorage.removeItem(LICENSE);
  } catch {
    /* ignore */
  }
  window.dispatchEvent(new Event("fr-license"));
}

const USER = "fr.user";

/** Customer sign-in token (email account), kept in this browser. Only its hash is stored on the server. */
export function getUserToken(): string {
  try {
    return localStorage.getItem(USER) || "";
  } catch {
    return "";
  }
}

export function setUserToken(t: string) {
  try {
    if (t) localStorage.setItem(USER, t);
    else localStorage.removeItem(USER);
  } catch {
    /* ignore */
  }
  window.dispatchEvent(new Event("fr-user"));
}

export type AccountKind = "demo" | "live";
const SLOT: Record<AccountKind, string> = { demo: "fr.account", live: "fr.account.live" };
const MODE = "fr.tradeMode";

function ls(k: string): string {
  try {
    return localStorage.getItem(k) || "";
  } catch {
    return "";
  }
}

/** Token of the Binance key this browser connected on the website (demo or real money). */
export function getAccount(kind: AccountKind = "demo"): string {
  return ls(SLOT[kind]);
}

export function setAccount(t: string, kind: AccountKind = "demo") {
  try {
    if (t) localStorage.setItem(SLOT[kind], t);
    else localStorage.removeItem(SLOT[kind]);
  } catch {
    /* ignore */
  }
  window.dispatchEvent(new Event("fr-account"));
  window.dispatchEvent(new Event("fr-login")); // refresh trade views
}

/** Which money the Trade page and coin pages use: demo (default) or real. */
// Demo money is always the default: the choice only lasts for this tab, and an old saved "real" choice is cleared.
try {
  localStorage.removeItem(MODE);
} catch {
  /* ignore */
}

export function getTradeMode(): AccountKind {
  try {
    return sessionStorage.getItem(MODE) === "live" ? "live" : "demo";
  } catch {
    return "demo";
  }
}

export function setTradeMode(m: AccountKind) {
  try {
    sessionStorage.setItem(MODE, m);
  } catch {
    /* ignore */
  }
  window.dispatchEvent(new Event("fr-account"));
  window.dispatchEvent(new Event("fr-login"));
}

export class ApiError extends Error {
  status: number;
  constructor(msg: string, status: number) {
    super(msg);
    this.status = status;
  }
}

async function call<T>(method: string, path: string, body?: unknown, account?: string): Promise<T> {
  const headers: Record<string, string> = {};
  const t = getToken();
  if (t) headers.Authorization = `Bearer ${t}`;
  const lic = getLicense();
  if (lic) headers["X-FR-License"] = lic;
  const ut = getUserToken();
  if (ut) headers["X-FR-User"] = ut;
  // the bot only ever uses the demo key; trade calls use the key of the selected mode
  const acc = account ?? (path.startsWith("/api/bot") ? getAccount("demo") : getAccount(getTradeMode()));
  if (acc) headers["X-FR-Account"] = acc;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const r = await fetch(apiUrl(path), { method, headers, body: body !== undefined ? JSON.stringify(body) : undefined });
  let j: any = null;
  try {
    j = await r.json();
  } catch {
    /* not json */
  }
  if (r.status === 401 && path !== "/api/login" && !path.startsWith("/api/trade/") && !path.startsWith("/api/bot") && !path.startsWith("/api/accounts") && !path.startsWith("/api/billing")) {
    setToken("");
    window.dispatchEvent(new Event("fr-logout"));
  }
  if (r.status === 401 && path === "/api/user/me") setUserToken(""); // signed out elsewhere or expired
  if (!r.ok) throw new ApiError(j?.error || `Request failed (${r.status})`, r.status);
  return j as T;
}

export const apiGet = <T,>(path: string) => call<T>("GET", path);
export const apiPost = <T,>(path: string, body: unknown) => call<T>("POST", path, body);
export const apiDelete = <T,>(path: string, account?: string) => call<T>("DELETE", path, undefined, account);
export const apiGetAs = <T,>(path: string, account: string) => call<T>("GET", path, undefined, account);

export interface TradeStatus {
  paid_live_until?: number;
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
  account?: { id: string; key: string; label: string; created: number; kind: AccountKind; info?: Record<string, boolean> } | null;
}

/** Is real-money trading turned off on this server? (null = not known yet). One request per page load. */
let realOffCache: Promise<boolean> | null = null;
export function realTradingOff(): Promise<boolean> {
  realOffCache ??= apiGet<{ real_keys?: string }>("/api/terms").then((j) => j.real_keys === "off").catch(() => true);
  return realOffCache;
}
