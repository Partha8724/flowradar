"""Candle history with backups: Binance first, then OKX, then Gate.io, then Coinbase (USD pairs).

Binance often refuses shared cloud addresses (HTTP 418/429, "wait 3000 s"). The signals and strategy pages only need
public price history, which other big exchanges publish too, so they keep working when Binance says no.

Every source is turned into one row format, oldest first, closed candles only:
    [open_time_ms, open, high, low, close, base_volume, quote_volume, taker_buy_quote]
taker_buy_quote (how much of the candle was bought at market) only exists on Binance; the backups give -1 (unknown).
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

import aiohttp

log = logging.getLogger("flowradar.candles")

STEP_MS = {"1m": 60_000, "5m": 300_000, "15m": 900_000, "1h": 3_600_000, "4h": 14_400_000, "1d": 86_400_000}
OKX = "https://www.okx.com"
GATE = "https://api.gateio.ws"
COINBASE = "https://api.exchange.coinbase.com"
COINBASE_GRAN = {"1m": 60, "5m": 300, "15m": 900, "1h": 3600, "1d": 86400}  # no 4h on Coinbase
OKX_BAR = {"1m": "1m", "5m": "5m", "15m": "15m", "1h": "1H", "4h": "4H", "1d": "1Dutc"}  # 1Dutc: days start 00:00 UTC
UNKNOWN = -1.0


class NoHistory(RuntimeError):
    """No source could give this coin's candles right now."""


def _clean(rows: list[list[float]], interval: str, now_ms: float, start_ms: int | None, limit: int | None) -> list[list[float]]:
    step = STEP_MS[interval]
    seen: dict[int, list[float]] = {}
    for r in rows:
        t = int(r[0])
        if t + step <= now_ms and (start_ms is None or t >= start_ms) and r[4] > 0:
            seen[t] = r
    out = [seen[t] for t in sorted(seen)]
    return out[-limit:] if limit else out


class CandleFeed:
    def __init__(self, rest: Any, session: aiohttp.ClientSession | None = None, backups: tuple[str, ...] = ("okx", "gate", "coinbase")) -> None:
        self.rest = rest  # BinanceREST (or None)
        self.session = session or getattr(rest, "session", None)
        self.backups = backups
        self.last_source = ""
        self.last_errors: dict[str, str] = {}

    async def klines(self, symbol: str, interval: str, *, limit: int | None = None, start_ms: int | None = None) -> list[list[float]]:
        """Closed candles, oldest first. Give limit (the newest N) or start_ms (everything since then)."""
        errors: dict[str, str] = {}
        for name in (("binance",) if self.rest is not None else ()) + self.backups:
            try:
                rows = await getattr(self, f"_{name}")(symbol, interval, limit, start_ms)
            except asyncio.CancelledError:
                raise
            except Exception as e:  # this source failed: try the next one
                errors[name] = str(e)[:160] or type(e).__name__
                continue
            # the source answered (an unknown coin is an error on every source, so an empty answer means "nothing new yet")
            self.last_source = name
            self.last_errors = errors
            return rows
        self.last_errors = errors
        raise NoHistory("; ".join(f"{k}: {v}" for k, v in errors.items()))

    async def _json(self, url: str, params: dict[str, Any]) -> Any:
        assert self.session is not None
        async with self.session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=15)) as r:
            if r.status != 200:
                raise RuntimeError(f"HTTP {r.status}")
            return await r.json(content_type=None)

    # ---------- Binance ----------
    async def _binance(self, symbol: str, interval: str, limit: int | None, start_ms: int | None) -> list[list[float]]:
        now = time.time() * 1000
        out: list[list[float]] = []
        t = start_ms
        while True:
            params: dict[str, Any] = {"symbol": symbol, "interval": interval, "limit": min(limit or 1000, 1000)}
            if t is not None:
                params["startTime"] = t
            rows = await self.rest.get("/api/v3/klines", params, retries=2)
            if not rows:
                break
            for r in rows:
                qv = float(r[7]) if len(r) > 7 else float(r[5]) * float(r[4])
                tb = float(r[10]) if len(r) > 10 else UNKNOWN
                out.append([int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5]), qv, tb])
            last = int(rows[-1][0])
            if t is None or len(rows) < 1000 or (t is not None and last + 1 <= t):  # done, or a source that ignores startTime
                break
            t = last + 1
            await asyncio.sleep(1.0)  # history downloads go slowly: the server's address is shared
        return _clean(out, interval, now, start_ms, limit)

    # ---------- OKX: /api/v5/market/history-candles, newest first, 100 per page, "after" = older than ----------
    async def _okx(self, symbol: str, interval: str, limit: int | None, start_ms: int | None) -> list[list[float]]:
        if not symbol.endswith("USDT") or interval not in OKX_BAR:
            return []
        now = time.time() * 1000
        inst = f"{symbol[:-4]}-USDT"
        out: list[list[float]] = []
        after: int | None = None
        want = (limit or 0) + 2
        for _ in range(400):  # at most 40,000 candles
            params: dict[str, Any] = {"instId": inst, "bar": OKX_BAR[interval], "limit": 100}
            if after is not None:
                params["after"] = after
            d = await self._json(OKX + "/api/v5/market/history-candles", params)
            if str(d.get("code")) != "0":
                raise RuntimeError(f"OKX {d.get('code')}: {d.get('msg')}")
            rows = d.get("data") or []
            if not rows:
                break
            for r in rows:
                if str(r[8]) != "1":  # the candle that is still open
                    continue
                qv = float(r[7]) if len(r) > 7 and r[7] not in ("", None) else float(r[6])
                out.append([int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5]), qv, UNKNOWN])
            oldest = int(rows[-1][0])
            if (limit and len(out) >= want) or (start_ms is not None and oldest <= start_ms) or len(rows) < 100:
                break
            if after is not None and oldest >= after:
                break  # not going further back: stop, never loop
            after = oldest
            await asyncio.sleep(0.15)  # OKX allows 20 requests per 2 seconds here
        return _clean(out, interval, now, start_ms, limit)

    # ---------- Gate.io: /api/v4/spot/candlesticks, oldest first, at most 1000 per call and 10,000 back ----------
    async def _gate(self, symbol: str, interval: str, limit: int | None, start_ms: int | None) -> list[list[float]]:
        if not symbol.endswith("USDT") or interval not in STEP_MS:
            return []
        now = time.time() * 1000
        step_s = STEP_MS[interval] // 1000
        pair = f"{symbol[:-4]}_USDT"
        if start_ms is None:
            frm = int(now // 1000) - step_s * ((limit or 500) + 2)
        else:
            frm = max(start_ms // 1000, int(now // 1000) - step_s * 9990)  # Gate keeps 10,000 candles back
        out: list[list[float]] = []
        while frm < now // 1000:
            to = min(frm + step_s * 999, int(now // 1000))
            rows = await self._json(GATE + "/api/v4/spot/candlesticks", {"currency_pair": pair, "interval": interval, "from": frm, "to": to})
            if isinstance(rows, dict):
                raise RuntimeError(f"Gate {rows.get('label')}: {rows.get('message')}")
            for r in rows:
                # [time s, quote volume, close, high, low, open, base volume, window closed]
                out.append([int(r[0]) * 1000, float(r[5]), float(r[3]), float(r[4]), float(r[2]), float(r[6]), float(r[1]), UNKNOWN])
            frm = to + step_s
            await asyncio.sleep(0.25)
        return _clean(out, interval, now, start_ms, limit)


    # ---------- Coinbase: /products/{BASE}-USD/candles, newest first, 300 per call; [time s, low, high, open, close, volume] ----------
    async def _coinbase(self, symbol: str, interval: str, limit: int | None, start_ms: int | None) -> list[list[float]]:
        if not symbol.endswith("USDT") or interval not in COINBASE_GRAN:
            return []
        now = time.time() * 1000
        g = COINBASE_GRAN[interval]
        prod = f"{symbol[:-4]}-USD"
        end = int(now // 1000)
        stop = (start_ms // 1000) if start_ms is not None else end - g * ((limit or 300) + 2)
        out: list[list[float]] = []
        for _ in range(200):
            start = max(stop, end - g * 300)
            rows = await self._json(COINBASE + f"/products/{prod}/candles", {
                "granularity": g, "start": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(start)),
                "end": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(end))})
            if isinstance(rows, dict):
                raise RuntimeError(f"Coinbase: {rows.get('message')}")
            for r in rows:
                t, lo, hi, op, cl, vol = (float(x) for x in r[:6])
                out.append([int(t) * 1000, op, hi, lo, cl, vol, vol * cl, UNKNOWN])
            if start <= stop or not rows:
                break
            end = start
            await asyncio.sleep(0.35)  # Coinbase allows about 10 public requests a second
        return _clean(out, interval, now, start_ms, limit)
