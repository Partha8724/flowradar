"""End-to-end: run FlowRadar against a local stand-in that speaks Binance's REST/WS formats.

This only exists for automated testing - the real app always connects to Binance.
"""
import asyncio
import time

import aiohttp
import pytest
from aiohttp import web

from flowradar.config import Settings
from flowradar.server import build_app
from flowradar.util import dumps, loads

pytestmark = pytest.mark.asyncio

SYMS = ["BTCUSDT", "ETHUSDT", "SOLUSDT"]


def exchange_info(futures=False):
    out = []
    for s in SYMS + (["XAUUSDT"] if futures else []):
        out.append({"symbol": s, "baseAsset": s[:-4], "quoteAsset": "USDT", "status": "TRADING",
                    "contractType": "PERPETUAL", "filters": [{"filterType": "PRICE_FILTER", "tickSize": "0.1"}]})
    return {"symbols": out}


def tickers(futures=False):
    v = {"BTCUSDT": 5e9, "ETHUSDT": 3e9, "SOLUSDT": 1e9, "XAUUSDT": 2e8}
    return [{"symbol": s, "quoteVolume": str(q)} for s, q in v.items() if futures or s != "XAUUSDT"]


async def start_fake_binance():
    state = {"ws": []}

    async def spot_info(r):
        return web.json_response(exchange_info())

    async def spot_tick(r):
        return web.json_response(tickers())

    async def fut_info(r):
        return web.json_response(exchange_info(True))

    async def fut_tick(r):
        return web.json_response(tickers(True))

    async def depth(r):
        return web.json_response({"lastUpdateId": 1000, "bids": [["99.0", "5"], ["98.0", "1"]], "asks": [["101.0", "2"], ["102.0", "40"]]})

    async def klines(r):
        n = int(r.query.get("limit", "1"))
        last = int(r.query["endTime"]) // 60_000 * 60_000 if "endTime" in r.query else 1_700_000_000_000 + (n - 1) * 60_000
        first = last - (n - 1) * 60_000
        return web.json_response([[first + i * 60_000, "100", "101", "99", "100.5", "1000", 0, "100000", 50, "600", "60000", "0"] for i in range(n)])

    async def ws(r):
        w = web.WebSocketResponse()
        await w.prepare(r)
        streams = set((r.query.get("streams") or "").split("/")) - {""}
        state["ws"].append((r.path, streams))

        async def pump():
            uid = 1001
            t0 = int(time.time() * 1000)
            for i in range(40):
                for s in list(streams):
                    sym = s.split("@")[0].upper()
                    if s.endswith("@aggTrade"):
                        # one big buy, then small sells
                        q = "5000" if i == 0 else "1"
                        await w.send_str(dumps({"stream": s, "data": {"e": "aggTrade", "s": sym, "p": "100.0", "q": q, "T": t0 + i * 50, "m": i % 2 == 1}}))
                    elif "@depth20" in s:
                        await w.send_str(dumps({"stream": s, "data": {"lastUpdateId": 5, "bids": [["99.5", "3"], ["99.0", "1"]], "asks": [["100.5", "1"], ["101.0", "30"]]}}))
                    elif s == "!miniTicker@arr":
                        await w.send_str(dumps({"stream": s, "data": [{"s": x, "c": "100", "o": "90", "q": "8640000"} for x in SYMS]}))
                await asyncio.sleep(0.05)

        async def send_diffs(names):
            for s in names:
                if s.endswith("@depth@100ms"):
                    sym = s.split("@")[0].upper()
                    for k in range(3):
                        U = 1000 + k * 2
                        await w.send_str(dumps({"stream": s, "data": {"e": "depthUpdate", "E": 1, "s": sym, "U": U, "u": U + 1, "pu": U - 1, "b": [["99.0", str(6 + k)]], "a": []}}))

        async def controls():
            await send_diffs(list(streams))
            async for m in w:
                if m.type == aiohttp.WSMsgType.TEXT:
                    d = loads(m.data)
                    await w.send_str(dumps({"result": None, "id": d.get("id")}))
                    if d.get("method") == "SUBSCRIBE":
                        streams.update(d["params"])
                        await send_diffs(d["params"])

        await asyncio.gather(pump(), controls())
        return w

    app = web.Application()
    app.router.add_get("/api/v3/exchangeInfo", spot_info)
    app.router.add_get("/api/v3/ticker/24hr", spot_tick)
    app.router.add_get("/api/v3/depth", depth)
    app.router.add_get("/fapi/v1/exchangeInfo", fut_info)
    app.router.add_get("/fapi/v1/ticker/24hr", fut_tick)
    app.router.add_get("/fapi/v1/depth", depth)
    app.router.add_get("/api/v3/klines", klines)
    app.router.add_get("/fapi/v1/klines", klines)
    app.router.add_get("/stream", ws)
    app.router.add_get("/public/stream", ws)
    app.router.add_get("/market/stream", ws)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    return runner, port, state


async def test_full_pipeline(tmp_path):
    runner, port, state = await start_fake_binance()
    base = f"http://127.0.0.1:{port}"
    wsb = f"ws://127.0.0.1:{port}"
    cfg = Settings()
    cfg.spot_rest = cfg.futures_rest = base
    cfg.spot_ws = wsb
    cfg.futures_ws_public = wsb + "/public"
    cfg.futures_ws_market = wsb + "/market"
    cfg.focus_spot = ["BTCUSDT"]
    cfg.focus_futures = ["XAUUSDT"]
    cfg.web_dist = str(tmp_path)
    cfg.mt5_token = "secret"
    cfg.whale_min_usd = 100_000
    cfg.whale_max_usd = 100_000

    app = build_app(cfg)
    r2 = web.AppRunner(app)
    await r2.setup()
    site = web.TCPSite(r2, "127.0.0.1", 0)
    await site.start()
    aport = site._server.sockets[0].getsockname()[1]
    api = f"http://127.0.0.1:{aport}"
    try:
        async with aiohttp.ClientSession() as s:
            await asyncio.sleep(3.5)
            h = await (await s.get(api + "/api/health")).json()
            assert h["ok"], h
            sc = await (await s.get(api + "/api/scanner?market=spot&window=1m")).json()
            syms = {r["symbol"] for r in sc["rows"]}
            assert syms == set(SYMS)
            btc = next(r for r in sc["rows"] if r["symbol"] == "BTCUSDT")
            assert btc["buy_usd"] >= 500_000 and btc["whale_buys"] == 1
            assert btc["buy_qty"] >= 5000 and set(btc["tf"]) == {"1m", "5m", "15m", "1h"}
            assert btc["tf"]["1m"]["bq"] >= 5000 and btc["popular"] is True
            assert btc["book"]["ask_wall"]["price"] == 101.0
            fut = await (await s.get(api + "/api/scanner?market=futures&window=1m")).json()
            assert "XAUUSDT" in {r["symbol"] for r in fut["rows"]}
            # futures streams are routed: trades on /market, depth on /public
            paths = {p for p, _ in state["ws"]}
            assert {"/stream", "/public/stream", "/market/stream"} <= paths
            # full order book synced via snapshot + diff events
            d = await (await s.get(api + "/api/symbol/spot/BTCUSDT")).json()
            assert d["book"] and d["book"]["full"], d
            assert d["book"]["bids"][0][0] == 99.0
            td = await (await s.get(api + "/api/today?market=spot")).json()
            assert {r["symbol"] for r in td["rows"]} == set(SYMS)
            assert td["rows"][0]["buy_usd"] == 60000 and td["rows"][0]["sell_usd"] == 40000
            kl = await (await s.get(api + "/api/klines/spot/BTCUSDT?interval=1m&limit=50")).json()
            assert len(kl["candles"]) == 50 and kl["candles"][0][6] == 60000
            assert (await s.get(api + "/api/klines/spot/BTCUSDT?interval=7m")).status == 400
            # bar replay: candles up to a past time
            old = await (await s.get(api + "/api/klines/spot/BTCUSDT?interval=1m&limit=20&end=1690000000")).json()
            assert len(old["candles"]) == 20 and old["candles"][-1][0] == 1_690_000_000 // 60 * 60
            assert (await s.get(api + "/api/klines/spot/BTCUSDT?interval=1m&end=soon")).status == 400
            wh = await (await s.get(api + "/api/whales")).json()
            assert any(w["symbol"] == "BTCUSDT" and w["side"] == "BUY" for w in wh["items"])

            # live websocket client
            async with s.ws_connect(api.replace("http", "ws") + "/ws") as ws:
                await ws.send_str(dumps({"op": "scanner", "market": "spot", "window": "5m"}))
                await ws.send_str(dumps({"op": "focus", "market": "spot", "symbol": "BTCUSDT"}))
                await ws.send_str(dumps({"op": "metals", "on": True}))
                await ws.send_str(dumps({"op": "today", "market": "spot"}))
                seen = set()
                deadline = time.time() + 5
                while time.time() < deadline and not {"hello", "scanner", "focus_init", "focus", "metals", "today", "bigorders"} <= seen:
                    m = await ws.receive(timeout=5)
                    seen.add(loads(m.data)["type"])
                assert {"hello", "scanner", "focus_init", "focus", "metals", "today", "bigorders"} <= seen, seen

            # MT5 bridge: bad token refused, good token accepted
            r = await s.get(api + "/ingest/mt5?token=nope")
            assert r.status == 401
            async with s.ws_connect(api.replace("http", "ws") + "/ingest/mt5?token=secret") as b:
                await b.send_str(dumps({"type": "hello", "broker": "Test", "symbols": {"XAUUSD": "XAUUSD.m"}}))
                await b.send_str(dumps({"type": "ticks", "items": [{"symbol": "XAUUSD", "bid": 99.8, "ask": 100.2, "time_msc": int(time.time() * 1000), "flags": 6}]}))
                await asyncio.sleep(0.3)
                m = await (await s.get(api + "/api/metals")).json()
                assert m["symbols"]["XAUUSD"]["mid"] == 100.0
                pair = next(p for p in m["pairs"] if p["mt5"] == "XAUUSD")
                assert pair["basis"] == pytest.approx(0.0)
    finally:
        await r2.cleanup()
        await runner.cleanup()
