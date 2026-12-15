import pytest

from flowradar.engine import SymbolFlow, classify
from flowradar.orderbook import LocalOrderBook, NeedResync, book_stats
from flowradar.universe import select_top


# ---------------- order book ----------------
def ev(U, u, b=(), a=(), pu=None):
    d = {"e": "depthUpdate", "E": 1, "U": U, "u": u, "b": [list(x) for x in b], "a": [list(x) for x in a]}
    if pu is not None:
        d["pu"] = pu
    return d


def test_spot_sync_and_apply():
    ob = LocalOrderBook("spot", "BTCUSDT")
    ob.on_event(ev(95, 99, b=[("100", "1")]))  # old, will be dropped
    ob.on_event(ev(100, 105, b=[("101", "2")], a=[("102", "3")]))
    ok = ob.apply_snapshot({"lastUpdateId": 102, "bids": [["100", "5"]], "asks": [["103", "1"]]})
    assert ok and ob.synced
    assert ob.bids == {100.0: 5.0, 101.0: 2.0}
    assert ob.asks == {102.0: 3.0, 103.0: 1.0}
    ob.on_event(ev(106, 106, b=[("101", "0")]))
    assert 101.0 not in ob.bids
    ob.on_event(ev(104, 105, b=[("99", "9")]))  # stale, ignored
    assert 99.0 not in ob.bids
    with pytest.raises(NeedResync):
        ob.on_event(ev(110, 111))


def test_spot_snapshot_too_old():
    ob = LocalOrderBook("spot", "BTCUSDT")
    ob.on_event(ev(200, 210))
    assert ob.apply_snapshot({"lastUpdateId": 150, "bids": [], "asks": []}) is False


def test_futures_pu_chain():
    ob = LocalOrderBook("futures", "BTCUSDT")
    ob.on_event(ev(90, 95, pu=89))
    ob.on_event(ev(96, 101, b=[("50", "1")], pu=95))
    assert ob.apply_snapshot({"lastUpdateId": 98, "bids": [], "asks": [["51", "2"]]})
    assert ob.bids == {50.0: 1.0}
    ob.on_event(ev(102, 104, a=[("51", "0")], pu=101))
    assert ob.asks == {}
    with pytest.raises(NeedResync):
        ob.on_event(ev(106, 107, pu=105))


def test_book_stats_wall():
    bids = [[100 - i, 1.0] for i in range(10)]
    asks = [[101 + i, 1.0] for i in range(10)]
    asks[3][1] = 50.0
    s = book_stats(bids, asks, wall_multiple=5)
    assert s["ask_wall"]["price"] == 104 and s["ask_wall"]["is_wall"]
    assert s["imbalance"] < 0


# ---------------- engine ----------------
def test_flow_windows_and_whales():
    f = SymbolFlow("spot", "BTCUSDT", quote_volume_24h=86_400_000)  # 1000 USDT / sec average
    f.started_at -= 10_000
    base = 1_700_000_000
    assert f.add_trade(base * 1000, 100.0, 10.0, True, whale_usd=500) is True  # $1000 buy, whale
    f.add_trade(base * 1000 + 10, 100.0, 2.0, False, whale_usd=500)  # $200 sell
    f.tick(base)
    w = f.window_stats("1m", 0.3, 2.0, 0.15)
    assert w["buy_usd"] == 1000 and w["sell_usd"] == 200
    assert w["delta_usd"] == 800 and w["whale_buys"] == 1
    assert f.cvd == 800
    # after 61 seconds the 1m window is empty, 5m still has it
    f.tick(base + 61)
    assert f.window_stats("1m", 0.3, 2.0, 0.15)["buy_usd"] == 0
    assert f.window_stats("5m", 0.3, 2.0, 0.15)["buy_usd"] == 1000


def test_spike_and_signal():
    f = SymbolFlow("spot", "X", quote_volume_24h=8_640_000)  # 100 USDT/s -> 6000 per minute
    f.started_at -= 10_000
    t = 1_700_000_000
    f.add_trade(t * 1000, 1.0, 30_000, True, whale_usd=1e12)  # 30k buys in one minute = 5x normal
    f.tick(t)
    w = f.window_stats("1m", 0.3, 2.0, 0.15)
    assert w["spike"] == pytest.approx(5.0, rel=0.01)
    assert w["signal"] == "HEAVY_BUY"
    assert classify(-0.5, 3, 0.3, 2, 0.15) == "HEAVY_SELL"
    assert classify(0.2, 1, 0.3, 2, 0.15) == "BUYING"
    assert classify(0.0, 9, 0.3, 2, 0.15) == "NEUTRAL"


# ---------------- universe ----------------
def test_select_top_filters():
    info = {"symbols": [
        {"symbol": "BTCUSDT", "baseAsset": "BTC", "quoteAsset": "USDT", "status": "TRADING", "filters": [{"filterType": "PRICE_FILTER", "tickSize": "0.01"}]},
        {"symbol": "USDCUSDT", "baseAsset": "USDC", "quoteAsset": "USDT", "status": "TRADING"},
        {"symbol": "ETHUSDT", "baseAsset": "ETH", "quoteAsset": "USDT", "status": "TRADING"},
        {"symbol": "OLDUSDT", "baseAsset": "OLD", "quoteAsset": "USDT", "status": "BREAK"},
        {"symbol": "BTCUPUSDT", "baseAsset": "BTCUP", "quoteAsset": "USDT", "status": "TRADING"},
        {"symbol": "ETHBTC", "baseAsset": "ETH", "quoteAsset": "BTC", "status": "TRADING"},
        {"symbol": "XAUUSDT", "baseAsset": "XAU", "quoteAsset": "USDT", "status": "TRADING", "contractType": "TRADIFI_PERPETUAL"},
    ]}
    tick = [
        {"symbol": "USDCUSDT", "quoteVolume": "9e9"},
        {"symbol": "BTCUSDT", "quoteVolume": "5e9"},
        {"symbol": "ETHUSDT", "quoteVolume": "3e9"},
        {"symbol": "OLDUSDT", "quoteVolume": "8e9"},
        {"symbol": "BTCUPUSDT", "quoteVolume": "7e9"},
        {"symbol": "XAUUSDT", "quoteVolume": "1e6"},
    ]
    top = select_top(info, tick, "futures", top_n=1, extra=["XAUUSDT", "MISSING"])
    assert list(top) == ["BTCUSDT", "XAUUSDT"]
    assert top["BTCUSDT"].tick_size == 0.01
    assert top["XAUUSDT"].extra


# ---------------- quantities & forex ----------------
def test_quantities_and_all_timeframes():
    f = SymbolFlow("spot", "XRPUSDT", quote_volume_24h=1e6)
    t = 1_700_000_000
    f.add_trade(t * 1000, 2.0, 50_000, True, whale_usd=1e12)   # 50k XRP bought = $100k
    f.add_trade(t * 1000, 2.0, 20_000, False, whale_usd=1e12)  # 20k XRP sold
    f.tick(t)
    w = f.window_stats("1m", 0.3, 2.0, 0.15)
    assert w["buy_qty"] == 50_000 and w["sell_qty"] == 20_000 and w["net_qty"] == 30_000
    assert w["volume_usd"] == 140_000
    tf = f.flows_compact()
    assert set(tf) == {"1m", "5m", "15m", "1h"}
    assert tf["1h"] == {"b": 100_000, "s": 40_000, "d": 60_000, "bq": 50_000, "sq": 20_000}
    f.tick(t + 120)
    assert f.flows_compact()["1m"]["b"] == 0 and f.flows_compact()["5m"]["b"] == 100_000


def test_forex_tick_pressure_and_change():
    import time as _t
    from flowradar.metals import MetalsState
    m = MetalsState()
    m.handle({"type": "info", "items": [{"symbol": "EURUSD", "digits": 5, "point": 0.00001, "day_open": 1.0800, "path": "Forex\\EURUSD"}]})
    now = int(_t.time() * 1000)
    prices = [1.0850, 1.0851, 1.0852, 1.0851, 1.0853]
    m.handle({"type": "ticks", "items": [{"symbol": "EURUSD", "bid": p, "ask": p + 0.0001, "time_msc": now + i} for i, p in enumerate(prices)]})
    v = m.view()["symbols"]["EURUSD"]
    assert v["category"] == "forex"
    assert v["spread_pips"] == 1.0
    assert v["chg_pct"] == pytest.approx((1.08535 - 1.08) / 1.08 * 100, abs=1e-3)
    p1 = v["pressure"]["1m"]
    assert (p1["up"], p1["down"], p1["ticks"]) == (3, 1, 5)


# ---------------- big orders (real vs flashed) ----------------
def test_wall_tracker_real_flash_pulled_filled():
    from flowradar.bigorders import WallTracker
    tr = WallTracker(persist_sec=10)
    bids = [[100.0, 1.0], [99.0, 5000.0], [98.0, 1.0]]   # $495k bid at 99
    asks = [[101.0, 1.0], [102.0, 1.0], [103.0, 1.0]]
    t0 = 1_000_000
    assert tr.update(bids, asks, 100_000, 100.5, t0) == []
    ev = tr.update(bids, asks, 100_000, 100.5, t0 + 11_000)
    assert ev and ev[0]["event"] == "placed" and ev[0]["side"] == "BID" and ev[0]["price"] == 99.0
    # cancelled while price stays above it -> pulled
    ev = tr.update([[100.0, 1.0], [99.0, 1.0], [98.0, 1.0]], asks, 100_000, 100.4, t0 + 12_000)
    assert ev[0]["event"] == "pulled"
    # flash: appears and disappears within 3s -> never reported, counted as flash
    big_ask = [[101.0, 1.0], [102.0, 4000.0], [103.0, 1.0]]
    tr.update(bids[:1] + [[99.0, 1.0], [98.0, 1.0]], big_ask, 100_000, 100.4, t0 + 13_000)
    assert tr.update(bids[:1] + [[99.0, 1.0], [98.0, 1.0]], asks, 100_000, 100.4, t0 + 15_000) == []
    assert len(tr.flashes) == 1
    # real ask that price trades through -> filled
    tr.update([[100.0, 1.0], [99.0, 1.0], [98.0, 1.0]], big_ask, 100_000, 100.4, t0 + 20_000)
    tr.update([[100.0, 1.0], [99.0, 1.0], [98.0, 1.0]], big_ask, 100_000, 100.4, t0 + 31_000)
    ev = tr.update([[102.0, 1.0], [101.5, 1.0], [101.0, 1.0]], [[102.5, 1.0], [103.0, 1.0], [104.0, 1.0]], 100_000, 102.1, t0 + 32_000)
    assert ev and ev[0]["event"] == "filled"


def test_wall_tracker_ignores_scrolled_out_levels():
    from flowradar.bigorders import WallTracker
    tr = WallTracker(persist_sec=0)
    tr.update([[100.0, 1.0], [99.0, 5000.0]], [[101.0, 1.0], [102.0, 1.0]], 100_000, 100.5, 0)
    # price jumps up: the 99 bid is now below the visible window -> no event
    assert tr.update([[110.0, 1.0], [109.0, 1.0]], [[111.0, 1.0], [112.0, 1.0]], 100_000, 110.5, 1000) == []


def test_today_from_daily_candle():
    from flowradar.today import parse_kline, today_row
    k = [0, "2.00", "2.50", "1.90", "2.40", "1000000", 0, "2300000", 54321, "600000", "1400000", "0"]
    r = today_row(parse_kline(k))
    assert r["buy_usd"] == 1_400_000 and r["sell_usd"] == 900_000 and r["net_usd"] == 500_000
    assert r["chg_pct"] == 20.0 and r["trades"] == 54321 and r["buy_qty"] == 600_000 and r["sell_qty"] == 400_000


def test_crypto_only_futures_and_1000_prefix():
    info = {"symbols": [
        {"symbol": "BTCUSDT", "baseAsset": "BTC", "quoteAsset": "USDT", "status": "TRADING", "contractType": "PERPETUAL"},
        {"symbol": "TSLAUSDT", "baseAsset": "TSLA", "quoteAsset": "USDT", "status": "TRADING", "contractType": "TRADIFI_PERPETUAL"},
        {"symbol": "XAUUSDT", "baseAsset": "XAU", "quoteAsset": "USDT", "status": "TRADING", "contractType": "TRADIFI_PERPETUAL"},
        {"symbol": "1000SHIBUSDT", "baseAsset": "1000SHIB", "quoteAsset": "USDT", "status": "TRADING", "contractType": "PERPETUAL"},
        {"symbol": "BTCUSDT_260327", "baseAsset": "BTC", "quoteAsset": "USDT", "status": "TRADING", "contractType": "CURRENT_QUARTER"},
    ]}
    tick = [{"symbol": s, "quoteVolume": v} for s, v in
            [("TSLAUSDT", "9e9"), ("BTCUSDT", "5e9"), ("XAUUSDT", "1e8"), ("1000SHIBUSDT", "1e7"), ("BTCUSDT_260327", "8e9")]]
    top = select_top(info, tick, "futures", top_n=10, extra=["XAUUSDT", "SHIBUSDT"])
    assert set(top) == {"BTCUSDT", "XAUUSDT", "1000SHIBUSDT"}
    assert top["1000SHIBUSDT"].extra
    with_stocks = select_top(info, tick, "futures", top_n=10, extra=["XAUUSDT"], include_tradfi=True)
    assert "TSLAUSDT" in with_stocks and "BTCUSDT_260327" not in with_stocks


def test_live_candles_from_trades():
    f = SymbolFlow("spot", "BTCUSDT", quote_volume_24h=1e9)
    t0 = 1_700_000_040  # inside a minute
    f.add_trade(t0 * 1000, 100.0, 1.0, True, 1e12)
    f.add_trade(t0 * 1000 + 10, 105.0, 1.0, False, 1e12)
    f.add_trade((t0 + 5) * 1000, 95.0, 2.0, True, 1e12)
    f.add_trade((t0 + 70) * 1000, 101.0, 1.0, True, 1e12)  # next minute
    c = f.candles(60)
    assert len(c) == 2
    t, o, h, l, cl, v, b = c[0]
    assert t == t0 // 60 * 60 and (o, h, l, cl) == (100.0, 105.0, 95.0, 95.0)
    assert v == 100 + 105 + 190 and b == 100 + 190


def test_today_from_kline_stream():
    import asyncio
    from flowradar.collector import MarketCollector
    from flowradar.config import Settings
    from flowradar.universe import SymbolInfo

    col = MarketCollector.__new__(MarketCollector)  # no network needed for message parsing
    col.market, col.cfg = "spot", Settings()
    col.flows = {"XRPUSDT": SymbolFlow("spot", "XRPUSDT")}
    col.symbols = {"XRPUSDT": SymbolInfo("XRPUSDT", "XRP", "USDT", "spot")}
    col.walls, col.on_whale, col.on_bigorder = {}, (lambda e: None), None
    col._on_msg("xrpusdt@kline_1d", {"k": {"o": "2.0", "h": "2.5", "l": "1.9", "c": "2.4", "v": "1000000", "q": "2300000",
                                            "V": "600000", "Q": "1400000", "n": 54321}})
    t = col.flows["XRPUSDT"].today
    assert t["buy_usd"] == 1_400_000 and t["sell_usd"] == 900_000 and t["trades"] == 54321 and t["chg_pct"] == 20.0
    asyncio.get_event_loop_policy()  # keep import used
