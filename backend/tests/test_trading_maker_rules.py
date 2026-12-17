"""Fixes for two live errors:
- "size/price rules for X aren't loaded yet" (coin list loaded from the live stream, no rules): rules are now
  fetched on demand from the same Binance server the order goes to.
- Binance -5022 (post-only order would cross): the bot's maker order is priced from that server's own best
  bid/ask (a demo account's prices differ from the live market), and re-priced once if the book moved."""
import aiohttp
from aiohttp import web

from flowradar.trading import TradeError, Trader
from flowradar.universe import SymbolInfo
from test_trading import KEY, SECRET, make_cfg  # noqa: F401


async def venue(book: dict, reject_first: list[int]):
    """A Binance stand-in with its own (demo) order book that rejects post-only orders that would cross."""
    sent: list[dict] = []

    async def time_(r):
        return web.json_response({"serverTime": 1_800_000_000_000})

    async def book_ticker(r):
        b = book[r.query["symbol"]]
        return web.json_response({"symbol": r.query["symbol"], "bidPrice": str(b[0]), "askPrice": str(b[1])})

    async def spot_info(r):
        return web.json_response({"symbols": [{"symbol": r.query.get("symbol", "SOLUSDT"), "filters": [
            {"filterType": "PRICE_FILTER", "tickSize": "0.01"}, {"filterType": "LOT_SIZE", "stepSize": "0.001", "minQty": "0.001"},
            {"filterType": "NOTIONAL", "minNotional": "5"}]}]})

    async def fut_info(r):
        return web.json_response({"symbols": [{"symbol": "DOGEUSDT", "filters": [
            {"filterType": "PRICE_FILTER", "tickSize": "0.00001"}, {"filterType": "LOT_SIZE", "stepSize": "1", "minQty": "1"},
            {"filterType": "MIN_NOTIONAL", "notional": "5"}]}]})

    async def order(r):
        p = dict(r.query)
        sent.append(p)
        bid, ask = book[p["symbol"]]
        price = float(p.get("price", 0))
        crosses = (p["side"] == "BUY" and price >= ask) or (p["side"] == "SELL" and price <= bid)
        if reject_first:
            reject_first.pop()
            return web.json_response({"code": -5022, "msg": "Due to the order could not be executed as maker, the Post Only order will be rejected."}, status=400)
        if crosses and (p.get("timeInForce") == "GTX" or p.get("type") == "LIMIT_MAKER"):
            return web.json_response({"code": -5022, "msg": "Post Only order will be rejected"}, status=400)
        return web.json_response({"orderId": 1, "status": "NEW", "symbol": p["symbol"]})

    app = web.Application()
    for t in ("/api/v3/time", "/fapi/v1/time"):
        app.router.add_get(t, time_)
    app.router.add_get("/api/v3/ticker/bookTicker", book_ticker)
    app.router.add_get("/fapi/v1/ticker/bookTicker", book_ticker)
    app.router.add_get("/api/v3/exchangeInfo", spot_info)
    app.router.add_get("/fapi/v1/exchangeInfo", fut_info)
    app.router.add_post("/api/v3/order", order)
    app.router.add_post("/fapi/v1/order", order)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    return runner, f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}", sent


async def test_missing_rules_are_fetched_instead_of_failing():
    runner, base, sent = await venue({"SOLUSDT": (150.0, 150.01)}, [])
    # as after a stream-only start: the coin is known but has no rules
    syms = {"spot": {"SOLUSDT": SymbolInfo("SOLUSDT", "SOL", "USDT", "spot")}, "futures": {}}
    try:
        async with aiohttp.ClientSession() as s:
            t = Trader(s, make_cfg(base), lambda m: syms[m], lambda m, sym: 150.0)
            res = await t.place({"market": "spot", "symbol": "SOLUSDT", "side": "BUY", "type": "MARKET", "usd": 20})
            assert res["ok"] and syms["spot"]["SOLUSDT"].step_size == 0.001 and syms["spot"]["SOLUSDT"].tick_size == 0.01
    finally:
        await runner.cleanup()


async def test_bot_maker_order_uses_the_accounts_own_book():
    # the live market says DOGE bid 0.40, but the demo account's book is lower: 0.38 / 0.3801
    runner, base, sent = await venue({"DOGEUSDT": (0.38, 0.3801)}, [])
    syms = {"spot": {}, "futures": {"DOGEUSDT": SymbolInfo("DOGEUSDT", "DOGE", "USDT", "futures")}}
    try:
        async with aiohttp.ClientSession() as s:
            t = Trader(s, make_cfg(base), lambda m: syms[m], lambda m, sym: 0.40)
            res = await t.place({"market": "futures", "symbol": "DOGEUSDT", "side": "BUY", "type": "LIMIT", "price": 0.40,
                                 "usd": 20, "post_only": True, "at_touch": True})
            assert res["ok"] and float(sent[-1]["price"]) == 0.38 and sent[-1]["timeInForce"] == "GTX"
    finally:
        await runner.cleanup()


async def test_bot_maker_order_is_repriced_once_if_the_book_moved():
    runner, base, sent = await venue({"DOGEUSDT": (0.38, 0.3801)}, [1])  # first try rejected with -5022
    syms = {"spot": {}, "futures": {"DOGEUSDT": SymbolInfo("DOGEUSDT", "DOGE", "USDT", "futures")}}
    try:
        async with aiohttp.ClientSession() as s:
            t = Trader(s, make_cfg(base), lambda m: syms[m], lambda m, sym: 0.40)
            res = await t.place({"market": "futures", "symbol": "DOGEUSDT", "side": "BUY", "type": "LIMIT", "price": 0.40,
                                 "usd": 20, "post_only": True, "at_touch": True})
            assert res["ok"] and len(sent) == 2 and float(sent[-1]["price"]) == 0.37999  # one tick behind the best bid
    finally:
        await runner.cleanup()


async def test_a_typed_price_is_never_changed():
    runner, base, sent = await venue({"DOGEUSDT": (0.38, 0.3801)}, [])
    syms = {"spot": {}, "futures": {"DOGEUSDT": SymbolInfo("DOGEUSDT", "DOGE", "USDT", "futures")}}
    try:
        async with aiohttp.ClientSession() as s:
            t = Trader(s, make_cfg(base), lambda m: syms[m], lambda m, sym: 0.38)
            try:
                await t.place({"market": "futures", "symbol": "DOGEUSDT", "side": "BUY", "type": "LIMIT", "price": 0.39, "usd": 20, "post_only": True})
                raise AssertionError("a crossing post-only order typed by a person must be refused, not moved")
            except TradeError as e:
                assert "5022" in str(e)
            assert float(sent[-1]["price"]) == 0.39 and len(sent) == 1
    finally:
        await runner.cleanup()
