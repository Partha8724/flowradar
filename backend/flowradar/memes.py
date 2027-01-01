"""Bounded, on-demand GeckoTerminal snapshots. No wallet or execution access."""
import asyncio
import math
import re
import time
from collections import deque
from datetime import datetime

import aiohttp
from aiohttp import web

ROOT = "https://api.geckoterminal.com/api/v2/networks/solana"
KEY = re.compile("[1-9A-HJ-NP-Za-km-z]{32,44}")
VENUES = {"pumpfun": "Pump.fun", "pumpswap": "PumpSwap"}


def venue(s):
    return VENUES.get(re.sub("[^a-z]", "", s.lower()))


def num(x):
    try:
        v = float(x)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError, OverflowError):
        return None


def pool(row):
    a, r = row["attributes"], row["relationships"]
    dex = venue(r["dex"]["data"]["id"])
    mint = r["base_token"]["data"]["id"].removeprefix("solana_")
    addr = a["address"]
    if not dex or not KEY.fullmatch(addr) or not KEY.fullmatch(mint):
        return
    changes = a.get("price_change_percentage") or {}
    return dict(id=addr, mint=mint, dex=dex, pair=a["name"][:60],
                price=num(a.get("base_token_price_usd")), cap=num(a.get("market_cap_usd")),
                fdv=num(a.get("fdv_usd")), liquidity=num(a.get("reserve_in_usd")),
                volume=num((a.get("volume_usd") or {}).get("h24")),
                created=a.get("pool_created_at"), day=num(changes.get("h24")),
                hour=num(changes.get("h1")), five=num(changes.get("m5")))


def swap(row):
    a = row["attributes"]
    side = a["kind"]
    if side not in ("buy", "sell"):
        return
    price = num(a.get("price_to_in_usd" if side == "buy" else "price_from_in_usd"))
    usd = num(a.get("volume_in_usd"))
    stamp = int(datetime.fromisoformat(a["block_timestamp"].replace("Z", "+00:00")).timestamp())
    if (price or 0) > 0 and (usd or 0) > 0:
        return dict(id=row["id"], tx=a["tx_hash"], wallet=a.get("tx_from_address"),
                    side=side, usd=usd, price=price, time=stamp)


def clean(rows, convert):
    valid = {}
    for row in rows:
        try:
            item = convert(row)
            if item:
                valid[item["id"]] = item
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
            continue
    return list(valid.values())


class MemeFeed:
    def __init__(self, session):
        self.session = session
        self.cache = {}
        self.pending = {}
        self.calls = deque()

    async def fetch(self, path, ttl):
        now = time.monotonic()
        old = self.cache.get(path)
        if old and now - old[0] < ttl:
            return old[1:]
        while self.calls and self.calls[0] < now - 60:
            self.calls.popleft()
        waiter = self.pending.get(path)
        if waiter:
            await waiter.wait()
            return self.cache[path][1:] if path in self.cache and self.cache[path][0] > now - ttl else None
        if len(self.calls) >= 26:
            return None
        self.pending[path] = asyncio.Event()
        self.calls.append(now)
        try:
            async with self.session.get(ROOT + path, timeout=aiohttp.ClientTimeout(total=6),
                                        allow_redirects=False) as res:
                res.raise_for_status()
                data = (await res.json())["data"]
                if not isinstance(data, dict if "/ohlcv/" in path else list):
                    return None
                if len(self.cache) >= 100:
                    self.cache.pop(next(iter(self.cache)))
                self.cache[path] = (now, data, int(time.time()))
                return self.cache[path][1:]
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, KeyError, TypeError):
            return None
        finally:
            self.pending.pop(path).set()

    async def handle(self, request):
        q = request.query
        addr, mint = q.get("pool", ""), q.get("mint", "")
        if any(x and not KEY.fullmatch(x) for x in (addr, mint)):
            raise web.HTTPBadRequest()
        if addr:
            t, c = await asyncio.gather(self.fetch(f"/pools/{addr}/trades", 10),
                                        self.fetch(f"/pools/{addr}/ohlcv/minute?aggregate=1&limit=240", 30))
            bars = {}
            if c and isinstance(c[0], dict):
                for bar in c[0].get("attributes", {}).get("ohlcv_list", []) or []:
                    if isinstance(bar, list) and len(bar) >= 5 and all((num(x) or 0) > 0 for x in bar[:5]):
                        bars[int(float(bar[0]))] = list(map(float, bar[1:5]))
            swaps = clean(t[0], swap) if t else []
            derived = not bars and bool(swaps)
            if derived:
                # Most recent first in the feed. Preserve source order for ties.
                for trade in sorted(reversed(swaps), key=lambda x: x["time"]):
                    minute = trade["time"] // 60 * 60
                    price = trade["price"]
                    candle = bars.setdefault(minute, [price] * 4)
                    candle[1] = max(candle[1], price)
                    candle[2] = min(candle[2], price)
                    candle[3] = price
            return web.json_response(dict(derived=derived, trades=sorted(swaps, key=lambda a: -a["time"]),
                bars=[[k, *bars[k]] for k in sorted(bars)], tape=t[1] if t else None,
                chart=t[1] if derived else c[1] if c else None))
        if mint:
            paths = [f"/tokens/{mint}/pools"]
        else:
            dexes = await self.fetch("/dexes", 3600)
            ids = {venue(d["id"]): d["id"] for d in dexes[0] if venue(d["id"])} if dexes else {}
            paths = ["/dexes/" + ids.get(v, k) + "/pools" for k, v in
                     (("pump-fun", "Pump.fun"), ("pumpswap", "PumpSwap"))]
            paths += ["/new_pools", "/trending_pools"]
        batches = await asyncio.gather(*(self.fetch(p, 60) for p in paths))
        good = [b for b in batches if b]
        if not good:
            return web.json_response({"error": "Pool feed unavailable. Retrying."}, status=503)
        items = clean([row for b in good for row in b[0]], pool)
        return web.json_response(dict(pools=[p for p in items if not mint or p["mint"] == mint],
            partial=len(good) < len(paths), fetched=min(b[1] for b in good)))
