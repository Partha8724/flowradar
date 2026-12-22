"""Today's real buy / sell totals for every coin, straight from Binance daily candles.

Binance candles include "taker buy quote volume" = money spent by aggressive BUYERS.
So for today's 1d candle (it starts 00:00 UTC = 05:30 IST):
    bought = taker buy quote volume
    sold   = total quote volume - bought
This is exact exchange data and does not depend on when FlowRadar was started.
"""
from __future__ import annotations

import asyncio
import logging
import time

from .binance_rest import BinanceREST

log = logging.getLogger("flowradar.today")

KLINE_PATH = {"spot": "/api/v3/klines", "futures": "/fapi/v1/klines"}
INTERVALS = {"1m", "3m", "5m", "15m", "30m", "1h", "2h", "4h", "1d"}


def parse_kline(k: list) -> dict:
    """[openTime, open, high, low, close, volume, closeTime, quoteVol, trades, takerBuyBase, takerBuyQuote, _]"""
    o, h, l, c = float(k[1]), float(k[2]), float(k[3]), float(k[4])
    vol_q = float(k[7])
    buy_q = float(k[10])
    sell_q = max(vol_q - buy_q, 0.0)
    vol_b = float(k[5])
    buy_b = float(k[9])
    return {
        "t": int(k[0]) // 1000,
        "o": o, "h": h, "l": l, "c": c,
        "vol_q": vol_q, "buy_q": buy_q, "sell_q": sell_q,
        "vol_b": vol_b, "buy_b": buy_b, "sell_b": max(vol_b - buy_b, 0.0),
        "trades": int(k[8]),
    }


def today_row(k: dict) -> dict:
    total = k["vol_q"]
    return {
        "open": k["o"], "high": k["h"], "low": k["l"], "price": k["c"],
        "chg_pct": round((k["c"] - k["o"]) / k["o"] * 100, 2) if k["o"] else 0.0,
        "range_pct": round((k["h"] - k["l"]) / k["l"] * 100, 2) if k["l"] else 0.0,
        "volume_usd": round(total),
        "buy_usd": round(k["buy_q"]),
        "sell_usd": round(k["sell_q"]),
        "net_usd": round(k["buy_q"] - k["sell_q"]),
        "buy_pct": round(k["buy_q"] / total * 100, 1) if total else 50.0,
        "buy_qty": k["buy_b"], "sell_qty": k["sell_b"],
        "trades": k["trades"],
    }


class TodayPoller:
    """Refreshes today's candle for every tracked coin every `every_sec` seconds."""

    def __init__(self, market: str, rest: BinanceREST, every_sec: int = 30, concurrency: int = 4) -> None:
        self.market = market
        self.rest = rest
        self.every = every_sec
        self.sem = asyncio.Semaphore(concurrency)
        self.data: dict[str, dict] = {}
        self.updated_at = 0.0

    async def _one(self, sym: str) -> None:
        async with self.sem:
            try:
                ks = await self.rest.get(KLINE_PATH[self.market], {"symbol": sym, "interval": "1d", "limit": 1}, retries=2)
                if ks:
                    self.data[sym] = today_row(parse_kline(ks[-1]))
            except Exception as e:
                log.debug("today %s %s failed: %s", self.market, sym, e)

    async def run(self, symbols_fn) -> None:  # type: ignore[no-untyped-def]
        while True:
            syms = list(symbols_fn())
            if not syms:
                await asyncio.sleep(1)  # universe not loaded yet
                continue
            if syms:
                await asyncio.gather(*(self._one(s) for s in syms))
                for s in [s for s in self.data if s not in syms]:
                    del self.data[s]
                self.updated_at = time.time()
            await asyncio.sleep(self.every)


class KlineCache:
    """Short cache in front of Binance klines so many viewers don't multiply requests."""

    def __init__(self, rest: dict[str, BinanceREST], ttl: float = 3.0) -> None:
        self.rest = rest
        self.ttl = ttl
        self._c: dict[tuple, tuple[float, list]] = {}

    async def get(self, market: str, sym: str, interval: str, limit: int, end: int = 0) -> list[list]:
        """The newest `limit` candles, or with `end` (unix seconds) the `limit` candles up to that time (bar replay)."""
        key = (market, sym, interval, limit, end)
        hit = self._c.get(key)
        # past candles don't change: a replay's pages are kept a minute
        if hit and time.time() - hit[0] < (60.0 if end else self.ttl):
            return hit[1]
        params: dict = {"symbol": sym, "interval": interval, "limit": limit}
        if end:
            params["endTime"] = end * 1000
        ks = await self.rest[market].get(KLINE_PATH[market], params, retries=2)
        out = []
        for k in ks:
            p = parse_kline(k)
            out.append([p["t"], p["o"], p["h"], p["l"], p["c"], round(p["vol_q"]), round(p["buy_q"])])
        self._c[key] = (time.time(), out)
        if len(self._c) > 500:
            self._c.clear()
        return out
