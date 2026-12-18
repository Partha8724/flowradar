"""Futures numbers for one coin: funding rate, open interest and recent liquidations (all real exchange data).

Sources, in order:
  funding + open interest: Binance USD-M futures (fapi.binance.com). Binance refuses some server addresses
  (HTTP 451); then OKX's USDT perpetual for the same coin, and the answer says which exchange it came from.
  liquidations: OKX's public liquidation feed (Binance has no public history of them any more).
Answers are kept for 60 seconds, so many visitors cost the exchanges one request a minute per coin.

The liquidation price ladder is arithmetic, not exchange data: where a position opened at the current price
would be liquidated at 10x / 25x / 50x / 100x, with the 0.4% maintenance margin of the smallest Binance tier.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

import aiohttp

log = logging.getLogger("flowradar.derivs")

BINANCE = "https://fapi.binance.com"
OKX = "https://www.okx.com"
TTL = 60.0
BLOCK_SEC = 3600.0  # after Binance refuses this server, try OKX first for an hour
MMR = 0.004
LEVERAGES = (10, 25, 50, 100)


def ladder(price: float) -> list[dict]:
    return [{"leverage": lv, "long_liq": round(price * (1 - 1 / lv + MMR), 8), "short_liq": round(price * (1 + 1 / lv - MMR), 8)}
            for lv in LEVERAGES]


def okx_inst(symbol: str) -> str:
    return f"{symbol.removesuffix('USDT')}-USDT-SWAP"


def parse_okx_liqs(data: Any, ct_val: float, now_ms: int) -> dict:
    """OKX liquidation orders -> totals for the last hour and 24 hours and the newest few. A sell order closes a
    long (longs were liquidated), a buy order closes a short."""
    events = []
    for block in (data or {}).get("data") or []:
        for d in block.get("details") or []:
            try:
                px, sz, ts = float(d["bkPx"]), float(d["sz"]), int(d["ts"])
            except (KeyError, TypeError, ValueError):
                continue
            pos = str(d.get("posSide") or "")
            long_liq = pos == "long" or (pos not in ("long", "short") and str(d.get("side")) == "sell")
            events.append({"time": ts, "side": "LONG" if long_liq else "SHORT", "price": px, "usd": round(sz * ct_val * px, 2)})
    events.sort(key=lambda e: -e["time"])

    def tot(ms: int, side: str) -> float:
        return round(sum(e["usd"] for e in events if e["side"] == side and now_ms - e["time"] <= ms), 2)

    return {"long_1h": tot(3_600_000, "LONG"), "short_1h": tot(3_600_000, "SHORT"),
            "long_24h": tot(86_400_000, "LONG"), "short_24h": tot(86_400_000, "SHORT"),
            "oldest": events[-1]["time"] if events else None, "count": len(events), "recent": events[:15]}


class DerivsDesk:
    def __init__(self, session: aiohttp.ClientSession, binance: str = BINANCE, okx: str = OKX) -> None:
        self.session = session
        self.binance, self.okx = binance, okx
        self.cache: dict[str, tuple[float, dict]] = {}
        self.locks: dict[str, asyncio.Lock] = {}
        self.ct_val: dict[str, float] = {}
        self.binance_blocked_until = 0.0

    async def _get(self, url: str, params: dict | None = None) -> Any:
        async with self.session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=10)) as r:
            if r.status == 451 or r.status == 403:
                raise PermissionError(f"HTTP {r.status}")
            if r.status >= 400:
                raise RuntimeError(f"HTTP {r.status}")
            return await r.json(content_type=None)

    async def _binance(self, sym: str) -> dict:
        pi, oi, hist = await asyncio.gather(
            self._get(self.binance + "/fapi/v1/premiumIndex", {"symbol": sym}),
            self._get(self.binance + "/fapi/v1/openInterest", {"symbol": sym}),
            self._get(self.binance + "/futures/data/openInterestHist", {"symbol": sym, "period": "1h", "limit": 25}))
        mark = float(pi["markPrice"])
        oi_usd = float(oi["openInterest"]) * mark
        chg = None
        if isinstance(hist, list) and len(hist) >= 25:
            old = float(hist[0].get("sumOpenInterestValue") or 0)
            if old > 0:
                chg = round(oi_usd / old - 1, 4)
        return {"source": "Binance", "price": mark, "funding": float(pi["lastFundingRate"]), "next_funding": int(pi["nextFundingTime"]),
                "oi_usd": round(oi_usd, 2), "oi_chg_24h": chg}

    async def _okx(self, sym: str) -> dict:
        inst = okx_inst(sym)
        fr, oi, tk = await asyncio.gather(
            self._get(self.okx + "/api/v5/public/funding-rate", {"instId": inst}),
            self._get(self.okx + "/api/v5/public/open-interest", {"instType": "SWAP", "instId": inst}),
            self._get(self.okx + "/api/v5/market/ticker", {"instId": inst}))
        f, o, t = fr["data"][0], oi["data"][0], tk["data"][0]
        price = float(t["last"])
        oi_usd = float(o.get("oiUsd") or 0) or float(o.get("oiCcy") or 0) * price
        chg = None
        try:  # OKX's hourly open interest in USD for the whole coin, newest first
            h = await self._get(self.okx + "/api/v5/rubik/stat/contracts/open-interest-volume", {"ccy": sym.removesuffix("USDT"), "period": "1H"})
            rows = h.get("data") or []
            if len(rows) > 24 and float(rows[24][1]) > 0:
                chg = round(float(rows[0][1]) / float(rows[24][1]) - 1, 4)
        except Exception:
            pass
        return {"source": "OKX", "price": price, "funding": float(f["fundingRate"]), "next_funding": int(f["fundingTime"]),
                "oi_usd": round(oi_usd, 2), "oi_chg_24h": chg}

    async def _liqs(self, sym: str) -> dict | None:
        inst = okx_inst(sym)
        if inst not in self.ct_val:
            d = await self._get(self.okx + "/api/v5/public/instruments", {"instType": "SWAP", "instId": inst})
            self.ct_val[inst] = float(d["data"][0]["ctVal"])
        d = await self._get(self.okx + "/api/v5/public/liquidation-orders",
                            {"instType": "SWAP", "uly": f"{sym.removesuffix('USDT')}-USDT", "state": "filled", "limit": 100})
        return parse_okx_liqs(d, self.ct_val[inst], int(time.time() * 1000))

    async def get(self, sym: str) -> dict:
        now = time.time()
        hit = self.cache.get(sym)
        if hit and now - hit[0] < TTL:
            return hit[1]
        lock = self.locks.setdefault(sym, asyncio.Lock())
        async with lock:
            hit = self.cache.get(sym)
            if hit and time.time() - hit[0] < TTL:
                return hit[1]
            out: dict = {"symbol": sym, "time": int(now * 1000)}
            errs = []
            order = [self._okx] if now < self.binance_blocked_until else [self._binance, self._okx]
            for fn in order:
                try:
                    out.update(await fn(sym))
                    break
                except PermissionError:
                    self.binance_blocked_until = time.time() + BLOCK_SEC
                    errs.append("Binance refuses this server")
                except Exception as e:
                    errs.append(f"{'Binance' if fn == self._binance else 'OKX'}: {str(e)[:80] or type(e).__name__}")
            try:
                out["liquidations"] = await self._liqs(sym)
                out["liq_source"] = "OKX"
            except Exception as e:
                out["liquidations"] = None
                errs.append(f"liquidations: {str(e)[:80] or type(e).__name__}")
            if "price" in out:
                out["ladder"] = ladder(out["price"])
            else:
                out["error"] = "Futures data is not reachable right now (" + "; ".join(errs) + "). Try again in a minute."
            self.cache[sym] = (time.time(), out)
            return out
