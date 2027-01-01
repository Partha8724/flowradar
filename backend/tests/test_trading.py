"""Trading + login tests against a local stand-in that verifies Binance-style signatures."""
import hashlib
import hmac
import json

import aiohttp
import pytest
from aiohttp import web

from flowradar.config import Settings
from flowradar.server import build_app
from flowradar.trading import TradeError, Trader, floor_step, sign
from flowradar.universe import SymbolInfo

KEY, SECRET = "TestKey0123456789abcdef", "TestSecret0123456789abcdef"


def test_signature_matches_binance_docs_example():
    secret = "NhqPtmdSJYdKjVHjA7PZj4Mge3R5YNiP1e3UZjInClVN65XAbvqqM6A7H5fATj0j"
    q = "symbol=LTCBTC&side=BUY&type=LIMIT&timeInForce=GTC&quantity=1&price=0.1&recvWindow=5000&timestamp=1499827319559"
    assert sign(secret, q) == "c8db56825ae71d6d79447849e617115f4a920fa2acdcab2b053c4b2838bd6b71"


def test_floor_step():
    assert floor_step(25.987, 0.1) == "25.9"
    assert floor_step(0.00123456, 0.00001) == "0.00123"
    assert floor_step(1234.9, 1) == "1234"


async def fake_exchange():
    log: list[tuple[str, str, dict]] = []
    state = {"position": 10.0, "withdrawals": False}

    def check(r: web.Request) -> dict:
        assert r.headers.get("X-MBX-APIKEY") == KEY
        raw = r.query_string
        body, sig = raw.rsplit("&signature=", 1)
        assert hmac.new(SECRET.encode(), body.encode(), hashlib.sha256).hexdigest() == sig, "bad signature"
        return dict(r.query)

    async def time_(r):
        return web.json_response({"serverTime": 1_800_000_000_000})

    async def order(r):
        p = check(r)
        log.append((r.method, r.path, p))
        if p.get("symbol") == "FAILUSDT":
            return web.json_response({"code": -2010, "msg": "Account has insufficient balance"}, status=400)
        return web.json_response({"orderId": 42, "symbol": p.get("symbol"), "status": "NEW" if r.method == "POST" else "CANCELED"})

    async def order_get(r):
        p = check(r)
        return web.json_response({"orderId": int(p["orderId"]), "symbol": p["symbol"], "status": "FILLED", "executedQty": "0.5",
                                  "avgPrice": "2.4", "price": "2.4"})

    async def open_orders(r):
        check(r)
        return web.json_response([{"orderId": 7, "symbol": "XRPUSDT", "side": "BUY", "type": "LIMIT", "price": "2.0", "origQty": "30", "executedQty": "0", "time": 1}])

    async def spot_account(r):
        check(r)
        return web.json_response({"balances": [{"asset": "USDT", "free": "500", "locked": "0"}, {"asset": "XRP", "free": "100", "locked": "0"}, {"asset": "BNB", "free": "0", "locked": "0"}]})

    async def fut_account(r):
        check(r)
        return web.json_response({"totalWalletBalance": "1000", "availableBalance": "900", "totalUnrealizedProfit": "5"})

    async def risk(r):
        check(r)
        return web.json_response([{"symbol": "XRPUSDT", "positionAmt": str(state["position"]), "entryPrice": "2.3", "markPrice": "2.4", "unRealizedProfit": "1.0", "leverage": "3", "liquidationPrice": "1.1"},
                                  {"symbol": "BTCUSDT", "positionAmt": "0", "entryPrice": "0"}])

    async def leverage(r):
        p = check(r)
        return web.json_response({"leverage": int(p["leverage"]), "symbol": p["symbol"]})

    async def restrictions(r):
        check(r)
        return web.json_response({"ipRestrict": False, "enableWithdrawals": state["withdrawals"], "enableReading": True,
                                  "enableSpotAndMarginTrading": True, "enableFutures": True})

    app = web.Application()
    app.router.add_get("/sapi/v1/account/apiRestrictions", restrictions)
    app.router.add_get("/api/v3/time", time_)
    app.router.add_get("/fapi/v1/time", time_)
    for path in ("/api/v3/order", "/fapi/v1/order"):
        app.router.add_post(path, order)
        app.router.add_delete(path, order)
        app.router.add_get(path, order_get)
    app.router.add_get("/api/v3/openOrders", open_orders)
    app.router.add_get("/fapi/v1/openOrders", open_orders)
    app.router.add_get("/api/v3/account", spot_account)
    app.router.add_get("/fapi/v3/account", fut_account)
    app.router.add_get("/fapi/v2/positionRisk", risk)
    app.router.add_post("/fapi/v1/leverage", leverage)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    return runner, f"http://127.0.0.1:{port}", log, state


def make_cfg(base: str, **kw) -> Settings:
    cfg = Settings()
    cfg.trading_enabled = True
    cfg.app_password = "pw"
    cfg.binance_api_key, cfg.binance_api_secret = KEY, SECRET
    cfg.spot_trade_rest_test = cfg.futures_trade_rest_test = base
    cfg.max_order_usd = 100
    cfg.max_orders_per_day = 50
    cfg.trade_log = "/tmp/flowradar-test-trades.jsonl"
    for k, v in kw.items():
        setattr(cfg, k, v)
    return cfg


SYMS = {
    "spot": {"XRPUSDT": SymbolInfo("XRPUSDT", "XRP", "USDT", "spot", 0.0001, 1e9, step_size=0.1, min_qty=0.1, min_notional=5),
             "FAILUSDT": SymbolInfo("FAILUSDT", "FAIL", "USDT", "spot", 0.01, 1e6, step_size=1, min_qty=1, min_notional=5)},
    "futures": {"XRPUSDT": SymbolInfo("XRPUSDT", "XRP", "USDT", "futures", 0.0001, 1e9, step_size=0.1, min_qty=0.1, min_notional=5)},
}


def trader(session, cfg) -> Trader:
    return Trader(session, cfg, lambda m: SYMS.get(m, {}), lambda m, s: {"XRPUSDT": 2.4, "FAILUSDT": 1.0}.get(s, 0.0))


async def test_orders_limits_and_safety():
    runner, base, log, state = await fake_exchange()
    try:
        async with aiohttp.ClientSession() as s:
            t = trader(s, make_cfg(base))
            await t.start()
            # spot market buy by USD -> quoteOrderQty
            r = await t.place({"market": "spot", "symbol": "XRPUSDT", "side": "BUY", "type": "MARKET", "usd": 50})
            assert r["sent"]["quoteOrderQty"] == "50.00" and "quantity" not in r["sent"]
            # futures market sell $60 at 2.4 -> 25 XRP, rounded down to 0.1 step
            r = await t.place({"market": "futures", "symbol": "XRPUSDT", "side": "SELL", "type": "MARKET", "usd": 60})
            assert r["sent"]["quantity"] == "25.0"
            # limit order price rounded to tick
            r = await t.place({"market": "spot", "symbol": "XRPUSDT", "side": "BUY", "type": "LIMIT", "usd": 20, "price": 2.123456})
            assert r["sent"]["price"] == "2.1234" and r["sent"]["timeInForce"] == "GTC"
            # safety limits
            with pytest.raises(TradeError, match="above your limit"):
                await t.place({"market": "spot", "symbol": "XRPUSDT", "side": "BUY", "usd": 101})
            with pytest.raises(TradeError, match="below Binance's minimum"):
                await t.place({"market": "spot", "symbol": "XRPUSDT", "side": "BUY", "usd": 2})
            with pytest.raises(TradeError, match="not in FlowRadar"):
                await t.place({"market": "spot", "symbol": "DOGEUSDT", "side": "BUY", "usd": 10})
            with pytest.raises(TradeError, match="not enough balance"):
                await t.place({"market": "spot", "symbol": "FAILUSDT", "side": "BUY", "type": "LIMIT", "usd": 10, "price": 1})
            # account views
            a = await t.account("spot")
            assert a["balances"][0]["asset"] == "USDT" and a["total_usd"] == 500 + 100 * 2.4
            f = await t.account("futures")
            assert f["available"] == 900 and len(f["positions"]) == 1 and f["positions"][0]["side"] == "LONG"
            assert (await t.open_orders("spot"))[0]["orderId"] == 7
            assert (await t.cancel("spot", "XRPUSDT", 7))["ok"]
            # close position: reduce-only, allowed above MAX_ORDER_USD (10 XRP * 2.4 = $24 here, still checks path)
            r = await t.close_position("XRPUSDT")
            assert r["sent"]["side"] == "SELL" and r["sent"]["reduceOnly"] == "true" and r["sent"]["quantity"] == "10.0"
            with pytest.raises(TradeError, match="between 1 and 5"):
                await t.set_leverage("XRPUSDT", 20)
            assert (await t.set_leverage("XRPUSDT", 3))["leverage"] == 3
            # daily limit
            t2 = trader(s, make_cfg(base, max_orders_per_day=1))
            await t2.place({"market": "spot", "symbol": "XRPUSDT", "side": "BUY", "usd": 10})
            with pytest.raises(TradeError, match="Daily limit"):
                await t2.place({"market": "spot", "symbol": "XRPUSDT", "side": "BUY", "usd": 10})
            # every signed request reached the exchange with a valid signature
            assert sum(1 for m, p, _ in log if m == "POST" and p.endswith("/order")) >= 5
    finally:
        await runner.cleanup()


async def test_trading_refuses_without_password_or_when_off():
    async with aiohttp.ClientSession() as s:
        t = trader(s, make_cfg("http://127.0.0.1:9", app_password="", trading_mode="live"))
        assert not t.enabled and "APP_PASSWORD" in t.status()["problem"]
        with pytest.raises(TradeError, match="APP_PASSWORD"):
            await t.place({"market": "spot", "symbol": "XRPUSDT", "side": "BUY", "usd": 10})
        t = trader(s, make_cfg("http://127.0.0.1:9", trading_enabled=False))
        with pytest.raises(TradeError, match="Trading is off"):
            await t.place({"market": "spot", "symbol": "XRPUSDT", "side": "BUY", "usd": 10})


async def test_login_protects_site(tmp_path):
    cfg = Settings()
    cfg.enable_spot = cfg.enable_futures = False
    cfg.app_password = "secret-pass"
    cfg.web_dist = str(tmp_path)
    app = build_app(cfg)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    api = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
    try:
        async with aiohttp.ClientSession() as s:
            assert (await s.get(api + "/api/health")).status == 200
            assert (await s.get(api + "/api/whales")).status == 401
            assert (await s.get(api + "/api/auth")).status == 200
            r = await s.post(api + "/api/login", json={"password": "nope"})
            assert r.status == 401
            r = await s.post(api + "/api/login", json={"password": "secret-pass"})
            token = (await r.json())["token"]
            h = {"Authorization": f"Bearer {token}"}
            assert (await s.get(api + "/api/whales", headers=h)).status == 200
            assert (await (await s.get(api + "/api/auth", headers=h)).json())["ok"] is True
            st = await (await s.get(api + "/api/trade/status", headers=h)).json()
            assert st["enabled"] is False and st["mode"] == "testnet"
            r = await s.post(api + "/api/trade/order", headers=h, json={"market": "spot", "symbol": "X", "side": "BUY", "usd": 1})
            assert r.status == 400 and "not confirmed" in (await r.json())["error"]
            with pytest.raises(aiohttp.WSServerHandshakeError):
                await s.ws_connect(api.replace("http", "ws") + "/ws")
            async with s.ws_connect(api.replace("http", "ws") + "/ws?token=" + token) as ws:
                assert json.loads((await ws.receive(timeout=3)).data)["type"] == "hello"
            # brute force protection: 5 wrong tries -> blocked
            for _ in range(5):
                await s.post(api + "/api/login", json={"password": "x"})
            assert (await s.post(api + "/api/login", json={"password": "secret-pass"})).status == 429
    finally:
        await runner.cleanup()


async def test_web_account_demo_key(tmp_path):
    runner_x, base, log, state = await fake_exchange()
    cfg = Settings()
    cfg.enable_spot = cfg.enable_futures = False
    cfg.app_password = "secret-pass"
    cfg.public_view = True
    cfg.spot_trade_rest_test = cfg.futures_trade_rest_test = base
    cfg.bot_data_dir = str(tmp_path / "bot")
    cfg.web_dist = str(tmp_path)
    runner = web.AppRunner(build_app(cfg))
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    api = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
    try:
        async with aiohttp.ClientSession() as s:
            st0 = await s.get(api + "/api/trade/status")  # visitors: no 401 in the console, just "login needed"
            assert st0.status == 200 and (await st0.json())["login"] is True
            assert (await s.get(api + "/api/trade/account")).status == 401  # owner's .env keys: password
            bad = await s.post(api + "/api/accounts", json={"api_key": "x" * 64, "api_secret": "y" * 64})
            assert bad.status == 400 and "DEMO" in (await bad.json())["error"]  # Binance (demo) refused it
            r = await (await s.post(api + "/api/accounts", json={"api_key": KEY, "api_secret": SECRET, "label": "me"})).json()
            assert r["ok"] is True and r["markets"] and r["account"]["key"].startswith("Test")
            h = {"X-FR-Account": r["token"]}
            st = await (await s.get(api + "/api/trade/status", headers=h)).json()  # no password needed
            assert st["enabled"] is True and st["mode"] == "testnet" and st["account"]["label"] == "me"
            me = await (await s.get(api + "/api/accounts/me", headers=h)).json()
            assert me["connected"] is True
            assert (await s.get(api + "/api/bot", headers=h)).status == 200
            # the secret is stored encrypted, never in plain text
            raw = (tmp_path / "accounts" / "accounts.json").read_text()
            assert SECRET not in raw and KEY in raw
            assert (await s.delete(api + "/api/accounts/me", headers=h)).status == 200
            assert (await (await s.get(api + "/api/accounts/me", headers=h)).json())["connected"] is False
            gone = await s.get(api + "/api/trade/status", headers=h)  # the key is gone: back to "owner login needed"
            assert gone.status == 200 and (await gone.json())["login"] is True
            assert (await s.get(api + "/api/trade/account", headers=h)).status == 401
    finally:
        await runner.cleanup()
        await runner_x.cleanup()


async def test_public_view_keeps_live_trading_locked(tmp_path):
    cfg = Settings()
    cfg.enable_spot = cfg.enable_futures = False
    cfg.trading_mode = "live"
    cfg.app_password = "secret-pass"
    cfg.public_view = True
    cfg.max_clients = 1
    cfg.web_dist = str(tmp_path)
    runner = web.AppRunner(build_app(cfg))
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    api = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
    try:
        async with aiohttp.ClientSession() as s:
            assert (await s.get(api + "/api/whales")).status == 200          # anyone can view
            a = await (await s.get(api + "/api/auth")).json()
            assert a["required"] is False and a["trade_login"] is True and a["public"] is True
            st0 = await s.get(api + "/api/trade/status")  # visitors: no 401 in the console, just "login needed"
            assert st0.status == 200 and (await st0.json())["login"] is True
            assert (await s.get(api + "/api/trade/account")).status == 401  # owner's .env keys: password
            assert (await s.post(api + "/api/trade/order", json={"confirm": True})).status == 401
            async with s.ws_connect(api.replace("http", "ws") + "/ws") as ws:  # live data without login
                assert json.loads((await ws.receive(timeout=3)).data)["type"] == "hello"
                with pytest.raises(aiohttp.WSServerHandshakeError):            # visitor limit
                    await s.ws_connect(api.replace("http", "ws") + "/ws")
            token = (await (await s.post(api + "/api/login", json={"password": "secret-pass"})).json())["token"]
            assert (await s.get(api + "/api/trade/status", headers={"Authorization": f"Bearer {token}"})).status == 200
    finally:
        await runner.cleanup()


async def test_no_password_local_mode_still_open(tmp_path):
    cfg = Settings()
    cfg.enable_spot = cfg.enable_futures = False
    cfg.app_password = ""
    cfg.web_dist = str(tmp_path)
    runner = web.AppRunner(build_app(cfg))
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    api = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
    try:
        async with aiohttp.ClientSession() as s:
            assert (await s.get(api + "/api/whales")).status == 200
            st = await (await s.get(api + "/api/trade/status")).json()
            assert st["enabled"] is False
    finally:
        await runner.cleanup()


async def test_blocked_location_is_reported(tmp_path):
    async def blocked(r):
        return web.Response(status=451, text='{"code":0,"msg":"Service unavailable from a restricted location"}')
    fake = web.Application()
    fake.router.add_get("/{tail:.*}", blocked)
    fr_runner = web.AppRunner(fake)
    await fr_runner.setup()
    fsite = web.TCPSite(fr_runner, "127.0.0.1", 0)
    await fsite.start()
    base = f"http://127.0.0.1:{fsite._server.sockets[0].getsockname()[1]}"
    cfg = Settings()
    cfg.spot_rest = cfg.futures_rest = base
    cfg.spot_ws = cfg.futures_ws_market = base.replace("http", "ws")  # the stream fallback is blocked too
    cfg.web_dist = str(tmp_path)
    runner = web.AppRunner(build_app(cfg))
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    api = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
    try:
        async with aiohttp.ClientSession() as s:
            import asyncio
            for _ in range(30):
                await asyncio.sleep(0.5)
                h = await (await s.get(api + "/api/health")).json()
                if h.get("universe_error"):
                    break
            assert h["ok"] is False and "blocks this server's location" in h["universe_error"]
            async with s.ws_connect(api.replace("http", "ws") + "/ws") as ws:
                hello = json.loads((await ws.receive(timeout=3)).data)
                assert "restricted location" in hello["problem"]
    finally:
        await runner.cleanup()
        await fr_runner.cleanup()


async def test_rest_banned_falls_back_to_stream(tmp_path):
    import asyncio

    async def banned(r):
        return web.Response(status=418, headers={"Retry-After": "600"}, text="banned")

    async def ws(r):
        w = web.WebSocketResponse()
        await w.prepare(r)
        await w.send_str(json.dumps([{"s": "BTCUSDT", "q": "5000000000"}, {"s": "ETHUSDT", "q": "3000000000"},
                                     {"s": "USDCUSDT", "q": "9000000000"}, {"s": "ETHBTC", "q": "1"}]))
        await asyncio.sleep(5)
        return w

    fake = web.Application()
    fake.router.add_get("/ws/{tail:.*}", ws)
    fake.router.add_get("/stream", ws)
    fake.router.add_get("/api/{tail:.*}", banned)
    fr = web.AppRunner(fake)
    await fr.setup()
    fs = web.TCPSite(fr, "127.0.0.1", 0)
    await fs.start()
    port = fs._server.sockets[0].getsockname()[1]
    cfg = Settings()
    cfg.spot_rest = f"http://127.0.0.1:{port}"
    cfg.spot_ws = f"ws://127.0.0.1:{port}"
    cfg.enable_futures = False
    cfg.web_dist = str(tmp_path)
    runner = web.AppRunner(build_app(cfg))
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    api = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
    try:
        async with aiohttp.ClientSession() as s:
            await asyncio.sleep(3.5)
            h = await (await s.get(api + "/api/health")).json()
            assert h["markets"]["spot"]["symbols"] == 2, (h["loading"], h["universe_error"])  # BTC + ETH, stablecoin and non-USDT removed
            assert "live stream" in h["loading"]["spot"]
            assert h["ok"] is True
    finally:
        await runner.cleanup()
        await fr.cleanup()


async def test_real_money_key_from_website(tmp_path):
    from flowradar.server import TERMS_VERSION
    from flowradar.payments import Payments
    runner_x, base, log, state = await fake_exchange()
    cfg = Settings()
    cfg.enable_spot = cfg.enable_futures = False
    cfg.payments_enabled = True
    cfg.license_secret = "test-only-plan-secret"
    cfg.app_password = "owner-pass"
    cfg.public_view = True
    cfg.spot_trade_rest_live = cfg.futures_trade_rest_live = base  # the fake plays the REAL Binance API here
    cfg.allow_real_keys = "owner"
    cfg.real_trading_enabled = True  # this test checks the real-money path itself
    cfg.bot_data_dir = str(tmp_path / "bot")
    cfg.web_dist = str(tmp_path)
    runner = web.AppRunner(build_app(cfg))
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    api = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
    good = {"api_key": KEY, "api_secret": SECRET, "kind": "live", "accept_terms": True, "terms_version": TERMS_VERSION, "pin": "246810"}
    try:
        async with aiohttp.ClientSession() as s:
            async def add(body, headers=None):
                r = await s.post(api + "/api/accounts", json=body, headers=headers or {})
                return r.status, await r.json()
            st, j = await add(good)
            assert st == 403 and "owner" in j["error"]  # policy "owner": visitors can't add real keys
            tok = (await (await s.post(api + "/api/login", json={"password": "owner-pass"})).json())["token"]
            owner = {"Authorization": f"Bearer {tok}"}
            st, j = await add({**good, "accept_terms": False}, owner)
            assert st == 400 and "Terms" in j["error"]
            st, j = await add({**good, "pin": "12"}, owner)
            assert st == 400 and "PIN" in j["error"]
            state["withdrawals"] = True
            st, j = await add(good, owner)
            assert st == 400 and "WITHDRAWALS" in j["error"]  # keys that can withdraw are refused
            state["withdrawals"] = False
            st, j = await add({**good, "label": "real"}, owner)
            assert st == 200 and j["kind"] == "live" and j["account"]["info"]["futures"] is True
            h = {"X-FR-Account": j["token"]}
            status = await (await s.get(api + "/api/trade/status", headers=h)).json()
            assert status["mode"] == "live" and status["max_order_usd"] == cfg.web_real_max_order_usd
            order = {"market": "spot", "symbol": "XRPUSDT", "side": "BUY", "usd": 10, "confirm": True}
            assert status["paid_live_until"] == 0
            for tier in (None, "trial"):
                headers = h if tier is None else {**h, "X-FR-License": Payments(cfg).issue(tier, 1)[0]}
                r = await s.post(api + "/api/trade/order", json={**order, "pin": "246810"}, headers=headers)
                assert r.status == 402 and (await r.json())["feature"] == "live_trading"
            h["X-FR-License"] = Payments(cfg).issue("lite", 1)[0]
            assert (await (await s.get(api + "/api/trade/status", headers=h)).json())["paid_live_until"] > 0
            r = await s.post(api + "/api/trade/order", json=order, headers=h)
            assert r.status == 403 and "PIN" in (await r.json())["error"]  # no PIN -> refused
            r = await s.post(api + "/api/trade/order", json={**order, "pin": "000000"}, headers=h)
            assert r.status == 403
            r = await s.post(api + "/api/trade/order", json={**order, "pin": "246810"}, headers=h)
            assert r.status == 400  # right PIN: reaches the trader (XRPUSDT isn't tracked in this test setup)
            assert "not in FlowRadar" in (await r.json())["error"]
            assert (await s.get(api + "/api/bot", headers=h)).status in (200, 409)  # bot never uses real money
            raw = (tmp_path / "accounts" / "accounts.json").read_text()
            assert SECRET not in raw and "246810" not in raw
    finally:
        await runner.cleanup()
        await runner_x.cleanup()


async def test_post_only_limit_orders():
    runner_x, base, log, state = await fake_exchange()
    try:
        async with aiohttp.ClientSession() as s:
            t = trader(s, make_cfg(base))
            await t.place({"market": "futures", "symbol": "XRPUSDT", "side": "BUY", "type": "LIMIT", "price": 2.0, "usd": 20, "post_only": True})
            await t.place({"market": "spot", "symbol": "XRPUSDT", "side": "BUY", "type": "LIMIT", "price": 2.0, "usd": 20, "post_only": True})
            fut, spot = log[-2][2], log[-1][2]
            assert fut["timeInForce"] == "GTX" and fut["type"] == "LIMIT"
            assert spot["type"] == "LIMIT_MAKER" and "timeInForce" not in spot
    finally:
        await runner_x.cleanup()


async def test_order_rejects_invalid_and_non_finite_numbers():
    runner_x, base, log, state = await fake_exchange()
    try:
        async with aiohttp.ClientSession() as s:
            t = trader(s, make_cfg(base))
            for bad in ("abc", "nan", "inf", "-inf"):
                with pytest.raises(TradeError, match="valid number"):
                    await t.place({"market": "spot", "symbol": "XRPUSDT", "side": "BUY", "usd": bad})
                with pytest.raises(TradeError, match="valid number"):
                    await t.place({"market": "spot", "symbol": "XRPUSDT", "side": "BUY", "type": "LIMIT", "price": bad, "usd": 20})
    finally:
        await runner_x.cleanup()


async def test_cors_allows_delete_preflight(tmp_path):
    cfg = Settings()
    cfg.enable_spot = cfg.enable_futures = False
    cfg.web_dist = str(tmp_path)
    app = build_app(cfg)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    api = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
    try:
        async with aiohttp.ClientSession() as s:
            r = await s.options(api + "/api/accounts/me", headers={"Origin": "https://flowradar.dpdns.org"})
            assert r.status == 204
            assert "DELETE" in r.headers.get("Access-Control-Allow-Methods", "")
    finally:
        await runner.cleanup()


def test_auth_cleans_quoted_password_and_session_key():
    from flowradar.auth import Auth
    a_quoted = Auth('"my-secret-password-123"')
    a_plain = Auth("my-secret-password-123")
    assert a_quoted._key == a_plain._key
    assert not Auth('""').required

