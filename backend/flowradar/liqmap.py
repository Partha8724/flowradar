"""Liquidation map: where leveraged positions would probably be force-closed, and where real liquidations happened.

Two different things, kept apart on purpose:

1. ESTIMATED liquidation levels (the heatmap). No exchange publishes where open positions would be liquidated, so
   this is a model, like every public "liquidation heatmap":
   - Every bar where open interest (OI) rose, new positions were opened around that bar's typical price. Each new
     contract has a long and a short holder, so the OI increase is added once to longs and once to shorts.
   - Their leverage is unknown, so the new money is spread over a fixed leverage mix (LEVERAGE_MIX) and each part gets
     the liquidation price of that leverage with the smallest Binance maintenance margin (0.4%).
   - When price later trades through a level, those positions are counted as liquidated and the level is removed.
   - When OI falls, every remaining level is shrunk by the same share (positions closed, no way to know which).
   The result is a picture of where liquidations are LIKELY to bunch up, not a list of real orders.

2. REAL liquidations (the dots): Binance's public force-order stream (Binance sends at most one per coin per second,
   and FlowRadar keeps the latest few hundred per coin since the server started) and OKX's public liquidation
   channel (kept for 24 hours). Both are exchange data, but both are samples, not every liquidation.

Data: Binance USD-M futures klines + openInterestHist (public, no key). When Binance refuses this server (HTTP 451),
OKX's USDT perpetual candles + OKX's open interest history for the whole coin.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Awaitable, Callable

log = logging.getLogger("flowradar.liqmap")

MMR = 0.004  # maintenance margin of the smallest Binance tier
# share of new open interest assumed at each leverage (an assumption, shown to the user next to the map)
LEVERAGE_MIX: tuple[tuple[int, float], ...] = ((10, 0.30), (25, 0.30), (50, 0.25), (100, 0.15))
N_BINS = 64
TTL = 120.0
RANGES: dict[str, dict] = {
    # bars of Binance klines / OI history; OKX fallback uses its own bar (OKX OI history has 5m and 1H only)
    "1d": {"binance": "5m", "okx": "5m", "bars": 288, "okx_bars": 288},
    "3d": {"binance": "15m", "okx": "1H", "bars": 288, "okx_bars": 72},
    "7d": {"binance": "1h", "okx": "1H", "bars": 168, "okx_bars": 168},
}
Fetch = Callable[[str, dict | None], Awaitable[Any]]


def liq_price(entry: float, lev: int, side: int) -> float:
    """side +1 = long (liquidated below entry), -1 = short (liquidated above)."""
    return entry * (1 - 1 / lev + MMR) if side > 0 else entry * (1 + 1 / lev - MMR)


def estimate(bars: list[dict], oi: dict[int, float], price_now: float, n_bins: int = N_BINS) -> dict:
    """bars: oldest first, each {"t", "o", "h", "l", "c"}; oi: bar time (ms) -> open interest in USD.
    Returns the heatmap columns (one per bar), the bin edges and today's levels. Pure function (tests use it)."""
    if not bars or price_now <= 0:
        return {"lo": 0.0, "hi": 0.0, "n": n_bins, "matrix": [], "long": [0.0] * n_bins, "short": [0.0] * n_bins, "max": 0.0}
    lo = min(min(b["l"] for b in bars), price_now * 0.88)
    hi = max(max(b["h"] for b in bars), price_now * 1.12)
    step = (hi - lo) / n_bins
    centers = [lo + (i + 0.5) * step for i in range(n_bins)]
    longs = [0.0] * n_bins  # estimated USD of longs whose liquidation price is in this bin
    shorts = [0.0] * n_bins
    matrix: list[list[int]] = []
    prev_oi: float | None = None
    peak = 0.0
    for b in bars:
        # 1. price traded through levels: those positions were liquidated (or closed) -> gone
        for i, c in enumerate(centers):
            if longs[i] and c >= b["l"]:
                longs[i] = 0.0
            if shorts[i] and c <= b["h"]:
                shorts[i] = 0.0
        cur = oi.get(b["t"])
        if cur is not None and cur > 0:
            if prev_oi is not None and prev_oi > 0:
                d = cur - prev_oi
                if d > 0:  # 2a. new positions around this bar's typical price, spread over the leverage mix
                    entry = (b["h"] + b["l"] + b["c"]) / 3
                    for lev, share in LEVERAGE_MIX:
                        for side, arr in ((1, longs), (-1, shorts)):
                            k = int((liq_price(entry, lev, side) - lo) / step)
                            if 0 <= k < n_bins:
                                arr[k] += d * share
                elif d < 0:  # 2b. positions closed: shrink every level by the same share
                    f = cur / prev_oi
                    for i in range(n_bins):
                        longs[i] *= f
                        shorts[i] *= f
            prev_oi = cur
        col = [round(longs[i] + shorts[i]) for i in range(n_bins)]
        peak = max(peak, max(col))
        matrix.append(col)
    return {"lo": lo, "hi": hi, "n": n_bins, "matrix": matrix, "long": longs, "short": shorts, "max": float(peak)}


def levels(est: dict, price_now: float, top: int = 6) -> dict:
    """Biggest estimated clusters: shorts above the price (squeezed if price rises), longs below (if it falls),
    and the totals within 2% / 5% / 10% of the price."""
    if not est.get("matrix"):
        return {"above": [], "below": [], "near": {}}
    step = (est["hi"] - est["lo"]) / est["n"]
    centers = [est["lo"] + (i + 0.5) * step for i in range(est["n"])]
    above = sorted(({"price": round(c, 8), "usd": round(est["short"][i])} for i, c in enumerate(centers)
                    if c > price_now and est["short"][i] >= 1), key=lambda x: -x["usd"])[:top]
    below = sorted(({"price": round(c, 8), "usd": round(est["long"][i])} for i, c in enumerate(centers)
                    if c < price_now and est["long"][i] >= 1), key=lambda x: -x["usd"])[:top]
    near = {}
    for pct in (2, 5, 10):
        near[str(pct)] = {
            "longs": round(sum(v for c, v in zip(centers, est["long"]) if price_now * (1 - pct / 100) <= c < price_now)),
            "shorts": round(sum(v for c, v in zip(centers, est["short"]) if price_now < c <= price_now * (1 + pct / 100))),
        }
    return {"above": sorted(above, key=lambda x: x["price"]), "below": sorted(below, key=lambda x: -x["price"]), "near": near}


def parse_binance(klines: Any, hist: Any) -> tuple[list[dict], dict[int, float]]:
    bars = []
    for k in klines or []:
        try:
            bars.append({"t": int(k[0]), "o": float(k[1]), "h": float(k[2]), "l": float(k[3]), "c": float(k[4])})
        except (TypeError, ValueError, IndexError):
            continue
    oi = {}
    for h in hist or []:
        try:
            oi[int(h["timestamp"])] = float(h["sumOpenInterestValue"])
        except (KeyError, TypeError, ValueError):
            continue
    return bars, align(bars, oi)


def parse_okx(candles: Any, oi_rows: Any) -> tuple[list[dict], dict[int, float]]:
    bars = []
    for k in (candles or {}).get("data") or []:
        try:
            bars.append({"t": int(k[0]), "o": float(k[1]), "h": float(k[2]), "l": float(k[3]), "c": float(k[4])})
        except (TypeError, ValueError, IndexError):
            continue
    bars.sort(key=lambda b: b["t"])
    oi = {}
    for r in (oi_rows or {}).get("data") or []:
        try:
            oi[int(r[0])] = float(r[1])
        except (TypeError, ValueError, IndexError):
            continue
    return bars, align(bars, oi)


def align(bars: list[dict], oi: dict[int, float]) -> dict[int, float]:
    """Open interest snapshots don't always share the candle's exact time: give each bar the newest snapshot at or
    before the bar's close (no snapshot -> the bar has none and adds nothing)."""
    if not bars or not oi:
        return {}
    times = sorted(oi)
    span = bars[1]["t"] - bars[0]["t"] if len(bars) > 1 else 300_000
    out: dict[int, float] = {}
    j = 0
    for b in bars:
        end = b["t"] + span
        while j + 1 < len(times) and times[j + 1] <= end:
            j += 1
        if times[j] <= end and end - times[j] <= span * 2:
            out[b["t"]] = oi[times[j]]
    return out


def okx_events(block: dict, ct_val: float) -> list[dict]:
    """OKX liquidation rows (as OkxLiqFeed.block returns them) -> {time, side, price, usd, venue}."""
    out = []
    for blk in (block or {}).get("data") or []:
        for d in blk.get("details") or []:
            try:
                px, sz, ts = float(d["bkPx"]), float(d["sz"]), int(d["ts"])
            except (KeyError, TypeError, ValueError):
                continue
            pos = str(d.get("posSide") or "")
            long_liq = pos == "long" or (pos not in ("long", "short") and str(d.get("side")) == "sell")
            out.append({"time": ts, "side": "LONG" if long_liq else "SHORT", "price": px, "usd": round(sz * ct_val * px, 2), "venue": "OKX"})
    return out


class LiqMapDesk:
    """Builds and caches the map per coin and range. `get_json` is the derivs desk's fetch (same session, same
    Binance-refused handling), `real` returns the real liquidations of a coin since a time."""

    def __init__(self, get_json: Fetch, binance: str, okx: str, real: Callable[[str, int], Awaitable[list[dict]]],
                 binance_blocked: Callable[[], bool] = lambda: False, on_refused: Callable[[], None] = lambda: None) -> None:
        self.get_json = get_json
        self.binance, self.okx = binance, okx
        self.real = real
        self.binance_blocked = binance_blocked
        self.on_refused = on_refused
        self.cache: dict[tuple[str, str], tuple[float, dict]] = {}
        self.locks: dict[tuple[str, str], asyncio.Lock] = {}

    async def _from_binance(self, sym: str, r: dict) -> tuple[list[dict], dict[int, float], str]:
        kl, hist = await asyncio.gather(
            self.get_json(self.binance + "/fapi/v1/klines", {"symbol": sym, "interval": r["binance"], "limit": r["bars"]}),
            self.get_json(self.binance + "/futures/data/openInterestHist", {"symbol": sym, "period": r["binance"], "limit": min(r["bars"], 500)}))
        bars, oi = parse_binance(kl, hist)
        return bars, oi, "Binance"

    async def _from_okx(self, sym: str, r: dict) -> tuple[list[dict], dict[int, float], str]:
        inst = f"{sym.removesuffix('USDT')}-USDT-SWAP"
        cs, oi_rows = await asyncio.gather(
            self.get_json(self.okx + "/api/v5/market/candles", {"instId": inst, "bar": r["okx"], "limit": min(r["okx_bars"], 300)}),
            self.get_json(self.okx + "/api/v5/rubik/stat/contracts/open-interest-volume", {"ccy": sym.removesuffix("USDT"), "period": r["okx"]}))
        bars, oi = parse_okx(cs, oi_rows)
        return bars, oi, "OKX"

    async def get(self, sym: str, rng: str = "1d") -> dict:
        r = RANGES.get(rng) or RANGES["1d"]
        rng = rng if rng in RANGES else "1d"
        key = (sym, rng)
        hit = self.cache.get(key)
        if hit and time.time() - hit[0] < TTL:
            return hit[1]
        lock = self.locks.setdefault(key, asyncio.Lock())
        async with lock:
            hit = self.cache.get(key)
            if hit and time.time() - hit[0] < TTL:
                return hit[1]
            out = await self._build(sym, rng, r)
            self.cache[key] = (time.time(), out)
            if len(self.cache) > 300:  # many coins opened once: keep memory small
                for k in sorted(self.cache, key=lambda k: self.cache[k][0])[:100]:
                    self.cache.pop(k, None)
            return out

    async def _build(self, sym: str, rng: str, r: dict) -> dict:
        errs: list[str] = []
        got = None
        order = [self._from_okx] if self.binance_blocked() else [self._from_binance, self._from_okx]
        for fn in order:
            try:
                bars, oi, source = await fn(sym, r)
                if len(bars) >= 12 and len(oi) >= 6:
                    got = (bars, oi, source)
                    break
                errs.append(f"{'Binance' if fn == self._from_binance else 'OKX'}: not enough history for this coin")
            except PermissionError:
                self.on_refused()
                errs.append("Binance refuses this server")
            except Exception as e:
                errs.append(f"{'Binance' if fn == self._from_binance else 'OKX'}: {str(e)[:80] or type(e).__name__}")
        base = {"symbol": sym, "range": rng, "time": int(time.time() * 1000), "estimate": True,
                "leverage_mix": [{"leverage": lv, "share": s} for lv, s in LEVERAGE_MIX], "mmr": MMR}
        if not got:
            return {**base, "error": "Liquidation map data is not reachable right now (" + "; ".join(errs) + "). Try again in a minute."}
        bars, oi, source = got
        price_now = bars[-1]["c"]
        est = estimate(bars, oi, price_now)
        try:
            real = await self.real(sym, bars[0]["t"])
        except Exception as e:  # the map still works without the dots
            log.info("real liquidations for %s unavailable: %s", sym, e)
            real = []
        real = sorted(real, key=lambda e: -e["usd"])[:400]
        return {**base, "source": source, "interval": r["binance"] if source == "Binance" else r["okx"], "price": price_now,
                "lo": est["lo"], "hi": est["hi"], "bins": est["n"], "max": est["max"],
                "times": [b["t"] for b in bars], "candles": [[b["o"], b["h"], b["l"], b["c"]] for b in bars],
                "matrix": est["matrix"], "levels": levels(est, price_now), "real": sorted(real, key=lambda e: e["time"])}
