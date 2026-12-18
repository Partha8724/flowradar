"""Fixes from the code review of steps 2 and 3: the loss guard and spot sells, two orders at once, the record's
chain start, the journal's hedge mode, older positions and long histories, and OKX liquidations over WebSocket."""
from __future__ import annotations

import asyncio
import time

import aiohttp
import pytest
from aiohttp import web

from flowradar.derivs import OkxLiqFeed
from flowradar.journal import build_trips, start_positions
from flowradar.record import GENESIS, SignalRecord, chain_hash
from flowradar.trading import TradeError
from test_trading import KEY, SECRET, fake_exchange, make_cfg, trader  # noqa: F401

NOW = 1_800_000_000_000


# ---------- loss guard ----------
async def test_loss_limit_never_blocks_a_spot_sell(tmp_path):
    runner, base, log, state = await fake_exchange()
    try:
        async with aiohttp.ClientSession() as s:
            t = trader(s, make_cfg(base, trade_log=str(tmp_path / "t.jsonl")))
            await t.start()
            t.guard.set(10, 0)
            t.guard.check("spot", 1000.0)  # the day started at $1000; the account is now $740
            with pytest.raises(TradeError, match="Daily loss limit"):
                await t.place({"market": "spot", "symbol": "XRPUSDT", "side": "BUY", "type": "MARKET", "usd": 20})
            r = await t.place({"market": "spot", "symbol": "XRPUSDT", "side": "SELL", "type": "MARKET", "qty": 10})
            assert r["ok"] and r["sent"]["side"] == "SELL"
    finally:
        await runner.cleanup()


async def test_two_orders_at_once_cant_both_pass_the_cool_down(tmp_path):
    runner, base, log, state = await fake_exchange()
    try:
        async with aiohttp.ClientSession() as s:
            t = trader(s, make_cfg(base, trade_log=str(tmp_path / "t.jsonl")))
            await t.start()
            t.guard.set(0, 15)
            t.guard.check("futures", 2000.0)  # down on the day, so the cool-down applies
            order = {"market": "futures", "symbol": "XRPUSDT", "side": "BUY", "type": "MARKET", "usd": 20}
            got = await asyncio.gather(t.place(dict(order)), t.place(dict(order)), return_exceptions=True)
            ok = [g for g in got if isinstance(g, dict)]
            blocked = [g for g in got if isinstance(g, TradeError)]
            assert len(ok) == 1 and len(blocked) == 1 and "Cool-down" in str(blocked[0])
            assert sum(1 for m, p, _ in log if m == "POST") == 1
    finally:
        await runner.cleanup()


# ---------- signal record ----------
def test_chain_must_start_at_genesis():
    rec = SignalRecord(None)
    rows = []
    prev = GENESIS
    for i in range(3):
        r = {"key": f"k{i}", "published": NOW + i, "symbol": "BTCUSDT", "kind": "breakout", "side": "LONG", "entry": 100.0,
             "sl": 98.0, "tp1": 104.0, "tp2": 106.0, "result": None, "closed": None, "exit": None, "ret_pct": None, "r": None,
             "prev_hash": prev}
        r["hash"] = chain_hash(prev, r)
        prev = r["hash"]
        rows.append(r)
    rec.rows = list(rows)
    assert rec.verify()
    rec.rows = rows[1:]  # the first row cut away: the rest still link to each other, but not to the start
    assert rec.verify() is False


# ---------- trade journal ----------
def fill(sym, side, px, qty, t, i, **kw):
    return {"symbol": sym, "side": side, "price": str(px), "qty": str(qty), "time": t, "id": i,
            "commission": "0", "commissionAsset": "USDT", **kw}


def test_hedge_mode_keeps_long_and_short_apart():
    fs = [fill("BTCUSDT", "BUY", 100, 1, NOW, 1, positionSide="LONG"),
          fill("BTCUSDT", "SELL", 100, 1, NOW + 1, 2, positionSide="SHORT"),  # opens a short beside the long
          fill("BTCUSDT", "SELL", 110, 1, NOW + 2, 3, positionSide="LONG"),  # closes the long: +10
          fill("BTCUSDT", "BUY", 95, 1, NOW + 3, 4, positionSide="SHORT")]  # closes the short: +5
    trips = build_trips(fs, start={})
    assert sorted((t["side"], t["gross"]) for t in trips) == [("LONG", 10.0), ("SHORT", 5.0)]
    assert all(t["closed"] for t in trips)


def test_a_position_opened_before_the_window_is_not_a_trip():
    # 2 BTC long were open before the window; you sold 1, bought 1 more, then sold 2 and later opened a new trade
    fs = [fill("BTCUSDT", "SELL", 120, 1, NOW, 1, realizedPnl="0"),
          fill("BTCUSDT", "BUY", 118, 1, NOW + 1, 2),
          fill("BTCUSDT", "SELL", 121, 2, NOW + 2, 3, realizedPnl="5"),
          fill("BTCUSDT", "BUY", 100, 1, NOW + 3, 4),
          fill("BTCUSDT", "SELL", 105, 1, NOW + 4, 5, realizedPnl="5")]
    start = start_positions(fs, {"BTCUSDT": 0.0})
    assert start == {"BTCUSDT": 2.0}
    trips = build_trips(fs, start=start)
    assert len(trips) == 1 and trips[0]["avg"] == 100 and trips[0]["gross"] == 5.0
    # a position still open now that was opened in the window shows as an open trip
    fs2 = fs + [fill("BTCUSDT", "BUY", 90, 3, NOW + 5, 6)]
    trips2 = build_trips(fs2, start=start_positions(fs2, {"BTCUSDT": 3.0}))
    assert len(trips2) == 2 and trips2[-1]["closed"] is None and trips2[-1]["qty"] == 3


def test_spot_start_counts_fees_paid_in_the_coin():
    fs = [fill("ETHUSDT", "BUY", 3000, 1.0, NOW, 1, isBuyer=True, commission="0.001", commissionAsset="ETH"),
          fill("ETHUSDT", "SELL", 3100, 0.5, NOW + 1, 2, isBuyer=False)]
    # you hold 1.499 now: 1.0 before the window + 1.0 bought - 0.001 fee - 0.5 sold
    assert start_positions(fs, {"ETHUSDT": 1.499}, "spot")["ETHUSDT"] == pytest.approx(1.0)
    trips = build_trips(fs, market="spot", start=start_positions(fs, {"ETHUSDT": 1.499}, "spot"))
    assert trips == []  # only the older holding moved: no trip of its own


async def test_more_than_1000_fills_are_read_in_slices(tmp_path):
    n_calls = {"n": 0}
    total = 2500

    async def time_(r):
        return web.json_response({"serverTime": int(time.time() * 1000)})

    async def income(r):
        return web.json_response([{"symbol": "BTCUSDT", "time": int(time.time() * 1000) - 1000}])

    now0 = int(time.time() * 1000)
    step = 6 * 86_400_000 // total
    fixed = [{"symbol": "BTCUSDT", "side": "BUY" if i % 2 == 0 else "SELL", "price": "100", "qty": "1",
              "time": now0 - 6 * 86_400_000 + i * step, "id": i, "commission": "0", "commissionAsset": "USDT", "positionSide": "BOTH"}
             for i in range(total)]

    async def user_trades(r):
        n_calls["n"] += 1
        q = r.query
        rows = fixed
        if "startTime" in q:
            a, b = int(q["startTime"]), int(q["endTime"])
            assert b - a < 7 * 86_400_000
            rows = [x for x in rows if a <= x["time"] <= b]
        return web.json_response(rows[-1000:] if "startTime" not in q else rows[:1000])

    async def risk(r):
        return web.json_response([{"symbol": "BTCUSDT", "positionAmt": "0", "positionSide": "BOTH"}])

    app = web.Application()
    app.router.add_get("/fapi/v1/time", time_)
    app.router.add_get("/api/v3/time", time_)
    app.router.add_get("/fapi/v1/income", income)
    app.router.add_get("/fapi/v1/userTrades", user_trades)
    app.router.add_get("/fapi/v2/positionRisk", risk)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    base = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
    try:
        async with aiohttp.ClientSession() as s:
            t = trader(s, make_cfg(base, trade_log=str(tmp_path / "t.jsonl")))
            got = await t.fills("futures", 7)
            assert got["complete"] and len(got["fills"]) == total
            assert len({f["id"] for f in got["fills"]}) == total
            assert got["start"] == {"BTCUSDT": 0.0}
            assert n_calls["n"] > 2
    finally:
        await runner.cleanup()


# ---------- OKX liquidations ----------
def test_liq_feed_keeps_usdt_swaps_for_a_day():
    feed = OkxLiqFeed(None)  # type: ignore[arg-type]
    msg = {"arg": {"channel": "liquidation-orders"}, "data": [
        {"instId": "BTC-USDT-SWAP", "uly": "BTC-USDT", "details": [
            {"bkPx": "100000", "sz": "10", "posSide": "long", "side": "sell", "ts": str(NOW - 1000)},
            {"bkPx": "100000", "sz": "5", "posSide": "short", "side": "buy", "ts": str(NOW - 2 * 86_400_000)}]},
        {"instId": "BTC-USD-SWAP", "details": [{"bkPx": "1", "sz": "1", "posSide": "long", "ts": str(NOW)}]}]}
    assert feed.add(msg, NOW) == 1  # the one older than a day is dropped
    block = feed.block("BTC-USDT")
    assert len(block["data"][0]["details"]) == 1  # the one older than a day is gone
    assert "BTC-USD" not in feed.events  # coin-margined swaps are left out


async def test_liq_feed_reads_okx_websocket_and_desk_reports_it():
    from flowradar.derivs import DerivsDesk

    sent = []

    async def ws_handler(r):
        ws = web.WebSocketResponse()
        await ws.prepare(r)
        sent.append(await ws.receive_json())
        now = int(time.time() * 1000)
        await ws.send_json({"event": "subscribe", "arg": {"channel": "liquidation-orders", "instType": "SWAP"}})
        await ws.send_json({"arg": {"channel": "liquidation-orders"}, "data": [{"instId": "BTC-USDT-SWAP", "details": [
            {"bkPx": "100000", "sz": "100", "posSide": "long", "side": "sell", "ts": str(now - 1000)}]}]})
        async for _ in ws:  # until the client goes away
            pass
        return ws

    async def okx(r):
        if r.path.endswith("/instruments"):
            return web.json_response({"data": [{"ctVal": "0.01"}]})
        return web.json_response({}, status=404)

    app = web.Application()
    app.router.add_get("/ws", ws_handler)
    app.router.add_get("/api/v5/{tail:.*}", okx)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    try:
        async with aiohttp.ClientSession() as s:
            feed = OkxLiqFeed(s, f"ws://127.0.0.1:{port}/ws")
            task = asyncio.create_task(feed.run())
            for _ in range(50):
                if feed.events.get("BTC-USDT"):
                    break
                await asyncio.sleep(0.05)
            task.cancel()
            assert sent and sent[0]["args"][0]["channel"] == "liquidation-orders"
            desk = DerivsDesk(s, binance=f"http://127.0.0.1:{port}", okx=f"http://127.0.0.1:{port}", liq_feed=feed)
            lq = await desk._liqs("BTCUSDT")
            assert lq["long_1h"] == pytest.approx(100 * 0.01 * 100_000) and lq["sampled"]
            assert lq["from"] >= feed.since
    finally:
        await runner.cleanup()


async def test_no_feed_means_no_liquidation_numbers():
    from flowradar.derivs import DerivsDesk
    async with aiohttp.ClientSession() as s:
        desk = DerivsDesk(s, binance="http://127.0.0.1:9", okx="http://127.0.0.1:9")
        with pytest.raises(RuntimeError):
            await desk._liqs("BTCUSDT")
