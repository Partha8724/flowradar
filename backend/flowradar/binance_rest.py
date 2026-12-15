"""Small REST client for Binance public endpoints with rate-limit respect."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

import aiohttp

from .util import loads

log = logging.getLogger("flowradar.rest")


class BinanceBlocked(RuntimeError):
    """Binance refuses this server's location (HTTP 451 / 403)."""


class BinanceBusy(RuntimeError):
    """Binance asked us to wait a long time (HTTP 418/429) - often a shared cloud IP that others overused."""


class BinanceREST:
    """Respects Binance's 429 / 418 responses and used-weight headers."""

    def __init__(self, session: aiohttp.ClientSession, base_url: str, weight_soft_limit: int = 4000):
        self.session = session
        self.base = base_url.rstrip("/")
        self.weight_soft_limit = weight_soft_limit
        self._lock = asyncio.Lock()
        self.used_weight = 0

    async def get(self, path: str, params: dict[str, Any] | None = None, retries: int = 5) -> Any:
        delay = 1.0
        last_err = "no answer"
        for attempt in range(retries):
            async with self._lock:
                if self.used_weight > self.weight_soft_limit:
                    log.warning("REST weight %s near limit on %s, pausing 15s", self.used_weight, self.base)
                    await asyncio.sleep(15)
                    self.used_weight = 0
            try:
                async with self.session.get(self.base + path, params=params, timeout=aiohttp.ClientTimeout(total=12)) as r:
                    w = r.headers.get("X-MBX-USED-WEIGHT-1M") or r.headers.get("X-MBX-USED-WEIGHT-1m")
                    if w and w.isdigit():
                        self.used_weight = int(w)
                    if r.status in (418, 429):
                        retry_after = int(r.headers.get("Retry-After", "30") or 30)
                        log.error("Binance rate limit (%s) on %s, Retry-After %ss", r.status, path, retry_after)
                        if retry_after > 30:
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
                log.warning("GET %s%s failed (%s), attempt %d", self.base, path, e, attempt + 1)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 30)
        raise RuntimeError(f"cannot reach {self.base} ({last_err}) - Binance may be blocking this server's location")
