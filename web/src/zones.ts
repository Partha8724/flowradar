import { useEffect, useState } from "react";
import { ApiError, apiGet } from "./api";

export type Win = "1m" | "5m" | "1h";
export interface ZoneDef { key: string; label: string; kind: "up" | "down" | "warn" | "plain"; lo: number; hi: number }
interface Sum { trades: number; buy: number; sell: number }
export interface ZoneFlow { lo: number; hi: number; inside: boolean; win: Record<Win, Sum>; bars: [number, number][]; whales: number; visits: number; last: number | null; markets: Record<string, number>; wait: [number, number] | null }
export interface ZoneAnswer { symbol: string; price: number; minutes: number; now: number; zones: ZoneFlow[] }

const num = (x: number) => (x >= 1 ? x.toFixed(4) : x.toFixed(12)).replace(/\.?0+$/, "");
export const zoneQuery = (zs: ZoneDef[]) => zs.map((z) => `${num(z.lo)}-${num(z.hi)}`).join(",");

interface Levels { support: number[]; resistance: number[]; zones: { kind: string; lo: number; hi: number }[]; gaps: { kind: string; lo: number; hi: number }[]; atr: number }
/** The zones of a chart. A support or resistance is one price, so a thin band around it is measured (a quarter of a normal candle). */
export function zonesOf(d: Levels, price: number, show: { levels: boolean; zones: boolean; gaps: boolean }): ZoneDef[] {
  const half = Math.min(Math.max((d.atr || 0) * 0.25, price * 0.0003), price * 0.004);
  const out: ZoneDef[] = [];
  if (show.levels) {
    d.resistance.forEach((p) => out.push({ key: `r${p}`, label: "Resistance", kind: "down", lo: p - half, hi: p + half }));
    d.support.forEach((p) => out.push({ key: `s${p}`, label: "Support", kind: "up", lo: p - half, hi: p + half }));
  }
  if (show.zones) d.zones.forEach((z) => out.push({ key: `z${z.lo}`, label: z.kind === "DZ" ? "Demand zone" : "Supply zone", kind: z.kind === "DZ" ? "up" : "down", lo: z.lo, hi: z.hi }));
  if (show.gaps) d.gaps.forEach((z) => out.push({ key: `g${z.lo}`, label: "Gap", kind: "warn", lo: z.lo, hi: z.hi }));
  const far = (z: ZoneDef) => (price < z.lo ? z.lo - price : price > z.hi ? price - z.hi : 0);
  return out.filter((z) => z.lo > 0 && z.hi > z.lo).sort((a, b) => far(a) - far(b)).slice(0, 14);
}

/** Live trading inside the zones, every 2 seconds while the page is visible. */
export function useZoneFlow(symbol: string, zones: ZoneDef[]): { d: ZoneAnswer | null; zones: ZoneDef[]; err: "" | "locked" | "none" } {
  const q = zoneQuery(zones);
  const [r, setR] = useState<{ d: ZoneAnswer; q: string; zones: ZoneDef[] } | null>(null);
  const [err, setErr] = useState<"" | "locked" | "none">("");
  useEffect(() => {
    if (!q) return;
    let gone = false, busy = false, stop = false;
    const load = () => {
      if (busy || stop || document.visibilityState === "hidden") return;
      busy = true;
      apiGet<ZoneAnswer>(`/api/zoneflow/${symbol}?z=${q}`)
        .then((d) => { if (!gone) { setR({ d, q, zones }); setErr(""); } })
        .catch((e: unknown) => { if (!gone && e instanceof ApiError && (e.status === 402 || e.status === 404)) { setErr(e.status === 402 ? "locked" : "none"); stop = true; } })
        .finally(() => { busy = false; });
    };
    load();
    const iv = window.setInterval(load, 2000);
    return () => { gone = true; window.clearInterval(iv); };
  }, [symbol, q]); // eslint-disable-line react-hooks/exhaustive-deps
  const ok = r && r.d.symbol === symbol ? r : null;
  return { d: ok?.d ?? null, zones: ok?.zones ?? [], err };
}
