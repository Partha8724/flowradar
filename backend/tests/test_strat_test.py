"""Test your own strategy: no look-ahead, stops counted the hard way, and bad settings refused."""
import random

import pytest

from flowradar.btc_strats import COST, Coin, StrategyHub
from flowradar.strat_test import clean, report, simulate

KEEP = (1 - COST) / (1 + COST)
DAY = 86_400_000


def walk(n=900, seed=3):
    g, p, out = random.Random(seed), 100.0, []
    for i in range(n):
        o = p * (1 + g.gauss(0, 0.002))
        p = o * (1 + g.gauss(0.0005, 0.03))
        out.append([i * DAY, o, max(o, p) * 1.01, min(o, p) * 0.99, p, 1.0])
    return out


def high(**kw):
    return clean({"entry": "high", "look": 3, "sl": 10, "tp": 20, **kw})


def flat_then(rows):
    """40 quiet candles, then a breakout candle that closes at 105, then the given candles, then quiet ones."""
    base = [[100, 101, 99, 100]] * 40 + [[100, 106, 100, 105]] + rows
    last = base[-1][3]
    base += [[last, last, last, last]] * 5
    return [[i * DAY, *x, 1.0] for i, x in enumerate(base)]


def test_buys_at_the_next_open_and_sells_at_the_target():
    r, still = simulate(flat_then([[106, 110, 104, 108], [108, 130, 107, 125]]), high())
    t = r.trades[0]
    assert t["entry_time"] == 41 * DAY and t["entry_price"] == 106
    assert t["reason"] == "Profit target" and t["exit_price"] == pytest.approx(127.2)
    assert t["profit"] == pytest.approx(1.2 * KEEP - 1, abs=1e-6) and still is None
    assert r.equity[-1][1] == pytest.approx(1.2 * KEEP)


def test_a_candle_that_touches_both_counts_as_a_loss_and_gaps_are_worse():
    t = simulate(flat_then([[100, 130, 80, 120]]), high())[0].trades[0]
    assert t["reason"] == "Stop-loss" and t["exit_price"] == pytest.approx(90)
    t = simulate(flat_then([[100, 101, 99, 100], [70, 75, 65, 72]]), high())[0].trades[0]
    assert t["reason"] == "Stop-loss" and t["exit_price"] == 70  # opened far below the stop


def test_time_limit_and_open_trade():
    rows = [[100, 101, 99, 100]] * 6
    t = simulate(flat_then(rows), high(hold=2))[0].trades[0]
    assert t["reason"] == "Time limit" and t["exit_time"] - t["entry_time"] == 2 * DAY
    r, still = simulate(flat_then(rows), high(tp=None))
    assert not r.trades and still and still["entry_price"] == 100


@pytest.mark.parametrize("rule", [
    {"entry": "cross", "fast": 5, "slow": 20, "flip": True, "sl": 8, "tp": 10},
    {"entry": "high", "look": 20, "sl": 8, "hold": 15},
    {"entry": "dip", "level": 45, "sl": 8, "tp": 6, "above": True}])
def test_the_future_never_changes_the_past(rule):
    s, rows = clean(rule), walk()
    full = simulate(rows, s)[0]
    assert len(full.trades) > 3
    for cut in (400, 555, 700):
        part = simulate(rows[:cut], s)[0]
        end = rows[cut - 1][0]
        assert part.trades == [t for t in full.trades if t["exit_time"] <= end]
        assert part.equity == full.equity[:len(part.equity)]
    # the money curve is exactly the trades multiplied together
    eq = 1.0
    for t in full.trades:
        eq *= 1 + t["profit"]
    if simulate(rows, s)[1] is None:
        assert full.equity[-1][1] == pytest.approx(eq, rel=1e-4)


def test_report_and_bad_settings():
    d = report(walk(), clean({"entry": "dip", "level": 30, "sl": 5, "tp": "4"}))
    assert d["stats"]["trades"] == len(d["trades"]) and d["stats"]["split"] and len(d["equity"]) <= 601
    assert d["stats"]["from"] == d["hold"][0][0]
    for bad in ({}, {"entry": "x"}, {"entry": "high", "look": 20}, {"entry": "high", "look": 20, "sl": "nan"}, {"entry": "high", "look": 1e9, "sl": 5},
                {"entry": "cross", "fast": 50, "slow": 20, "sl": 5}, {"entry": "dip", "level": 30, "sl": 0}, {"entry": "dip", "level": [1], "sl": 5}):
        with pytest.raises(ValueError):
            clean(bad)
    with pytest.raises(ValueError, match="history"):
        report(walk(50), clean({"entry": "high", "look": 100, "sl": 5}))


async def test_candles_come_back_from_disk_without_staying_in_memory(tmp_path):
    hub = StrategyHub(None, tmp_path, feed=object())
    c = hub.coins["BTCUSDT"] = Coin("BTCUSDT")
    c.candles, c.updated = {"1d": walk(100), "4h": []}, 1
    assert len(await hub.candles_for("BTCUSDT", "1d")) == 100
    hub.cdir.mkdir(parents=True)
    import json
    hub._file("BTCUSDT", "1d").write_text(json.dumps(walk(80)))
    c.candles = None
    assert len(await hub.candles_for("BTCUSDT", "1d")) == 80 and c.candles is None
