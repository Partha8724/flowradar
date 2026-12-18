"""QA re-test fixes (16 Dec 2026)."""
import aiohttp
from aiohttp import web

from flowradar.payments import DEFAULT_PLANS, FEATURES, Payments, features_for
from flowradar.server import build_app

from test_payments import cfg_on


async def _serve(c, tmp_path):
    c.enable_spot = c.enable_futures = False
    c.web_dist = str(tmp_path)
    c.bot_data_dir = str(tmp_path / "bot")
    runner = web.AppRunner(build_app(c))
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    return runner, f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"


def test_one_feature_map():
    # every plan's features come from the one map; longs/shorts, forex and signals are Pro only
    assert FEATURES["positions"]["plan"] == "pro"
    for k, p in DEFAULT_PLANS.items():
        assert p["features"] == features_for(k)
    assert "positions" not in DEFAULT_PLANS["lite"]["features"] and "positions" in DEFAULT_PLANS["pro"]["features"]


async def test_server_refuses_pro_data_to_lite(tmp_path):
    c = cfg_on()
    c.public_view = True
    runner, api = await _serve(c, tmp_path)
    p = Payments(cfg_on())
    lite, _ = p.issue("lite", 30)
    pro, _ = p.issue("pro", 30)
    try:
        async with aiohttp.ClientSession() as s:
            b = await (await s.get(api + "/api/billing")).json()
            assert {f["key"]: f["plan"] for f in b["features"]} == {k: f["plan"] for k, f in FEATURES.items()}
            for path, free, lite_ok, pro_ok in (("/api/whales", 402, 200, 200), ("/api/positions", 402, 402, 200), ("/api/metals", 402, 402, 200)):
                assert (await s.get(api + path)).status == free, path
                assert (await s.get(api + path, headers={"X-FR-License": lite})).status == lite_ok, path
                assert (await s.get(api + path, headers={"X-FR-License": pro})).status == pro_ok, path
            # the backup connection refuses the same data
            r = await (await s.post(api + "/api/poll", json={"events": True}, headers={"X-FR-License": lite})).json()
            assert next(m for m in r["messages"] if m["type"] == "positions")["items"] == []
    finally:
        await runner.cleanup()


def test_arena_history_survives_restart(tmp_path):
    from flowradar.arena import STRATEGIES, Arena
    from flowradar.tradedb import TradeDB

    def make(db):
        return Arena(tmp_path / "bot" / "arena.json", None, lambda: {}, lambda s: None, lambda f: 1e9, lambda f: 1e9, db=db)  # type: ignore[arg-type]

    db = TradeDB("", tmp_path / "flowradar.db")
    a = make(db)
    k = STRATEGIES[0].key
    t0 = 1_700_000_000_000
    for i, net in enumerate([12.0, -8.0, 30.0]):
        rec = {"symbol": "BTCUSDT", "side": "LONG", "entry": 1.0, "exit": 1.0, "opened": t0 + i * 60_000, "closed": t0 + i * 60_000 + 30_000,
               "net_bps": net, "win": net > 0, "reason": "Take profit", "why": "test", "tier": ""}
        a.stats[k].add(net, net > 0, rec["closed"])
        a.db_queue.append({**rec, "bot": k, "right": net > 0})
    a.flush_db()
    assert a.db_queue == []
    # "redeploy": the arena.json file is gone, only the database remains
    b = make(TradeDB("", tmp_path / "flowradar.db"))
    row = next(r for r in b.board() if r["key"] == k)
    assert row["trades"] == 3 and row["wins"] == 2 and abs(row["pnl_bps"] - 34.0) < 1e-9
    assert int(b.started * 1000) == t0  # "X trades in Y hours" counts from the first saved trade
    assert len(b.history[k]) == 3


async def test_real_money_closed_on_the_server(tmp_path):
    """Without REAL_TRADING_ENABLED=1 every real-money path is refused, whoever calls it."""
    from test_payments import cfg_on as base
    c = base()
    c.app_password = "a-long-owner-password"
    c.public_view = True
    c.trading_enabled = True
    c.trading_mode = "live"
    c.binance_api_key = c.binance_api_secret = "x" * 64
    runner, api = await _serve(c, tmp_path)
    try:
        async with aiohttp.ClientSession() as s:
            tok = (await (await s.post(api + "/api/login", json={"password": "a-long-owner-password"})).json())["token"]
            owner = {"Authorization": f"Bearer {tok}"}
            for who in ({}, owner):  # visitor and even the logged-in owner
                assert (await s.post(api + "/api/trade/order", json={"confirm": True}, headers=who)).status in (401, 403)
                assert (await s.get(api + "/api/trade/account", headers=who)).status in (401, 403)
            st = await (await s.get(api + "/api/trade/status", headers=owner)).json()
            assert st["enabled"] is False and "turned off" in st["problem"]
            r = await s.post(api + "/api/accounts", json={"kind": "live", "api_key": "k" * 64, "api_secret": "s" * 64}, headers=owner)
            assert r.status == 403
            assert (await (await s.get(api + "/api/terms")).json())["real_keys"] == "off"
            # owner pages refuse visitors
            for path in ("/api/billing/admin", "/api/billing/settings"):
                assert (await s.get(api + path)).status == 403
            assert (await s.post(api + "/api/billing/issue", json={"plan": "pro", "days": 30})).status == 403
            # login is rate-limited: 5 wrong tries -> locked
            for _ in range(5):
                await s.post(api + "/api/login", json={"password": "nope"})
            assert (await s.post(api + "/api/login", json={"password": "a-long-owner-password"})).status == 429
    finally:
        await runner.cleanup()


def test_profit_factor_never_divides_by_zero(tmp_path):
    from flowradar.arena import STRATEGIES, Arena
    a = Arena(tmp_path / "arena.json", None, lambda: {}, lambda s: None, lambda f: 1e9, lambda f: 1e9)  # type: ignore[arg-type]
    k0, k1, k2 = (s.key for s in STRATEGIES[:3])
    a.stats[k0].add(10.0, True, 1)  # only wins
    a.stats[k1].add(10.0, True, 1)
    a.stats[k1].add(-5.0, False, 2)
    b = {r["key"]: r for r in a.board()}
    assert b[k0]["profit_factor"] is None and b[k0]["no_losses"] is True
    assert b[k1]["profit_factor"] == 2.0 and b[k1]["no_losses"] is False
    assert b[k2]["profit_factor"] is None and b[k2]["no_losses"] is False  # no trades: shown as a dash


def test_one_trial_state():
    p = Payments(cfg_on())
    assert p.trial_available("1.1.1.1", None)
    lic, _ = p.start_trial("1.1.1.1", None)
    assert not p.trial_available("1.1.1.1", lic)  # this browser used its trial
    old, _ = p.issue("pro", -1)
    assert not p.trial_available("9.9.9.9", old)  # an ended paid plan: offer "Get Pro", not a trial
    p.start_trial("1.1.1.1", None)
    assert not p.trial_available("1.1.1.1", None)  # two trials from one network


async def test_healthz_is_public(tmp_path):
    c = cfg_on()
    c.app_password = "a-long-owner-password"
    c.public_view = False  # even a private server answers the uptime check
    runner, api = await _serve(c, tmp_path)
    try:
        async with aiohttp.ClientSession() as s:
            r = await s.get(api + "/healthz")
            assert r.status == 200 and (await r.json())["ok"] is True
    finally:
        await runner.cleanup()


async def test_security_headers_and_cors(tmp_path):
    (tmp_path / "index.html").write_text("<html><head><script>var a=1</script></head></html>")
    c = cfg_on()
    c.public_view = True
    c.app_password = "a-long-owner-password"  # like Render: owner password set, site public
    runner, api = await _serve(c, tmp_path)
    try:
        async with aiohttp.ClientSession() as s:
            r = await s.get(api + "/")
            csp = r.headers["Content-Security-Policy"]
            assert "default-src 'self'" in csp and "'sha256-" in csp and "unsafe-eval" not in csp and "frame-ancestors 'none'" in csp
            assert r.headers["X-Content-Type-Options"] == "nosniff" and r.headers["X-Frame-Options"] == "DENY"
            assert "Referrer-Policy" in r.headers and "Permissions-Policy" in r.headers
            evil = await s.get(api + "/api/billing", headers={"Origin": "https://evil.example"})
            assert "Access-Control-Allow-Origin" not in evil.headers
            ok = await s.get(api + "/api/billing", headers={"Origin": "https://flowradar.dpdns.org"})
            assert ok.headers["Access-Control-Allow-Origin"] == "https://flowradar.dpdns.org"
            bot = await s.get(api + "/api/bot")  # visitor without a key: not an error
            assert bot.status == 200 and (await bot.json())["need_key"] is True
    finally:
        await runner.cleanup()


async def test_input_validation_and_rate_limit(tmp_path):
    import flowradar.server as srv
    srv._hits.clear()
    c = cfg_on()
    c.public_view = True
    runner, api = await _serve(c, tmp_path)
    p = Payments(cfg_on())
    pro, _ = p.issue("pro", 30)
    try:
        async with aiohttp.ClientSession() as s:
            h = {"X-FR-License": pro}
            assert (await s.get(api + "/api/whales?limit=abc", headers=h)).status == 400
            assert (await s.get(api + "/api/whales?limit=999999", headers=h)).status == 200  # clamped, not an error
            codes = [(await s.post(api + "/api/billing/trial", json={})).status for _ in range(12)]
            assert codes[-1] == 429  # trials are rate-limited per visitor
    finally:
        srv._hits.clear()
        await runner.cleanup()


def test_owner_password_ignores_stray_spaces_and_quotes():
    from flowradar.auth import Auth
    a = Auth('"Secret1234"\n')
    assert a.login(" Secret1234 ", "1.2.3.4") and a.login("Secret1234", "1.2.3.5")
    assert not a.login("secret1234", "1.2.3.6")  # letters still have to match exactly
