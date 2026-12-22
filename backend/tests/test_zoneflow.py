"""Live zones: every trade counted once, in the right zone, and nothing claimed that is not known."""
import pytest

from flowradar.engine import SymbolFlow
from flowradar.zoneflow import build, parse_zones, waiting, zone_stats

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
    assert s[0]["win"]["1m"] == pytest.approx([1, 500, 0]) and s[0]["win"]["5m"] == pytest.approx([2, 500, 300])
    assert s[0]["win"]["1h"] == pytest.approx([3, 700, 300]) and s[0]["visits"] == 3  # older than an hour is not counted
    assert s[1]["win"]["1h"] == pytest.approx([1, 999, 0]) and s[1]["win"]["5m"][0] == 0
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
    assert z["win"]["1m"] == {"trades": 2, "buy": 1000, "sell": 5000}  # the futures price is a little higher, it is the same place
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
