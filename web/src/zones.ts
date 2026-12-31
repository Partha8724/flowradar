import { useEffect, useState } from "react";
import { structuralBands } from "./levelMap";
import { ApiError, apiGet } from "./api";

export type Win = "1m" | "5m" | "1h";
export interface ZoneDef { anchor?: [number, number, number]; key: string; label: string; kind: "up" | "down" | "warn" | "plain"; lo: number; hi: number; t?: number }
/** What a trader wants to see: everything, or only the kind of zone they trade. */
export type Pick = "all" | "levels" | "zones" | "blocks" | "gaps" | "trend" | "liquidity";
export const PICKS: [Pick, string][] = [["all", "All zones"], ["levels", "Support & resistance"], ["zones", "Demand & supply"], ["blocks", "Order blocks"], ["gaps", "Gaps"], ["trend","Trendlines"], ["liquidity","Liquidity"]];
export const picked = (p: Pick) => ({ trend:p==="all"||p==="trend", liquidity:p==="all"||p==="liquidity", levels: p === "all" || p === "levels", zones: p === "all" || p === "zones", blocks: p === "all" || p === "blocks", gaps: p === "all" || p === "gaps" });
interface Sum { trades: number; buys: number | null; sells: number | null; buy: number; sell: number }
/** Estimated futures positions opened and closed in a zone, in dollars. */
export interface Pos { long_pressure?: number | null; short_pressure?: number | null; new_long: number; new_short: number; long_close: number; short_close: number }
export type Signal = { text: string; kind: "up" | "down" | "warn" | "plain" };

/** What is happening in a zone right now. It describes the past minutes only; it never says what the price will do. */
export function zoneSignal(p: Pos | null | undefined): Signal | null {
  if (!p) return null;
  const closing = p.long_close + p.short_close, all = p.new_long + p.new_short + closing;
  if (all < 10_000) return null; // too little to mean anything
  if (closing >= all * 0.6) return { text: "Positions are closing", kind: "warn" };
  if (p.new_long >= all * 0.5 && p.new_long >= p.new_short * 1.5) return { text: "Longs are entering", kind: "up" };
  if (p.new_short >= all * 0.5 && p.new_short >= p.new_long * 1.5) return { text: "Shorts are entering", kind: "down" };
  return { text: "No clear side", kind: "plain" };
}
export interface ZoneFlow { large?: Record<Win,[number,number]>; lo: number; hi: number; inside: boolean; win: Record<Win, Sum>; bars: [number, number][]; whales: number; visits: number; last: number | null; markets: Record<string, number>; wait: [number, number] | null; pos?: Record<Win, Pos> | null }
export interface ZoneAnswer { quotes?:Record<string,number>; ticks?:Record<string,number|null>; oi_time?: number | null; symbol: string; price: number; minutes: number; now: number; zones: ZoneFlow[]; positions?: "ok" | "none" | "locked" }

const num = (x: number) => (x >= 1 ? x.toFixed(4) : x.toFixed(12)).replace(/\.?0+$/, "");
export const zoneQuery = (zs: ZoneDef[]) => zs.map((z) => `${num(z.lo)}-${num(z.hi)}`).join(",");

interface Area { kind: string; lo: number; hi: number; t?: number }
export interface Levels { candles?:number[][]; tf?:string; support: number[]; resistance: number[]; zones: Area[]; gaps: Area[]; blocks?: Area[]; atr: number; limited?: boolean; price?: number }
/** The zones of a chart. A support or resistance is one price, so a thin band around it is measured (a quarter of a normal candle). */
export function zonesOf(d: Levels, price: number, show: { trend?:boolean; liquidity?:boolean; levels: boolean; zones: boolean; gaps: boolean; blocks?: boolean }): ZoneDef[] {
  const half = Math.min(Math.max((d.atr || 0) * 0.25, price * 0.0003), price * 0.004);
  const out: ZoneDef[] = [];
  if (show.levels) {
    (d.resistance ?? []).forEach((p) => out.push({ key: `r${p}`, label: "Resistance", kind: "down", lo: p - half, hi: p + half }));
    (d.support ?? []).forEach((p) => out.push({ key: `s${p}`, label: "Support", kind: "up", lo: p - half, hi: p + half }));
  }
  if (show.zones) (d.zones ?? []).forEach((z) => out.push({ key: `z${z.lo}`, label: z.kind === "DZ" ? "Demand zone" : "Supply zone", kind: z.kind === "DZ" ? "up" : "down", lo: z.lo, hi: z.hi, t: z.t }));
  if (show.blocks) (d.blocks ?? []).forEach((z) => out.push({ key: `b${z.lo}`, label: z.kind === "BOB" ? "Order block (buy)" : "Order block (sell)", kind: z.kind === "BOB" ? "up" : "down", lo: z.lo, hi: z.hi, t: z.t }));
  if (show.gaps) (d.gaps ?? []).forEach((z) => out.push({ key: `g${z.lo}`, label: "Gap", kind: "warn", lo: z.lo, hi: z.hi, t: z.t }));
  if (!d.limited && d.candles && (show.trend || show.liquidity)) out.push(...structuralBands(d.candles,half,show));
  const far = (z: ZoneDef) => (price < z.lo ? z.lo - price : price > z.hi ? price - z.hi : 0);
  return out.filter((z) => z.lo > 0 && z.hi > z.lo).sort((a, b) => far(a) - far(b)).slice(0, 16);
}

/** Live trading inside the zones, every 2 seconds while the page is visible. */
export function useZoneFlow(symbol: string, zones: ZoneDef[], everyMs = 2000): { d: ZoneAnswer | null; zones: ZoneDef[]; err: "" | "locked" | "none" } {
  const q = zoneQuery(zones);
  const [r, setR] = useState<{ d: ZoneAnswer; q: string; zones: ZoneDef[] } | null>(null);
  const [err, setErr] = useState<"" | "locked" | "none">("");
  useEffect(() => {
    if (!q) return;
    let gone = false, busy = false, stop = false;
    let received = 0;
    setErr("");
    const load = () => {
      if (received && Date.now()-received>6000) { received=0; setR(null); }
      if (busy || stop || document.visibilityState === "hidden") return;
      busy = true;
      apiGet<ZoneAnswer>(`/api/zoneflow/${symbol}?z=${q}`)
        .then((d) => { if (!gone) { received = Date.now(); setR({ d, q, zones }); setErr(""); } })
        .catch((e: unknown) => { if (!gone && e instanceof ApiError && (e.status === 402 || e.status === 404)) { setR(null); setErr(e.status === 402 ? "locked" : "none"); stop = true; } })
        .finally(() => { busy = false; });
    };
    load();
    const iv = window.setInterval(load, everyMs);
    return () => { gone = true; window.clearInterval(iv); };
  }, [symbol, q, everyMs]); // eslint-disable-line react-hooks/exhaustive-deps
  const ok = r && q && r.q === q && r.d.symbol === symbol ? r : null;
  return { d: ok?.d ?? null, zones: ok ? zones : [], err };
}

/** The zones of one coin and time frame from the server, refreshed every half minute. */
export function useZones(symbol: string, tf: string, on = true): { v: Levels | null; err: "" | "locked" | "none" } {
  const [r, setR] = useState<{ k: string; v: Levels } | null>(null);
  const [err, setErr] = useState<"" | "locked" | "none">("");
  const k = `${symbol}|${tf}`;
  useEffect(() => {
    if (!on || !symbol) return;
    let gone = false;
    const load = () => apiGet<Levels>(`/api/zones/${symbol}?tf=${tf}&structure=1`).then((v) => { if (!gone) { setR({ k, v }); setErr(""); } })
      .catch((e: unknown) => { if (!gone && e instanceof ApiError) setErr(e.status === 402 ? "locked" : "none"); });
    void load();
    const iv = window.setInterval(load, 30_000);
    return () => { gone = true; window.clearInterval(iv); };
  }, [k, on]); // eslint-disable-line react-hooks/exhaustive-deps
  return { v: r?.k === k ? r.v : null, err };
}
