import time

from flowradar.engine import SymbolFlow
from flowradar.positions import PositionTracker, classify


def make(flows, events):
    return PositionTracker(rest=None, flows=lambda: flows, priority=lambda: [], threshold=lambda f: 100_000, on_event=events.append)


def test_classify():
    assert classify(1, 5) == "NEW_LONGS"
    assert classify(1, -5) == "NEW_SHORTS"
    assert classify(-1, 5) == "SHORTS_CLOSING"
    assert classify(-1, -5) == "LONGS_CLOSING"
    assert classify(0, 5) == "FLAT"


def test_open_interest_events():
    f = SymbolFlow("futures", "BTCUSDT")
    f.last_price = 100_000.0
    flows, events = {"BTCUSDT": f}, []
    pt = make(flows, events)
    t0 = time.time() - 30
    assert pt.add_oi("BTCUSDT", 1000.0, t0) is None  # first sample
    now_ms = int(time.time() * 1000)
    f.add_trade(now_ms, 100_000.0, 5.0, True, 1e12)  # $500K market buying
    ev = pt.add_oi("BTCUSDT", 1004.0, time.time())  # +4 BTC open interest = +$400K
    assert ev and ev["kind"] == "NEW_LONGS" and ev["usd"] == 400_000
    assert events == [ev]
    # small change -> no event
    assert pt.add_oi("BTCUSDT", 1004.2, time.time() + 1) is None
    # open interest falls while market sells -> longs closing
    f.add_trade(now_ms + 2000, 100_000.0, 9.0, False, 1e12)
    ev2 = pt.add_oi("BTCUSDT", 1000.0, time.time() + 3)
    assert ev2["kind"] == "LONGS_CLOSING"
    d = pt.detail("BTCUSDT")
    assert d["oi_coins"] == 1000.0 and d["oi_usd"] == 100_000_000
    assert len(d["events"]) == 2


def test_liquidations():
    f = SymbolFlow("futures", "ETHUSDT")
    f.last_price = 3000.0
    events = []
    pt = make({"ETHUSDT": f}, events)
    pt.on_liquidation({"e": "forceOrder", "o": {"s": "ETHUSDT", "S": "SELL", "q": "40", "p": "2990", "ap": "3000", "z": "40", "T": int(time.time() * 1000)}})
    pt.on_liquidation({"o": {"s": "ETHUSDT", "S": "BUY", "q": "1", "p": "3000", "ap": "3000", "z": "1", "T": int(time.time() * 1000)}})
    assert events[0]["kind"] == "LONG_LIQUIDATED" and events[0]["usd"] == 120_000
    assert len(events) == 1  # the $3K one is too small to announce
    liq = pt.detail("ETHUSDT")["liq_1h"]
    assert liq == {"long_usd": 120_000, "short_usd": 3000, "count": 2}
