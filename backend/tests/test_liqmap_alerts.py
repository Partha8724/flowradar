"""Liquidation map (estimated levels + real liquidations) and the alert feed for browser alert rules."""
import aiohttp
import pytest
from aiohttp import web

from flowradar.alertfeed import build_feed, parse_symbols
from flowradar.config import Settings
from flowradar.liqmap import LEVERAGE_MIX, LiqMapDesk, align, estimate, levels, liq_price, okx_events, parse_binance, parse_okx
from flowradar.server import build_app

M5 = 300_000


def flat_bars(n, price=100.0, t0=1_700_000_000_000, wiggle=0.2):
    return [{"t": t0 + i * M5, "o": price, "h": price + wiggle, "l": price - wiggle, "c": price} for i in range(n)]


def near(est, price):
    """The bin index a price falls in."""
    step = (est["hi"] - est["lo"]) / est["n"]
    return int((price - est["lo"]) / step)


def test_liq_price_long_below_short_above():
    assert liq_price(100, 10, 1) == pytest.approx(90.4)
    assert liq_price(100, 10, -1) == pytest.approx(109.6)
    assert liq_price(100, 100, 1) == pytest.approx(99.4)


def test_new_open_interest_lands_on_both_sides_at_each_leverage():
    bars = flat_bars(10)
    oi = {b["t"]: 1_000_000.0 for b in bars}
    oi[bars[5]["t"]] = oi[bars[6]["t"]] = oi[bars[7]["t"]] = oi[bars[8]["t"]] = oi[bars[9]["t"]] = 2_000_000.0  # +$1M at bar 5
    est = estimate(bars, oi, 100.0)
    assert sum(est["long"]) == pytest.approx(1_000_000)  # every contract has a long holder ...
    assert sum(est["short"]) == pytest.approx(1_000_000)  # ... and a short holder
    assert est["long"][near(est, 90.4)] == pytest.approx(1_000_000 * dict(LEVERAGE_MIX)[10])
    assert est["short"][near(est, 109.6)] == pytest.approx(1_000_000 * dict(LEVERAGE_MIX)[10])
    assert len(est["matrix"]) == 10 and sum(est["matrix"][4]) == 0 and sum(est["matrix"][5]) == pytest.approx(2_000_000, rel=1e-6)
    lv = levels(est, 100.0)
    assert all(x["price"] < 100 for x in lv["below"]) and all(x["price"] > 100 for x in lv["above"])
    assert lv["near"]["2"]["longs"] == pytest.approx(1_000_000 * (dict(LEVERAGE_MIX)[100] + dict(LEVERAGE_MIX)[50]), rel=1e-6)  # 99.4 and 98.4
    assert lv["near"]["10"]["longs"] == pytest.approx(1_000_000, rel=1e-6)


def test_price_trading_through_a_level_removes_it():
    bars = flat_bars(10)
    oi = {b["t"]: 1_000_000.0 if i < 2 else 2_000_000.0 for i, b in enumerate(bars)}
    bars[6] = {**bars[6], "l": 95.0}  # a drop to 95 liquidates the 25x / 50x / 100x longs, not the 10x
    est = estimate(bars, oi, 100.0)
    assert est["long"][near(est, liq_price(100.2 / 3 + 99.8 / 3 + 100 / 3, 10, 1))] > 0
    assert sum(est["long"]) == pytest.approx(1_000_000 * dict(LEVERAGE_MIX)[10])
    assert sum(est["short"]) == pytest.approx(1_000_000)  # shorts above were not touched


def test_falling_open_interest_shrinks_every_level():
    bars = flat_bars(6)
    oi = {bars[0]["t"]: 1e6, bars[1]["t"]: 2e6, bars[2]["t"]: 2e6, bars[3]["t"]: 1.5e6, bars[4]["t"]: 1.5e6, bars[5]["t"]: 1.5e6}
    est = estimate(bars, oi, 100.0)
    assert sum(est["long"]) == pytest.approx(0.75e6) and sum(est["short"]) == pytest.approx(0.75e6)


def test_empty_input_is_safe():
    est = estimate([], {}, 100.0)
    assert est["matrix"] == [] and levels(est, 100.0) == {"above": [], "below": [], "near": {}}


def test_parse_binance_and_align_offset_snapshots():
    t0 = 1_700_000_000_000
    kl = [[t0 + i * M5, "100", "101", "99", "100.5", "1", t0 + i * M5 + M5 - 1] for i in range(3)]
    hist = [{"timestamp": t0 + i * M5 + M5, "sumOpenInterestValue": str(1e6 + i)} for i in range(3)]  # stamped at the close
    bars, oi = parse_binance(kl, hist)
    assert [b["c"] for b in bars] == [100.5] * 3
    assert oi == {t0: 1e6, t0 + M5: 1e6 + 1, t0 + 2 * M5: 1e6 + 2}


def test_parse_okx_newest_first():
    t0 = 1_700_000_000_000
    cs = {"data": [[str(t0 + M5), "2", "3", "1", "2.5", "0", "0", "0", "1"], [str(t0), "1", "2", "0.5", "1.5", "0", "0", "0", "1"]]}
    oi = {"data": [[str(t0 + M5), "200", "0"], [str(t0), "100", "0"]]}
    bars, al = parse_okx(cs, oi)
    assert [b["t"] for b in bars] == [t0, t0 + M5]
    assert al == {t0: 200.0, t0 + M5: 200.0}  # newest snapshot at or before each bar's close
    assert align([], {1: 1.0}) == {}


def test_okx_events_sides_and_usd():
    block = {"data": [{"details": [{"bkPx": "100", "sz": "2", "ts": 5, "posSide": "long", "side": "sell"},
                                   {"bkPx": "110", "sz": "1", "ts": 6, "posSide": "", "side": "buy"}]}]}
    ev = okx_events(block, 0.01)
    assert ev[0] == {"time": 5, "side": "LONG", "price": 100.0, "usd": 2.0, "venue": "OKX"}
    assert ev[1]["side"] == "SHORT" and ev[1]["usd"] == pytest.approx(1.1)


async def test_desk_falls_back_to_okx_when_binance_refuses():
    t0 = 1_700_000_000_000
    calls, refused = [], []

    async def fetch(url, params):
        calls.append(url)
        if "binance" in url:
            raise PermissionError("HTTP 451")
        if "candles" in url:
            return {"data": [[str(t0 + i * M5), "100", "100.5", "99.5", "100", "0", "0", "0", "1"] for i in reversed(range(40))]}
        return {"data": [[str(t0 + i * M5 + M5), str(1e6 + i * 1e4), "0"] for i in reversed(range(40))]}

    async def real(sym, since):
        return [{"time": t0 + M5, "side": "LONG", "price": 99.6, "usd": 5000.0, "venue": "Binance"}]

    desk = LiqMapDesk(fetch, "https://fapi.binance.com", "https://www.okx.com", real, on_refused=lambda: refused.append(1))
    m = await desk.get("BTCUSDT", "1d")
    assert m["source"] == "OKX" and m["estimate"] is True and refused == [1]
    assert len(m["times"]) == 40 == len(m["matrix"]) == len(m["candles"]) and m["bins"] == len(m["matrix"][0])
    assert m["real"][0]["venue"] == "Binance" and m["levels"]["below"]
    n = len(calls)
    assert (await desk.get("BTCUSDT", "1d")) is m and len(calls) == n  # cached


async def test_desk_reports_error_when_nothing_reachable():
    async def fetch(url, params):
        raise RuntimeError("HTTP 500")

    async def real(sym, since):
        return []

    m = await LiqMapDesk(fetch, "b", "o", real).get("XRPUSDT", "7d")
    assert "error" in m and "matrix" not in m


def test_parse_symbols():
    assert parse_symbols("btc, ETHUSDT,bad sym,btc,../x") == ["BTCUSDT", "ETHUSDT"]
    assert len(parse_symbols(",".join(f"C{i}X" for i in range(40)))) == 20


def test_build_feed_only_new_events_for_wanted_coins():
    whales = [{"symbol": "BTCUSDT", "time": 10, "side": "BUY", "usd": 1e6, "price": 1, "market": "spot"},
              {"symbol": "BTCUSDT", "time": 30, "side": "SELL", "usd": 2e6, "price": 1, "market": "futures"},
              {"symbol": "XRPUSDT", "time": 40, "side": "BUY", "usd": 3e6, "price": 1, "market": "spot"}]
    out = build_feed(["BTCUSDT"], 20, 50, lambda s: {"price": 101.0, "signal": "HEAVY_BUY", "market": "futures"}, whales,
                     lambda s, t: [{"time": 25, "side": "LONG", "price": 99, "usd": 5e5, "venue": "OKX"}])
    c = out["coins"]["BTCUSDT"]
    assert c["price"] == 101.0 and c["signal"] == "HEAVY_BUY" and [w["time"] for w in c["whales"]] == [30]
    assert c["liqs"][0]["usd"] == 5e5 and "XRPUSDT" not in out["coins"] and out["now"] == 50


async def test_server_gates_liqmap_and_alert_feed_by_plan(tmp_path):
    c = Settings()
    c.payments_enabled = True
    c.license_secret = "s3cret"
    c.usdt_trc20_address = "TXyzMyWallet1111111111111111111111"
    c.enable_spot = c.enable_futures = False
    c.public_view = True
    c.web_dist = str(tmp_path)
    c.bot_data_dir = str(tmp_path / "bot")
    app = build_app(c)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    api = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
    try:
        async with aiohttp.ClientSession() as s:
            assert (await s.get(api + "/api/liqmap/XRPUSDT")).status == 402  # paid coin, free visitor
            assert (await s.get(api + "/api/liqmap/BTCUSDT?range=2y")).status == 400
            assert (await s.get(api + "/api/liqmap/not-a-coin")).status == 400
            f = await (await s.get(api + "/api/alerts/feed?symbols=BTC,XRP&since=0")).json()
            assert set(f["coins"]) == {"BTCUSDT"} and f["locked"] == ["XRPUSDT"]
            assert f["coins"]["BTCUSDT"]["price"] is None  # no live markets in this test
            t = await (await s.post(api + "/api/billing/trial", json={})).json()
            f = await (await s.get(api + "/api/alerts/feed?symbols=BTC,XRP", headers={"X-FR-License": t["license"]})).json()
            assert set(f["coins"]) == {"BTCUSDT", "XRPUSDT"} and f["locked"] == []
    finally:
        await runner.cleanup()
