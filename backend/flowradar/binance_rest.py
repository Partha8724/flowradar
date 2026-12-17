"""Small REST client for Binance public endpoints with rate-limit respect."""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any
from urllib.parse import urlparse

import aiohttp

from .util import loads

log = logging.getLogger("flowradar.rest")


class BinanceBlocked(RuntimeError):
    """Binance refuses this server's location (HTTP 451 / 403)."""


class BinanceBusy(RuntimeError):
    """Binance asked us to wait a long time (HTTP 418/429) - often a shared cloud IP that others overused."""


# Binance's public market-data mirror (spot only). It has its own limits, so it keeps working while
# api.binance.com is refusing this server for a while.
SPOT_MIRROR = "https://data-api.binance.vision"


class BinanceREST:
    """Respects Binance's 429 / 418 responses and used-weight headers.

    - A long "wait" (418, or 429 with a long Retry-After) is REMEMBERED for that host: until it ends, no request is
      sent there at all. Asking again during a ban makes Binance ban for longer.
    - Spot market data falls back to Binance's data mirror (data-api.binance.vision) while api.binance.com waits.
    - Every client of one host shares the same budget (used-weight header), and slows down well before the limit,
      because a shared cloud address also carries other apps' requests.
    """

    banned_until: dict[str, float] = {}  # host -> time the ban ends (shared by every client in this process)
    weight: dict[str, int] = {}  # host -> last used-weight Binance reported

    def __init__(self, session: aiohttp.ClientSession, base_url: str, weight_soft_limit: int = 2400, mirror: str | None = None):
        self.session = session
        self.base = base_url.rstrip("/")
        self.weight_soft_limit = weight_soft_limit
        self._lock = asyncio.Lock()
        self.used_weight = 0
        host = urlparse(self.base).netloc
        self.mirror = mirror if mirror is not None else (SPOT_MIRROR if host == "api.binance.com" else None)

    @staticmethod
    def _host(base: str) -> str:
        return urlparse(base).netloc

    def busy_for(self, base: str | None = None) -> float:
        """Seconds Binance still wants us to wait on this host (0 = free)."""
        return max(0.0, self.banned_until.get(self._host(base or self.base), 0.0) - time.time())

    def _pick(self, path: str) -> str:
        if self.busy_for() <= 0:
            return self.base
        if self.mirror and path.startswith("/api/v3/") and self.busy_for(self.mirror) <= 0:
            return self.mirror
        wait = int(self.busy_for())
        raise BinanceBusy(f"Binance is temporarily refusing this server's internet address (wait {wait}s). "
                          "On shared cloud servers other apps can cause this. FlowRadar waits instead of asking again.")

    async def get(self, path: str, params: dict[str, Any] | None = None, retries: int = 5) -> Any:
        delay = 1.0
        last_err = "no answer"
        for attempt in range(retries):
            base = self._pick(path)
            host = self._host(base)
            async with self._lock:
                if self.weight.get(host, 0) > self.weight_soft_limit:
                    pause = 61 - time.time() % 60  # Binance's weight resets each minute
                    log.warning("REST weight %s near the limit on %s, pausing %.0fs", self.weight.get(host), host, pause)
                    await asyncio.sleep(pause)
                    self.weight[host] = 0
            try:
                async with self.session.get(base + path, params=params, timeout=aiohttp.ClientTimeout(total=12)) as r:
                    w = r.headers.get("X-MBX-USED-WEIGHT-1M") or r.headers.get("X-MBX-USED-WEIGHT-1m")
                    if w and w.isdigit():
                        self.used_weight = self.weight[host] = int(w)
                    if r.status in (418, 429):
                        retry_after = int(r.headers.get("Retry-After", "30") or 30)
                        log.error("Binance rate limit (%s) on %s%s, Retry-After %ss", r.status, host, path, retry_after)
                        self.banned_until[host] = time.time() + retry_after  # remember: never ask during the wait
                        if retry_after > 30 or r.status == 418:
                            if self.mirror and base != self.mirror and path.startswith("/api/v3/"):
                                continue  # try the mirror right away
                            raise BinanceBusy(
                                f"Binance is temporarily refusing this server's internet address (HTTP {r.status}, "
                                f"wait {retry_after}s). On shared cloud servers other apps can cause this."
                            )
                        await asyncio.sleep(retry_after)
                        continue
                    if r.status in (451, 403):
                        body = (await r.text())[:200]
                        raise BinanceBlocked(
                            f"Binance blocks this server's location (HTTP {r.status}). "
                            "Run FlowRadar in another region (Singapore/Frankfurt/India), not the USA. "
                            f"Binance said: {body}"
                        )
                    if r.status >= 500:
                        raise aiohttp.ClientResponseError(r.request_info, r.history, status=r.status)
                    r.raise_for_status()
                    return loads(await r.read())
            except (aiohttp.ClientError, asyncio.TimeoutError) as e:
                last_err = f"{type(e).__name__}: {e}"[:160] or type(e).__name__
                log.warning("GET %s%s failed (%s), attempt %d", base, path, e, attempt + 1)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 30)
        raise RuntimeError(f"cannot reach {self.base} ({last_err}) - Binance may be blocking this server's location")
