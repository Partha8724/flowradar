"""Big traders board (Binance top-trader long/short) and the live big-money flow: real numbers only, gated like the app."""
import time

import aiohttp
import pytest
from aiohttp import web

from flowradar.bigtraders import BigTradersBoard, build_row, lean, parse
from flowradar.binance_rest import BinanceBlocked
from flowradar.config import Settings
from flowradar.server import FR_KEY, build_app

STEP = 300_000


def series(start: int, n: int, first: float, step: float) -> list[dict]:
    """Binance-shaped rows: one every 5 minutes, share long going from first by step each time."""
    return [{"symbol": "BTCUSDT", "longAccount": f"{first + i * step:.4f}", "shortAccount": f"{1 - first - i * step:.4f}",
             "longShortRatio": "1", "timestamp": start + i * STEP} for i in range(n)]


class FakeRest:
    def __init__(self, answers):
        self.answers = answers
        self.calls = []

    async def get(self, path, params=None, retries=5):
        self.calls.append((path, dict(params or {})))
        a = self.answers(path, params)
        if isinstance(a, Exception):
            raise a
        return a


def test_parse_skips_bad_rows():
    assert parse([{"longAccount": "0.6", "timestamp": 5}, {"longAccount": "x", "timestamp": 6}, {"timestamp": 7}]) == {5: 0.6}
    assert parse({"code": -1}) == {}


def test_lean_labels():
    assert lean(60) == "LONG" and lean(40) == "SHORT" and lean(50) == "EVEN" and lean(55) == "LONG" and lean(45) == "SHORT"


def test_row_now_changes_gap_and_chart():
    start = 1_700_000_000_000 - 1_700_000_000_000 % 1_800_000
    pos = parse(series(start, 289, 0.50, 0.0005))  # 50% -> 64.4% long over 24 h
    acc = parse(series(start, 289, 0.60, 0.0))
    crowd = parse(series(start, 289, 0.70, -0.0005))  # crowd goes the other way
    r = build_row("BTCUSDT", {"pos": pos, "acc": acc, "all": crowd})
    assert r["base"] == "BTC" and r["top_pos_long"] == 64.4 and r["lean"] == "LONG"
    assert r["top_acc_long"] == 60.0 and r["all_long"] == 55.6 and r["gap"] == 8.8
    assert r["chg_1h"] == 0.6 and r["chg_24h"] == 14.4
    assert len(r["chart"]) == 49 and r["chart"][-1] == [r["time"], 64.4, 55.6]


def test_row_without_history_has_no_made_up_changes():
    r = build_row("ETHUSDT", {"pos": {1_000: 0.52}})
    assert r["top_pos_long"] == 52.0 and "chg_1h" not in r and "chg_24h" not in r and "all_long" not in r
    assert build_row("ETHUSDT", {}) is None


async def test_board_reads_24h_first_then_only_new_points():
    start = int(time.time() * 1000) // STEP * STEP - 288 * STEP
    rest = FakeRest(lambda path, p: series(start, p["limit"], 0.55, 0.0)[-p["limit"]:])
    b = BigTradersBoard(rest, lambda: ["BTCUSDT"])
    await b.poll("BTCUSDT")
    assert {c[1]["limit"] for c in rest.calls} == {289} and len(rest.calls) == 3
    assert {c[0] for c in rest.calls} == {"/futures/data/topLongShortPositionRatio", "/futures/data/topLongShortAccountRatio",
                                         "/futures/data/globalLongShortAccountRatio"}
    rest.calls.clear()
    await b.poll("BTCUSDT")
    assert {c[1]["limit"] for c in rest.calls} == {6}
    assert b.rows(["BTCUSDT"])[0]["top_pos_long"] == 55.0 and b.updated > 0


async def test_board_says_blocked_when_binance_refuses_this_server(monkeypatch):
    rest = FakeRest(lambda path, p: BinanceBlocked("HTTP 451"))
    b = BigTradersBoard(rest, lambda: ["BTCUSDT"])
    slept = []

    async def fake_sleep(s):
        slept.append(s)
        if len(slept) > 1:
            raise RuntimeError("stop")

    monkeypatch.setattr("flowradar.bigtraders.asyncio.sleep", fake_sleep)
    with pytest.raises(RuntimeError):
        await b.run()
    assert b.blocked and "location" in b.error and b.rows(["BTCUSDT"]) == []


async def _serve(c, tmp_path):
    c.enable_spot = c.enable_futures = False
    c.web_dist = str(tmp_path)
    c.bot_data_dir = str(tmp_path / "bot")
    app = build_app(c)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    return runner, app, f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"


async def test_api_free_coins_for_everyone_rest_locked(tmp_path, monkeypatch):
    monkeypatch.setenv("PAYMENTS_ENABLED", "1")
    monkeypatch.setenv("LICENSE_SECRET", "test-secret-for-big-traders")
    c = Settings()
    c.big_traders_enabled = True
    c.big_traders_symbols = ["BTCUSDT", "ETHUSDT", "SOLUSDT"]
    runner, app, api = await _serve(c, tmp_path)
    try:
        fr = app[FR_KEY]
        fr.bigtraders.cycle_sec = 10_000
        for sym in c.big_traders_symbols:
            fr.bigtraders.merge(sym, "pos", series(1_000 * STEP, 13, 0.6, 0.0))
        async with aiohttp.ClientSession() as s:
            d = await (await s.get(api + "/api/bigtraders")).json()
        assert [r["symbol"] for r in d["rows"]] == ["BTCUSDT", "ETHUSDT"]
        assert d["locked"] == ["SOL"] and d["blocked"] is False and d["source"].startswith("Binance")
    finally:
        await runner.cleanup()


async def test_flow_adds_up_real_whale_trades_per_coin(tmp_path, monkeypatch):
    monkeypatch.setenv("PAYMENTS_ENABLED", "1")
    monkeypatch.setenv("LICENSE_SECRET", "test-secret-for-big-traders")
    c = Settings()
    runner, app, api = await _serve(c, tmp_path)
    try:
        fr = app[FR_KEY]
        now = int(time.time() * 1000)
        for sym, side, usd, ago in (("BTCUSDT", "BUY", 2_000_000, 60), ("BTCUSDT", "SELL", 500_000, 30),
                                    ("SOLUSDT", "BUY", 900_000, 10), ("ETHUSDT", "BUY", 300_000, 3600)):
            fr.whales.append({"market": "spot", "symbol": sym, "side": side, "price": 1.0, "qty": usd, "usd": usd,
                              "time": now - ago * 1000, "threshold": 100_000})
        async with aiohttp.ClientSession() as s:
            free = await (await s.get(api + "/api/flow")).json()
        # free visitor: BTC only (ETH's trade is older than 15 minutes), SOL counted as locked, never shown
        assert [r["base"] for r in free["rows"]] == ["BTC"] and free["locked"] == 1
        btc = free["rows"][0]
        assert btc["buy_usd"] == 2_000_000 and btc["sell_usd"] == 500_000 and btc["net_usd"] == 1_500_000 and btc["count"] == 2
        assert [t["side"] for t in free["trades"]] == ["BUY", "SELL"]
        from flowradar.payments import ALL_FEATURES, Access
        full = fr.flow_msg(Access("pro", set(ALL_FEATURES)))
        assert [r["base"] for r in full["rows"]] == ["BTC", "SOL"] and full["locked"] == 0
        newer = fr.flow_msg(Access("pro", set(ALL_FEATURES)), since_ms=now - 20_000)
        assert [t["s"] for t in newer["trades"]] == ["SOLUSDT"]
    finally:
        await runner.cleanup()


async def test_page_may_ask_binance_futures_data_from_the_browser(tmp_path):
    (tmp_path / "index.html").write_text("<html><head></head></html>")
    runner, app, api = await _serve(Settings(), tmp_path)
    try:
        async with aiohttp.ClientSession() as s:
            csp = (await s.get(api + "/")).headers["Content-Security-Policy"]
        assert "connect-src 'self'" in csp and "https://fapi.binance.com" in csp and "https://api.hyperliquid.xyz" in csp
    finally:
        await runner.cleanup()


async def test_backup_polling_also_carries_the_flow(tmp_path):
    runner, app, api = await _serve(Settings(), tmp_path)
    try:
        fr = app[FR_KEY]
        now = int(time.time() * 1000)
        fr.whales.append({"market": "spot", "symbol": "BTCUSDT", "side": "BUY", "price": 1.0, "qty": 1, "usd": 1_000_000,
                          "time": now - 5_000, "threshold": 100_000})
        async with aiohttp.ClientSession() as s:
            r = await (await s.post(api + "/api/poll", json={"flow": True, "flow_since": now - 10_000})).json()
        flow = next(m for m in r["messages"] if m["type"] == "flow")
        assert flow["rows"][0]["base"] == "BTC" and len(flow["trades"]) == 1
    finally:
        await runner.cleanup()
