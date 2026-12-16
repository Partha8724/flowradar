"""Part 2: windows after a restart, smoothed order-book reading, one whale size per coin."""
from __future__ import annotations

import inspect
import time

from flowradar import collector, server
from flowradar.engine import BOOK_SMOOTH_SEC, SymbolFlow


def _minute(sec: int, buy: float, sell: float) -> dict:
    return {"sec": sec, "o": 1.0, "h": 1.0, "l": 1.0, "c": 1.0, "buy_q": buy, "sell_q": sell, "buy_b": buy, "sell_b": sell, "trades": 10}


def test_backfill_makes_15m_and_1h_different_after_a_restart():
    f = SymbolFlow("spot", "BTCUSDT")
    start = int(f.started_at)
    assert f.coverage()["1h"][0] < 5  # just started: the hour is not collected yet
    base = start // 60 * 60
    mins = [_minute(base - 60 * i, 1000.0, 400.0 if i > 15 else 100.0) for i in range(1, 61)]
    assert f.backfill(mins) >= 59
    f.tick(int(time.time()))
    w15, w1h = f.window_stats("15m", 0.3, 2, 0.15), f.window_stats("1h", 0.3, 2, 0.15)
    assert w15["volume_usd"] < w1h["volume_usd"] and w15["delta_usd"] != w1h["delta_usd"]
    assert "1h" not in f.coverage() and "15m" not in f.coverage()


def test_without_backfill_the_window_says_collecting():
    f = SymbolFlow("spot", "ETHUSDT")
    f.started_at = time.time() - 12 * 60
    assert f.coverage()["1h"] == [12, 60] and "5m" not in f.coverage()


def test_order_book_reading_is_smoothed_for_people_but_raw_for_bots():
    f = SymbolFlow("spot", "BTCUSDT")
    t = 1_000.0
    for i in range(9):
        f.set_book({"bid_usd": 920.0, "ask_usd": 80.0, "imbalance": 0.84}, now=t + i)
    f.set_book({"bid_usd": 320.0, "ask_usd": 680.0, "imbalance": -0.36}, now=t + 9)  # one sudden flip
    v = f.book_view(now=t + 9)
    assert f.book["imbalance"] == -0.36  # the bots still read the raw book
    assert v["imbalance"] > 0.5 and v["smooth_sec"] == BOOK_SMOOTH_SEC  # people see the averaged reading
    assert v["imbalance_now"] == -0.36


def test_one_whale_threshold_function():
    assert "def whale_threshold" in inspect.getsource(collector.MarketCollector)
    src = inspect.getsource(server) + inspect.getsource(collector.MarketCollector._on_msg)
    assert "f.whale_threshold(self.cfg.whale_fraction" not in src  # every caller goes through MarketCollector.whale_threshold
