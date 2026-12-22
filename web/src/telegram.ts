import { useSyncExternalStore } from "react";
import { ApiError, apiGet, apiPost, getUserToken } from "./api";
import { adoptRules, currentRules, onRulesEdited, type AlertRule } from "./alertRules";

/** Alerts on Telegram: the server checks the same rules while FlowRadar is closed. Once a chat is connected, the
 * account's list on the server is the real one and every browser follows it. */
export interface TgView { ready: boolean; signed_in: boolean; linked: boolean; link?: number; summary?: boolean; rules?: AlertRule[] | null; url?: string }

const SYNCED = "fr.tgSynced";
let view: TgView | null = null;
let pending = false; // a change here that the server has not got yet
let timer: number | undefined;
const subs = new Set<() => void>();
const show = (v: TgView | null) => { view = v; subs.forEach((f) => f()); };
export const useTelegram = () => useSyncExternalStore((f) => { subs.add(f); return () => { subs.delete(f); }; }, () => view);

const synced = () => { try { return localStorage.getItem(SYNCED); } catch { return null; } };
const setSynced = (v: string) => { try { localStorage.setItem(SYNCED, v); } catch { /* ignore */ } };

/** First time this browser meets the connected account: both lists together. After that the server's list wins. */
export function merge(mine: AlertRule[], server: AlertRule[] | null | undefined, first: boolean): { rules: AlertRule[]; push: boolean } {
  if (!server) return { rules: mine, push: true };
  if (!first) return { rules: server, push: false };
  const extra = mine.filter((r) => !server.some((s) => s.id === r.id));
  return { rules: [...server, ...extra], push: extra.length > 0 };
}

async function push() {
  if (!view?.linked) { pending = false; return; }
  pending = false;
  try {
    take(await apiPost<TgView>("/api/telegram/rules", { rules: currentRules() }));
  } catch {
    pending = true; // tried again at the next check
  }
}

function take(v: TgView) {
  show(v);
  if (!v.linked || pending) return;
  const key = String(v.link);
  const m = merge(currentRules(), v.rules, synced() !== key);
  setSynced(key);
  adoptRules(m.rules);
  if (m.push) { pending = true; void push(); }
}

export async function checkTelegram() {
  if (pending) await push();
  try { take(await apiGet<TgView>("/api/telegram")); } catch { /* offline: keep what is shown */ }
}

export async function telegramAct(action: "link" | "summary" | "test" | "unlink", body: object = {}): Promise<TgView> {
  try {
    const v = await apiPost<TgView>(`/api/telegram/${action}`, body);
    take(v);
    return v;
  } catch (e) {
    throw new Error(e instanceof ApiError ? e.message : "Can't reach the server. Try again in a minute.");
  }
}

/** Follows the server's list while the site is open, for signed-in visitors only. */
export function startTelegramSync(): () => void {
  onRulesEdited(() => {
    if (!view?.linked) return;
    pending = true;
    window.clearTimeout(timer);
    timer = window.setTimeout(push, 500);
  });
  const go = () => { if (getUserToken() && document.visibilityState !== "hidden") void checkTelegram(); };
  go();
  const iv = window.setInterval(go, 60_000);
  document.addEventListener("visibilitychange", go);
  return () => { window.clearInterval(iv); document.removeEventListener("visibilitychange", go); onRulesEdited(() => undefined); };
}
