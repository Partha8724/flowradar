"""Live gold, silver and EUR/USD prices without an MT5 broker, from public exchange prices.

When no MT5 bridge is connected, this feeds the forex page from free public APIs that need no account or key:
  XAUUSD  gold    OKX gold perpetual XAU-USDT-SWAP   (OKX prices it from spot gold, priced in USDT)
  XAGUSD  silver  OKX silver perpetual XAG-USDT-SWAP (from spot silver, priced in USDT)
  EURUSD  euro    Binance spot EUR/USDT              (euro against Tether's dollar, 4 decimals)
They are exchange prices that follow the real markets closely, not a broker's quote: a USDT dollar can sit a
little off the US dollar, and on weekends OKX keeps trading while spot gold is closed. The page says so.
Prices feed the same tables as the MT5 bridge (MetalsState), so bid / ask, today's change, tick activity and the
up-tick share all work. When the MT5 bridge is connected it takes over and this feed pauses.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Any

import aiohttp

from .metals import MetalsState

log = logging.getLogger("flowradar.pricefeed")

OKX = "https://www.okx.com"
POLL_SEC = 4
DAY_OPEN_EVERY_SEC = 600
DAY_OPEN_RETRY_SEC = 60


@dataclass(frozen=True)
class Source:
    symbol: str  # name on the page, as an MT5 broker would call it
    venue: str  # "okx" or "binance"
    ref: str  # the venue's own instrument
    description: str
    digits: int
    point: float


SOURCES = (
    Source("XAUUSD", "okx", "XAU-USDT-SWAP", "Gold, from the OKX gold perpetual (follows spot gold, in USDT)", 2, 0.01),
    Source("XAGUSD", "okx", "XAG-USDT-SWAP", "Silver, from the OKX silver perpetual (follows spot silver, in USDT)", 3, 0.001),
    Source("EURUSD", "binance", "EURUSDT", "Euro / dollar, from Binance EUR/USDT (euro against Tether's dollar)", 4, 0.0001),
)
VENUE_NAMES = {"okx": "OKX", "binance": "Binance"}


def _f(v: Any) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return 0.0
    return x if x == x and x > 0 else 0.0


def okx_tick(src: Source, raw: Any) -> tuple[dict, float] | None:
    """OKX /api/v5/market/ticker answer -> (tick, day open at 00:00 UTC); None when it holds no usable price."""
    data = raw.get("data") if isinstance(raw, dict) else None
    row = data[0] if isinstance(data, list) and data and isinstance(data[0], dict) else None
    if row is None or row.get("instId") != src.ref:
        return None
    bid, ask, last = _f(row.get("bidPx")), _f(row.get("askPx")), _f(row.get("last"))
    if not (bid and ask) and not last:
        return None
    ts = int(_f(row.get("ts"))) or int(time.time() * 1000)
    return {"symbol": src.symbol, "source": src.venue, "bid": bid or last, "ask": ask or last, "last": last, "time_msc": ts}, _f(row.get("sodUtc0"))


def binance_tick(src: Source, book: Any) -> dict | None:
    """Binance /api/v3/ticker/bookTicker answer -> tick; None when it holds no usable price."""
    if not isinstance(book, dict) or book.get("symbol") != src.ref:
        return None
    bid, ask = _f(book.get("bidPrice")), _f(book.get("askPrice"))
    if not (bid and ask):
        return None
    return {"symbol": src.symbol, "source": src.venue, "bid": bid, "ask": ask, "time_msc": int(time.time() * 1000)}


def binance_day_open(src: Source, klines: Any) -> float:
    """Open of today's UTC daily candle (Binance days start at 00:00 UTC)."""
    if isinstance(klines, list) and klines and isinstance(klines[-1], list) and len(klines[-1]) > 1:
        return _f(klines[-1][1])
    return 0.0


class PublicPriceFeed:
    def __init__(self, session: aiohttp.ClientSession, metals: MetalsState, binance: Any | None, okx_url: str = OKX,
                 sources: tuple[Source, ...] = SOURCES) -> None:
        self.session = session
        self.metals = metals
        self.binance = binance  # a BinanceREST for spot (None: no Binance on this server)
        self.okx_url = okx_url.rstrip("/")
        self.sources = tuple(s for s in sources if s.venue != "binance" or binance is not None)
        self.errors: dict[str, str] = {}
        self.last_ok: dict[str, float] = {}
        self._day_open_at: dict[str, float] = {}
        self._described = False

    @property
    def active(self) -> bool:
        if self.metals.bridge_connected:
            self._described = False  # when the bridge leaves, say again where the prices come from
            return False
        return True

    def view(self) -> dict:
        now = time.time()
        live = [s.symbol for s in self.sources if now - self.last_ok.get(s.symbol, 0) < 60]
        return {
            "on": self.active and bool(live),
            "symbols": live,
            "venues": sorted({VENUE_NAMES[s.venue] for s in self.sources if s.symbol in live}),
            "errors": dict(self.errors),
        }

    def _describe(self) -> None:
        items = [{"symbol": s.symbol, "description": s.description, "path": "Metals" if s.symbol.startswith("X") else "Forex",
                  "digits": s.digits, "point": s.point} for s in self.sources]
        self.metals.handle({"type": "info", "items": items})
        self._described = True

    async def _okx(self, src: Source) -> tuple[dict, float] | None:
        async with self.session.get(f"{self.okx_url}/api/v5/market/ticker", params={"instId": src.ref},
                                    timeout=aiohttp.ClientTimeout(total=10)) as r:
            if r.status != 200:
                raise RuntimeError(f"OKX answered HTTP {r.status}")
            return okx_tick(src, await r.json(content_type=None))

    async def _binance(self, src: Source) -> tuple[dict, float] | None:
        tick = binance_tick(src, await self.binance.get("/api/v3/ticker/bookTicker", {"symbol": src.ref}, retries=1))
        day_open = 0.0
        if tick and time.time() - self._day_open_at.get(src.symbol, 0) > DAY_OPEN_EVERY_SEC:
            # the day's open is extra: if it can't be read, the price still goes through and it is tried again later
            self._day_open_at[src.symbol] = time.time()
            try:
                day_open = binance_day_open(src, await self.binance.get(
                    "/api/v3/klines", {"symbol": src.ref, "interval": "1d", "limit": 1}, retries=1))
            except Exception as e:  # noqa: BLE001
                log.warning("%s day open from Binance unavailable: %s", src.symbol, e)
            if not day_open:
                self._day_open_at[src.symbol] = time.time() - DAY_OPEN_EVERY_SEC + DAY_OPEN_RETRY_SEC
        return (tick, day_open) if tick else None

    async def poll_once(self) -> int:
        """Reads every source once and feeds the prices in. Returns how many came back."""
        if not self.active:
            return 0
        if not self._described:
            self._describe()
        got = await asyncio.gather(*((self._okx(s) if s.venue == "okx" else self._binance(s)) for s in self.sources),
                                   return_exceptions=True)
        ticks, infos, n = [], [], 0
        for src, res in zip(self.sources, got):
            if isinstance(res, BaseException) or res is None:
                why = f"{type(res).__name__}: {res}"[:160] if isinstance(res, BaseException) else "no price in the answer"
                if self.errors.get(src.symbol) != why:
                    log.warning("%s price from %s unavailable: %s", src.symbol, VENUE_NAMES[src.venue], why)
                self.errors[src.symbol] = why
                continue
            tick, day_open = res
            ticks.append(tick)
            if day_open:
                infos.append({"symbol": src.symbol, "day_open": day_open})
            self.errors.pop(src.symbol, None)
            self.last_ok[src.symbol] = time.time()
            n += 1
        if infos:
            self.metals.handle({"type": "info", "items": infos})
        if ticks:
            self.metals.handle({"type": "ticks", "items": ticks})
            self.metals.last_seen = 0.0  # "last seen" is about the MT5 bridge only
        return n

    async def run(self) -> None:
        while True:
            try:
                await self.poll_once()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("public price feed")
            await asyncio.sleep(POLL_SEC)
