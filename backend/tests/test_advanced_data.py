"""Step 3: futures data (funding, open interest, liquidations), the trade journal and the daily note."""
import time

import aiohttp
import pytest
from aiohttp import web

from flowradar.derivs import DerivsDesk, OkxLiqFeed, ladder, parse_okx_liqs
from flowradar.journal import build_trips, flag, journal, summary
from flowradar.note import build_note, usd

NOW = 1_766_000_000_000


# ---------- futures data ----------

def test_ladder_long_below_short_above():
    rows = ladder(100_000.0)
    assert [r["leverage"] for r in rows] == [10, 25, 50, 100]
    ten = rows[0]
    assert ten["long_liq"] == pytest.approx(100_000 * (1 - 0.1 + 0.004))
    assert ten["short_liq"] == pytest.approx(100_000 * (1 + 0.1 - 0.004))
    # higher leverage = liquidation closer to the price
    assert all(a["long_liq"] < b["long_liq"] and a["short_liq"] > b["short_liq"] for a, b in zip(rows, rows[1:]))


def test_okx_liquidations_split_by_side_and_age():
    data = {"data": [{"details": [
        {"bkPx": "100", "sz": "10", "ts": str(NOW - 60_000), "posSide": "long", "side": "sell"},
        {"bkPx": "100", "sz": "5", "ts": str(NOW - 2 * 3_600_000), "posSide": "short", "side": "buy"},
        {"bkPx": "100", "sz": "3", "ts": str(NOW - 30 * 3_600_000), "posSide": "long", "side": "sell"},  # older than a day
        {"bkPx": "bad", "sz": "1", "ts": "0"},  # unreadable rows are skipped
        {"bkPx": "100", "sz": "2", "ts": str(NOW - 120_000), "side": "buy"},  # net mode: buy closes a short
    ]}]}
    r = parse_okx_liqs(data, ct_val=0.01, now_ms=NOW)
    assert r["long_1h"] == 10.0 and r["short_1h"] == 2.0
    assert r["long_24h"] == 10.0 and r["short_24h"] == 7.0
    assert r["count"] == 4 and r["recent"][0]["time"] == NOW - 60_000


async def _fake_exchanges(binance_status=451):
    hits = {"okx": 0, "binance": 0}

    async def refuse(r):
        hits["binance"] += 1
        return web.json_response({"code": 0, "msg": "restricted location"}, status=binance_status)

    async def okx(r):
        hits["okx"] += 1
        path = r.path
        if path.endswith("/funding-rate"):
            return web.json_response({"data": [{"fundingRate": "0.0001", "fundingTime": str(NOW + 3_600_000)}]})
        if path.endswith("/public/open-interest"):
            return web.json_response({"data": [{"oiUsd": "5000000000", "oiCcy": "50000"}]})
        if path.endswith("/market/ticker"):
            return web.json_response({"data": [{"last": "100000"}]})
        if path.endswith("/open-interest-volume"):
            rows = [[str(NOW - i * 3_600_000), str(110 if i == 0 else 100), "1"] for i in range(30)]
            return web.json_response({"data": rows})
        if path.endswith("/instruments"):
            return web.json_response({"data": [{"ctVal": "0.01"}]})
        return web.json_response({}, status=404)

    app = web.Application()
    app.router.add_get("/fapi/{tail:.*}", refuse)
    app.router.add_get("/futures/{tail:.*}", refuse)
    app.router.add_get("/api/v5/{tail:.*}", okx)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    return runner, f"http://127.0.0.1:{port}", hits


async def test_falls_back_to_okx_when_binance_refuses_and_caches():
    runner, base, hits = await _fake_exchanges()
    try:
        async with aiohttp.ClientSession() as s:
            feed = OkxLiqFeed(s)  # stands in for OKX's liquidation WebSocket
            now = int(time.time() * 1000)
            feed.since = now - 60_000
            feed.add({"data": [{"instId": "BTC-USDT-SWAP", "details": [{"bkPx": "100000", "sz": "100", "ts": str(now - 1000), "posSide": "long"}]}]}, now)
            desk = DerivsDesk(s, binance=base, okx=base, liq_feed=feed)
            d = await desk.get("BTCUSDT")
            assert d["source"] == "OKX" and "error" not in d
            assert d["funding"] == 0.0001 and d["oi_usd"] == 5_000_000_000
            assert d["oi_chg_24h"] == 0.1  # 110 now vs 100 a day ago
            assert d["price"] == 100_000 and len(d["ladder"]) == 4
            assert d["liquidations"]["long_1h"] == pytest.approx(100 * 0.01 * 100_000)
            assert desk.binance_blocked_until > time.time()
            before = dict(hits)
            again = await desk.get("BTCUSDT")  # cached for a minute: no new requests
            assert again is d and hits == before
            # Binance is skipped for an hour after it refused
            desk.cache.clear()
            await desk.get("BTCUSDT")
            assert hits["binance"] == before["binance"]
    finally:
        await runner.cleanup()


async def test_no_source_means_an_error_not_made_up_numbers():
    async with aiohttp.ClientSession() as s:
        desk = DerivsDesk(s, binance="http://127.0.0.1:9", okx="http://127.0.0.1:9")
        d = await desk.get("ETHUSDT")
        assert "error" in d and "funding" not in d and "ladder" not in d and d["liquidations"] is None


# ---------- trade journal ----------

def fill(sym, buy, price, qty, t, fee=0.0, asset="USDT", pnl=0.0, i=0):
    return {"symbol": sym, "isBuyer": buy, "price": str(price), "qty": str(qty), "time": t, "id": i,
            "commission": str(fee), "commissionAsset": asset, "realizedPnl": str(pnl)}


def test_round_trip_with_average_entry_and_fees():
    fs = [fill("BTCUSDT", True, 100, 1, 1000, fee=0.1), fill("BTCUSDT", True, 110, 1, 2000, fee=0.1),
          fill("BTCUSDT", False, 120, 2, 3000, fee=0.2, pnl=30)]
    trips = build_trips(fs)
    assert len(trips) == 1
    t = trips[0]
    assert t["side"] == "LONG" and t["avg"] == pytest.approx(105) and t["closed"] == 3000 and t["exit"] == 120
    assert t["gross"] == pytest.approx(30) and t["fees"] == pytest.approx(0.4) and t["net"] == pytest.approx(29.6)


def test_flip_closes_and_opens_a_short():
    fs = [fill("ETHUSDT", True, 100, 1, 1000), fill("ETHUSDT", False, 90, 3, 2000, fee=0.3, pnl=-10),
          fill("ETHUSDT", True, 80, 2, 3000, pnl=20)]
    trips = build_trips(fs)
    assert [t["side"] for t in trips] == ["LONG", "SHORT"]
    assert trips[0]["net"] == pytest.approx(-10 - 0.1)  # a third of the fee belongs to the closing part
    assert trips[1]["gross"] == pytest.approx(20) and trips[1]["fees"] == pytest.approx(0.2)
    assert trips[1]["closed"] == 3000


def test_fills_closing_positions_from_before_the_window_are_skipped():
    fut = [fill("SOLUSDT", False, 10, 5, 500, pnl=3), fill("SOLUSDT", True, 10, 1, 1000), fill("SOLUSDT", False, 11, 1, 2000, pnl=1)]
    trips = build_trips(fut)
    assert len(trips) == 1 and trips[0]["side"] == "LONG" and trips[0]["gross"] == pytest.approx(1)
    spot = [fill("SOLUSDT", False, 10, 5, 500), fill("SOLUSDT", True, 10, 1, 1000), fill("SOLUSDT", False, 11, 3, 2000)]
    trips = build_trips(spot, market="spot")
    assert len(trips) == 1 and trips[0]["side"] == "LONG"  # spot never opens a short from the extra coins sold


def test_fee_in_bnb_uses_the_bnb_price():
    fs = [fill("BTCUSDT", True, 100, 1, 1000, fee=0.001, asset="BNB"), fill("BTCUSDT", False, 101, 1, 2000, fee=0.001, asset="BNB")]
    t = build_trips(fs, {"BNBUSDT": 600.0}, market="spot")[0]
    assert t["fees"] == pytest.approx(1.2) and t["net"] == pytest.approx(-0.2)


def test_mistake_flags():
    m = 60_000
    fs = []
    # 3 quick winners of $100 size
    for k in range(3):
        b = k * 10 * m
        fs += [fill("BTCUSDT", True, 100, 1, b), fill("BTCUSDT", False, 110, 1, b + m)]
    # a loser held long, added to while losing
    b = 40 * m
    fs += [fill("BTCUSDT", True, 100, 1, b), fill("BTCUSDT", True, 95, 1, b + m), fill("BTCUSDT", False, 90, 2, b + 30 * m)]
    # opened 5 minutes after that loss, five times the usual size
    b2 = b + 35 * m
    fs += [fill("BTCUSDT", True, 100, 10, b2), fill("BTCUSDT", False, 100.01, 10, b2 + m, fee=0.1)]
    trips = flag(build_trips(fs))
    loser, revenge = trips[3], trips[4]
    assert "added_loser" in loser["flags"] and "held_loser" in loser["flags"]
    assert "revenge" in revenge["flags"] and "oversized" in revenge["flags"] and "fees" in revenge["flags"]
    assert trips[0]["flags"] == []
    s = summary(trips)
    assert s["closed"] == 5 and s["wins"] == 3 and s["losses"] == 2
    assert {f["key"] for f in s["flags"]} >= {"revenge", "added_loser", "oversized", "held_loser", "fees"}


def test_busy_day_and_journal_shape():
    fs = []
    for k in range(16):
        fs += [fill("XRPUSDT", True, 1, 10, k * 1000, i=2 * k), fill("XRPUSDT", False, 1.01, 10, k * 1000 + 500, i=2 * k + 1)]
    j = journal(fs)
    assert j["summary"]["closed"] == 16 and all("busy_day" in t["flags"] for t in j["trips"])
    assert j["trips"][0]["opened"] == 15_000  # newest first
    assert set(j["trips"][0]) >= {"symbol", "side", "entry", "exit", "net", "fees", "flags"}


# ---------- daily note ----------

def test_note_from_real_inputs_only():
    whales = [
        {"symbol": "BTCUSDT", "side": "BUY", "usd": 2_000_000, "price": 100_000, "time": NOW - 3_600_000, "market": "spot"},
        {"symbol": "BTCUSDT", "side": "SELL", "usd": 500_000, "price": 99_000, "time": NOW - 1_800_000, "market": "futures"},
        {"symbol": "ETHUSDT", "side": "SELL", "usd": 900_000, "price": 3_000, "time": NOW - 600_000, "market": "futures"},
        {"symbol": "SOLUSDT", "side": "BUY", "usd": 9_000_000, "price": 150, "time": NOW - 2 * 86_400_000, "market": "spot"},  # too old
    ]
    board = [{"symbol": "ETHUSDT", "base": "ETH", "top_pos_long": 61.2, "chg_24h": 4.5, "all_long": 55.0},
             {"symbol": "BTCUSDT", "base": "BTC", "top_pos_long": 50.0, "chg_24h": 0.2}]
    derivs = {"BTCUSDT": {"source": "OKX", "funding": 0.0001, "oi_usd": 5e9, "oi_chg_24h": -0.021,
                          "liquidations": {"count": 3, "long_24h": 1.5e6, "short_24h": 2e5, "from": NOW - 7_200_000}},
              "ETHUSDT": {"error": "not reachable"}}
    n = build_note(whales, board, derivs, NOW, started=NOW - 10 * 86_400_000)
    text = " ".join(n["lines"])
    assert n["counts"] == {"trades": 3, "buy_usd": 2_000_000, "sell_usd": 1_400_000}
    assert "net buyer by $600K" in text
    assert "BTC (net bought $1.5M)" in text and "ETH (net sold $900K)" in text and "SOL" not in text
    assert "Largest single trade: a $2.0M BTC buy on Binance spot" in text
    assert "ETH are 61.2% long, up 4.5 points" in text and "all traders are 55.0% long" in text
    assert "on BTC are" not in text  # moved under a point: left out
    assert "BTC funding on OKX is 0.0100% per 8 hours (longs pay shorts)" in text and "down 2.1% in 24 hours" in text
    assert "$1.5M of BTC longs and $200K of shorts were liquidated" in text
    assert "ETH funding" not in text  # unreachable: left out, not guessed
    assert n["partial"] is False and n["empty"] is False


def test_note_after_restart_says_what_it_covers_and_can_be_empty():
    n = build_note([], [], {}, NOW, started=NOW - 3 * 3_600_000)
    assert n["empty"] and n["lines"] == [] and n["partial"] and n["hours"] == 3.0


def test_usd_words():
    assert usd(1_234_567_890) == "$1.23B" and usd(-2_500_000) == "$2.5M" and usd(45_400) == "$45K" and usd(12) == "$12"
