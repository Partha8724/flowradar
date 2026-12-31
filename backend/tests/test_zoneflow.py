"""Live zones: every trade counted once, in the right zone, and nothing claimed that is not known."""
import pytest

from flowradar.engine import SymbolFlow
from flowradar.zoneflow import add_positions, build, footprint, parse_zones, waiting, zone_positions, zone_stats

NOW = 1_800_000_000


def flow(market, trades):
    f = SymbolFlow(market, "BTCUSDT")
    f.started_at = NOW - 5000
    for i, (age, px, usd, buy) in enumerate(sorted(trades, key=lambda t: -t[0])):
        f.add_trade((NOW - age) * 1000, px, usd / px, buy, 1e6, i + 1)
    return f


class Book:
    synced = True

    def __init__(self, bids, asks):
        self.bids, self.asks = bids, asks


class Col:
    def __init__(self, f, book=None):
        self.flows = {"BTCUSDT": f}
        self.books = type("B", (), {"books": {"BTCUSDT": book} if book else {}})()


def test_windows_sides_and_visits():
    f = flow("spot", [(10, 100, 500, True), (200, 100.5, 300, False), (2000, 99.5, 200, True), (2010, 120, 999, True), (4000, 100, 777, True)])
    s = zone_stats(f, [(99, 101), (119, 121)], NOW)
    assert s[0]["win"]["1m"] == pytest.approx([1, 500, 0, 1, 0]) and s[0]["win"]["5m"] == pytest.approx([2, 500, 300, 1, 0])
    assert s[0]["win"]["1h"] == pytest.approx([3, 700, 300, 2, 0]) and s[0]["visits"] == 3  # older than an hour is not counted
    assert s[1]["win"]["1h"] == pytest.approx([1, 999, 0, 1, 0]) and s[1]["win"]["5m"][0] == 0
    assert sum(b + q for b, q in s[0]["bars"]) == pytest.approx(1000) and s[0]["bars"][-1][0] == pytest.approx(500)


def test_a_second_on_the_edge_is_split_and_never_counted_twice():
    f = flow("spot", [(5, 100, 400, True), (5, 104, 400, False)])
    a, b = zone_stats(f, [(96, 101), (101, 110)], NOW)
    assert a["win"]["1h"][1] == pytest.approx(100) and b["win"]["1h"][1] == pytest.approx(300)
    assert a["win"]["1h"][0] + b["win"]["1h"][0] == pytest.approx(2)


def test_spot_and_futures_together():
    cols = {"spot": Col(flow("spot", [(5, 100, 1000, True)]), Book({99.9: 10, 90: 5}, {100.1: 3, 110: 2})),
            "futures": Col(flow("futures", [(5, 100.4, 5000, False)]))}
    d = build(cols, "BTCUSDT", [(99.8, 100.2), (50, 60)], NOW)
    z = d["zones"][0]
    assert z["win"]["1m"] == {"trades": 2, "buys": 1, "sells": 1, "buy": 1000, "sell": 5000}  # the futures price is a little higher, it is the same place
    assert z["markets"] == {"spot": 1000, "futures": 5000} and z["inside"] and z["wait"] == [999, 300]
    assert not d["zones"][1]["inside"] and d["zones"][1]["last"] is None and d["zones"][1]["wait"] is None  # the book does not reach that far
    assert d["minutes"] == 60
    assert build(cols, "ETHUSDT", [(1, 2)], NOW) is None
    assert waiting(None, [(1, 2)]) == [None]


def test_zone_text_is_checked():
    assert parse_zones("1-2,0.5-0.75") == [(1, 2), (0.5, 0.75)]
    for bad in ("", "2-1", "0-1", "a-b", "1-2;3-4", "-1-2", "1e9-2e9"):
        with pytest.raises(ValueError):
            parse_zones(bad)
    assert len(parse_zones(",".join(["1-2"] * 50))) == 16


def test_buys_are_only_claimed_when_they_are_known():
    """Minutes filled in from candles after a restart have no buy count: total and money are shown, the split is not guessed."""
    from flowradar.engine import Bucket, FrozenBucket
    f = flow("spot", [(5, 100, 400, True), (6, 100, 400, False), (6, 100, 400, False)])
    f.windows["1h"].buckets.appendleft(FrozenBucket(Bucket(sec=NOW - 1200, buy_q=10, sell_q=5, trades=7, open=100, high=100, low=100, close=100, buys=-1)))
    w = build({"spot": Col(f)}, "BTCUSDT", [(99, 101)], NOW)["zones"][0]["win"]
    assert (w["1m"]["buys"], w["1m"]["sells"]) == (1, 2)
    assert w["1h"]["trades"] == 10 and w["1h"]["buys"] is None and w["1h"]["sells"] is None and w["1h"]["buy"] == 410


async def test_zone_pages_answer_with_real_routes(tmp_path):
    """The zones feed, the learning feed and the live meter through the real server, with the plan rule: free sees support and resistance."""
    import time

    import aiohttp
    from aiohttp import web

    from flowradar.candles import STEP_MS
    from flowradar.server import FR_KEY, build_app
    from tests.test_payments import cfg_on
    from tests.test_truth import walk
    c = cfg_on()
    c.enable_spot = c.enable_futures = False
    c.public_view = True
    c.web_dist, c.bot_data_dir = str(tmp_path), str(tmp_path / "bot")
    app = build_app(c)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    api = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}/api"
    fr = app[FR_KEY]

    class Feed:
        async def klines(self, sym, tf, limit=None, start_ms=None):
            w, t0 = walk(1000, step=0.01), int(time.time() * 1000) - 1001 * STEP_MS[tf]
            return [[t0 + i * STEP_MS[tf], *r[1:], 1.0, -1.0] for i, r in enumerate(w)]
    fr.feed = Feed()
    lic, _ = fr.payments.issue("lite", 5)
    paid = {"X-FR-License": lic}
    try:
        async with aiohttp.ClientSession() as s:
            free = await (await s.get(api + "/zones/BTCUSDT?tf=1m")).json()
            assert free["tf"] == "5m" and free["limited"] and free["support"] and not free["blocks"] and not free["zones"]
            full = await (await s.get(api + "/zones/SOLUSDT?tf=1h", headers=paid)).json()
            assert full["blocks"] and {b["kind"] for b in full["blocks"]} <= {"BOB", "SOB"} and not full["limited"]
            assert (await s.get(api + "/zones/SOLUSDT?tf=1h")).status == 402
            assert (await s.get(api + "/zones/BTCUSDT?tf=9x")).status == 400
            learn = await (await s.get(api + "/learn/BTCUSDT?tf=1h")).json()
            assert learn["blocks"] == [] and learn["candles"]
            assert (await s.get(api + "/zoneflow/BTCUSDT?z=1-2")).status == 404 and (await s.get(api + "/zoneflow/SOLUSDT?z=1-2")).status == 402
    finally:
        await runner.cleanup()


def test_footprint_counts_each_trade_at_its_price():
    f = flow("spot", [(10, 100.01, 500, True), (20, 100.01, 300, False), (200, 100.51, 200, True), (900, 100.01, 999, True)])
    d = footprint({"spot": Col(f)}, "BTCUSDT", 99.8, 101.0, "5m", NOW)
    assert sum(r[3] for r in d["rows"]) == 700 and sum(r[5] for r in d["rows"]) == 300 and sum(r[2] + r[4] for r in d["rows"]) == 3
    assert d["rows"][0][0] > d["rows"][-1][0]  # top price first
    assert sum(r[3] for r in footprint({"spot": Col(f)}, "BTCUSDT", 99.8, 101.0, "1h", NOW)["rows"]) == 1699


def test_longs_and_shorts_are_estimated_only_from_real_readings():
    f = flow("futures", [(100, 100, 1000, True), (40, 100, 1000, False), (20, 110, 1000, False)])
    oi = [(NOW - 120, 50.0), (NOW - 90, 60.0), (NOW - 30, 65.0), (NOW - 10, 61.0)]
    z = zone_positions(f, oi, [(99, 101), (109, 111)], NOW)
    assert z[0]["5m"]["new_long"] == round(10 * 110) and z[0]["5m"]["new_short"] == round(5 * 110) and z[0]["5m"]["long_close"] == 0
    assert z[1]["5m"]["long_close"] == 440 and z[1]["5m"]["new_long"] == 0
    assert zone_positions(f, [], [(99, 101)], NOW) is None
    a = build({"futures": Col(f)}, "BTCUSDT", [(99, 101)], NOW)
    assert add_positions(a, {"futures": Col(f)}, None, NOW)["positions"] == "none" and "pos" not in a["zones"][0]


def test_zone_pressure_uses_only_rising_intervals_and_in_window_trades():
    f = flow("futures", [(75, 100, 100, True), (42, 100, 200, True), (40, 100, 80, False),
                         (38, 100, 70, False), (35, 110, 200, True), (5, 100, 300, True)])
    oi = [(NOW - 90, 50), (NOW - 20, 55), (NOW - 2, 48)]
    a, b = zone_positions(f, oi, [(99, 101), (109, 111)], NOW)
    assert (a["1m"]["long_pressure"], a["1m"]["short_pressure"]) == (1, 2)
    assert a["5m"]["long_pressure"] == 2
    assert b["1m"]["long_pressure"] == 1
    assert zone_positions(f, oi, [(99, 101)], NOW + 200) is None
    assert zone_positions(f, oi[:2], [(99, 101)], NOW + 50)[0]["1m"]["long_pressure"] is None


def test_large_trade_value_by_zone_side_and_window():
    f = flow("spot", [(12, 100, 2e6, True), (120, 100, 3e6, False), (4, 110, 4e6, True), (1, 100, 25, False)])
    data = build({"spot": Col(f)}, "BTCUSDT", [(99, 101), (109, 111)], NOW)
    a, b = data["zones"]
    assert a["large"]["1m"] == [2000000, 0]
    assert a["large"]["5m"] == [2000000, 3000000]
    assert b["large"]["1h"] == [4000000, 0]
    assert data["ticks"]["spot"] == (NOW - 1) * 1000
