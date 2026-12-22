"""Truth Check: messy tips are read right, luck is counted right, and old tips are judged by what really came next."""
import random

import pytest

from flowradar.truth import clean_tip, fits, headline, liquidation, luck, missing, parse_tip, past, pick_tf

B = {"BTC", "ETH", "SOL", "XRP", "DOGE", "PEPE", "1000SATS", "ONE", "GAS", "AVAX", "NOT"}


@pytest.mark.parametrize("text,want", [
    ("BTC buy 95,000, target 96,500, stop 88,000, 20x", ("BTCUSDT", "long", 95000, [96500], 88000, 20)),
    ("🚀🚀 #SOL/USDT LONG\nEntry: 150 - 152\nTP1: 155\nTP2: 160.5\nTP3 - 170\nSL: 145\nLeverage: Cross 20x", ("SOLUSDT", "long", 151, [155, 160.5, 170], 145, 20)),
    ("$ETH short now @ 3,650. Targets: 1) 3600 2) 3500 3) 3400 Stoploss 3720 lev 10", ("ETHUSDT", "short", 3650, [3600, 3500, 3400], 3720, 10)),
    ("[22/12/26, 4:10 pm] Guru: DOGE long entry 0.35 tp 0.37 sl 0.33", ("DOGEUSDT", "long", 0.35, [0.37], 0.33, None)),
    ("XRPUSDT sell 2.40 take profit 2.30, 2.20 stop loss 2.50 x25 15m", ("XRPUSDT", "short", 2.4, [2.3, 2.2], 2.5, 25)),
    ("bitcoin long 95k target 97.5k sl 94k", ("BTCUSDT", "long", 95000, [97500], 94000, None)),
    ("BUY AVAX AT 40 TARGET 1 42 TARGET 2 45 STOP 38", ("AVAXUSDT", "long", 40, [42, 45], 38, None)),
    ("SOL long 200 tp 5% sl 2%", ("SOLUSDT", "long", 200, [210], 196, None)),
    ("ETH entry 3500 target 3400 sl 3550", ("ETHUSDT", "short", 3500, [3400], 3550, None)),
])
def test_reads_messy_tips(text, want):
    t = parse_tip(text, B)
    assert (t["symbol"], t["side"], t["entry"], t["targets"], t["stop"], t["leverage"]) == (want[0], want[1], pytest.approx(want[2]), pytest.approx(want[3]), pytest.approx(want[4]), want[5])
    assert not t["hype"] and not missing(t)


def test_never_invents_what_is_missing():
    t = parse_tip("SOL to the moon, buy now!! guaranteed 100% profit", B)
    assert t["symbol"] == "SOLUSDT" and t["side"] == "long" and t["entry"] is None and t["hype"]
    assert missing(t) == ["targets", "stop"]
    assert missing(parse_tip("", B)) == ["symbol", "side", "targets", "stop"]
    parse_tip("9" * 5000 + "tp sl x buy" * 300, B)  # long junk is fine


def test_wrong_way_round_is_refused():
    for bad in ({"side": "long", "targets": [90], "stop": 80}, {"side": "short", "targets": [90], "stop": 80}, {"side": "long", "targets": [110], "stop": 105}):
        with pytest.raises(ValueError):
            fits(clean_tip({"symbol": "btc", **bad}), 100)
    for bad in ({"entry": "abc"}, {"entry": "-1"}, {"stop": "nan"}, {"leverage": 900}):
        with pytest.raises(ValueError):
            clean_tip(bad)


def walk(n=2000, seed=1, step=0.004):
    """A fair market: no drift, many small steps inside each candle."""
    g, p, out = random.Random(seed), 100.0, []
    for i in range(n):
        pts = [p]
        for _ in range(12):
            pts.append(pts[-1] * (1 + g.gauss(0, step / 3.5)))
        out.append([i * 3600_000, pts[0], max(pts), min(pts), pts[-1], 1.0])
        p = pts[-1]
    return out


def test_luck_matches_the_maths_in_a_fair_market():
    """Target 1.5 away, stop 7 away: about 82% wins with no skill at all, and still no profit."""
    ws = [luck(walk(seed=s), True, 0.015, 0.07) for s in range(6)]
    avg = sum(w["win"] for w in ws) / 6
    assert ws[0]["coin"] == pytest.approx(0.8235, abs=1e-3) and 0.72 < avg < 0.92
    assert ws[0]["need"] > ws[0]["coin"]  # costs: more wins are needed than luck gives
    assert abs(sum(w["avg"] for w in ws) / 6) < 0.012
    s = luck(walk(), False, 0.02, 0.02)
    assert s["similar"] and s["moments"] == 2000 - 600


def rows(*c):
    return [[i * 60_000, *x] for i, x in enumerate(c)]


def test_old_tips_are_judged_by_the_real_candles():
    tip = {"side": "long", "entry": 100, "targets": [105, 110], "stop": 95}
    assert past(rows([90, 92, 89, 91]), tip, None)["result"] == "never"
    r = past(rows([100, 101, 99, 100], [100, 106, 99, 105], [105, 105, 94, 95]), tip, None)
    assert r["result"] == "target" and r["hit"] == 1 and r["move"] == 0.05
    assert past(rows([100, 101, 99, 100], [100, 106, 94, 100]), tip, None)["result"] == "stop"  # both touched = loss
    assert past(rows([100, 107, 99, 100], [100, 101, 99, 101]), tip, None)["result"] == "open"  # target in the entry candle is not counted
    liq = liquidation(100, True, 50)
    assert liq == pytest.approx(98.5)
    r = past(rows([100, 101, 99, 100], [100, 101, 97, 98], [98, 111, 98, 110]), tip, liq)
    assert r["result"] == "liquidated"  # the price reached the target later, but the money was already gone
    short = {"side": "short", "entry": 100, "targets": [95], "stop": 105}
    assert past(rows([100, 101, 99, 100], [100, 101, 94, 95]), short, None)["result"] == "target"
    assert past(rows([100, 101, 99, 100], [100, 106, 99, 105]), short, None)["result"] == "stop"


def test_headline_and_candle_size():
    base = {"hype": False, "leverage": 20.0}
    assert "promise" in headline({**base, "hype": True}, {"coin": 0.5, "win": 0.5}, False)["text"]
    assert "20x" in headline(base, {"coin": 0.8, "win": 0.8}, True)["text"]
    assert "81%" in headline(base, {"coin": 0.8, "win": 0.81}, False)["text"]
    assert headline(base, {"coin": 0.5, "win": 0.5}, False)["tone"] == "plain"
    assert liquidation(100, True, 1) is None and liquidation(100, False, 10) == pytest.approx(109.5)
    assert [pick_tf(0.01, x, 0.5) for x in (0.005, 0.015, 0.05)] == ["15m", "1h", "4h"]


async def test_server_checks_limits_and_plans(tmp_path):
    import aiohttp
    from aiohttp import web
    from flowradar.server import FR_KEY, build_app
    from tests.test_payments import cfg_on
    c = cfg_on()
    c.enable_spot = c.enable_futures = False
    c.public_view = True
    c.web_dist, c.bot_data_dir = str(tmp_path), str(tmp_path / "bot")
    app = build_app(c)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    url = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
    fr = app[FR_KEY]
    import time

    class Feed:
        async def klines(self, sym, tf, limit=None, start_ms=None):
            from flowradar.candles import STEP_MS
            w, now = walk(), int(time.time() * 1000)
            t0 = now - (len(w) + 1) * STEP_MS[tf]
            return [[t0 + i * STEP_MS[tf], *r[1:]] for i, r in enumerate(w)]
    fr.feed = Feed()
    tip = {"symbol": "ETH", "side": "long", "entry": 100, "targets": [101.5], "stop": 93, "leverage": 20}
    try:
        async with aiohttp.ClientSession() as s:
            async def post(body, **kw):
                async with s.post(url + "/api/truth", json=body, **kw) as r:
                    return r.status, await r.json()
            st, j = await post({"text": "ETHUSDT long 100 tp 101.5 sl 93 20x"})
            assert st == 200 and j["missing"] == [] and j["left"] == 3
            st, j = await post({"tip": {**tip, "stop": None}})
            assert j["missing"] == ["stop"] and j["left"] == 3
            assert (await post({"tip": {**tip, "stop": 120}}))[0] == 400
            assert (await post({"tip": tip, "posted": 5}))[0] == 400
            st, j = await post({"tip": tip})  # mistakes above cost nothing
            assert st == 200 and j["left"] == 2 and j["luck"]["win"] > 0.6 and j["leverage"]["before_stop"] and j["headline"]["tone"] == "down"
            assert j["whales"]["trades"] == 0 and j["past"] is None
            st, j = await post({"tip": {**tip, "entry": None, "leverage": None, "targets": [10**6], "stop": 1}, "posted": int(time.time() * 1000) - 86_400_000})
            assert st == 400  # absurd distances
            for _ in range(2):
                assert (await post({"tip": tip}))[0] == 200
            st, j = await post({"tip": tip})
            assert st == 402 and j["locked"]
            lic, _ = fr.payments.issue("lite", 5)
            st, j = await post({"tip": tip}, headers={"X-FR-License": lic})
            assert st == 200 and j["left"] is None
    finally:
        await runner.cleanup()
