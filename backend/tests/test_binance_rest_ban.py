"""A Binance ban (418 / long 429) is remembered: no request is sent during it, spot data falls back to the mirror."""
from __future__ import annotations

import aiohttp
import pytest
from aiohttp import web

from flowradar.binance_rest import BinanceBusy, BinanceREST


async def server(status_first: int, retry_after: str):
    hits = {"n": 0}

    async def klines(r):
        hits["n"] += 1
        if hits["n"] == 1:
            return web.json_response({"code": -1003, "msg": "banned"}, status=status_first, headers={"Retry-After": retry_after})
        return web.json_response([[1, "1", "1", "1", "1", "1", 2, "1", 1, "1", "1", "0"]])

    app = web.Application()
    app.router.add_get("/api/v3/klines", klines)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    return runner, f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}", hits


async def test_a_ban_is_remembered_and_nothing_is_sent_during_it():
    BinanceREST.banned_until.clear()
    runner, base, hits = await server(418, "3229")
    try:
        async with aiohttp.ClientSession() as s:
            rest = BinanceREST(s, base, mirror="")
            with pytest.raises(BinanceBusy):
                await rest.get("/api/v3/klines", {"symbol": "BTCUSDT"})
            assert 3000 < rest.busy_for() <= 3229
            with pytest.raises(BinanceBusy):
                await rest.get("/api/v3/klines", {"symbol": "BTCUSDT"})
            assert hits["n"] == 1  # the second call never reached Binance
    finally:
        BinanceREST.banned_until.clear()
        await runner.cleanup()


async def test_spot_data_falls_back_to_the_mirror_during_a_ban():
    BinanceREST.banned_until.clear()
    runner, base, hits = await server(418, "3229")
    mrunner, mirror, mhits = await server(200, "0")
    try:
        async with aiohttp.ClientSession() as s:
            rest = BinanceREST(s, base, mirror=mirror)
            rows = await rest.get("/api/v3/klines", {"symbol": "BTCUSDT"})
            assert rows and hits["n"] == 1 and mhits["n"] == 1  # banned on the main host, answered by the mirror
            await rest.get("/api/v3/klines", {"symbol": "BTCUSDT"})
            assert hits["n"] == 1 and mhits["n"] == 2  # no more requests to the banned host
    finally:
        BinanceREST.banned_until.clear()
        await mrunner.cleanup()
        await runner.cleanup()
