"""Bot results must be exact: targets fill at the target price, market exits pay slippage, losing coins are skipped."""
from __future__ import annotations

from collections import deque

from flowradar.arena import RECORD_MIN, Arena, PaperPos
from flowradar.bot import NF, Brain, _avg_fill
from flowradar.config import Settings


def _arena(tmp_path):
    brain = Brain(Settings(), tmp_path / "brain.json")
    return Arena(tmp_path / "arena.json", brain, lambda: {}, lambda s: None, lambda f: 1.0, lambda f: 1.0,
                 fee_bps=5.0, slip_bps=1.0, maker=True, maker_fee_bps=2.0)


def _pos(side="LONG", tp=40.0, sl=30.0):
    return PaperPos("whale", "BTCUSDT", side, 100_000.0, 1000.0, tp, sl, 3600, 0.8, "test", [0.0] * NF, True)


def test_take_profit_fills_at_the_target_not_better(tmp_path):
    ar = _arena(tmp_path)
    p = _pos()
    ar.open[("whale", "BTCUSDT")] = p
    ar._manage(("whale", "BTCUSDT"), p, 101_000.0, 1010.0)  # price jumped +100 bps past the +40 target
    rec = ar.history["whale"][-1]
    assert rec["reason"] == "Take profit"
    assert rec["net_bps"] == 40 - 2 - 2  # exactly the target, minus maker fee in and out
    assert abs(rec["exit"] - 100_400.0) < 1e-6


def test_stop_pays_slippage(tmp_path):
    ar = _arena(tmp_path)
    p = _pos(side="SHORT")
    ar.open[("whale", "BTCUSDT")] = p
    ar._manage(("whale", "BTCUSDT"), p, 100_400.0, 1010.0)  # -40 bps for a short -> stop
    rec = ar.history["whale"][-1]
    assert rec["reason"] == "Stop loss"
    assert rec["net_bps"] == -40 - 1 - 2 - 5  # move, slippage, maker entry fee, market exit fee
    assert rec["exit"] > 100_400.0  # buying back a short costs a bit more than the last price


def test_bot_skips_a_coin_where_it_keeps_losing_and_comes_back(tmp_path):
    ar = _arena(tmp_path)
    assert ar.record_ok("whale", "BTCUSDT")
    ar.record["whale|BTCUSDT"] = deque([-10.0] * RECORD_MIN, maxlen=20)
    assert not ar.record_ok("whale", "BTCUSDT") and ar.skipping("whale") == ["BTCUSDT"]
    assert ar.record_ok("whale", "ETHUSDT")  # other coins are not affected
    ar.record["whale|BTCUSDT"].extend([30.0] * 6)  # practice trades recover
    assert ar.record_ok("whale", "BTCUSDT")
    ar.save()
    assert list(_arena(tmp_path).record["whale|BTCUSDT"]) == list(ar.record["whale|BTCUSDT"])


def test_close_price_comes_from_the_real_fill():
    assert _avg_fill({"executedQty": "2", "cummulativeQuoteQty": "200.4"}, 100.0) == 100.2
    assert _avg_fill({"avgPrice": "99.9", "executedQty": "1"}, 100.0) == 99.9
    assert _avg_fill({"avgPrice": "150", "executedQty": "1"}, 100.0) == 0.0  # clearly wrong -> use the market price
    assert _avg_fill({}, 100.0) == 0.0


def test_strategy_stats_show_loss_size_and_the_last_two_years():
    import random
    from flowradar.btc_strats import STRATEGIES, run, stats
    random.seed(4)
    p, rows, t = 100.0, [], 1_483_228_800_000
    for i in range(3300):
        o = p
        p *= 1 + random.gauss(0.0008, 0.03)
        rows.append([t + i * 86_400_000, o, max(o, p) * 1.01, min(o, p) * 0.99, p, 1000])
    s = stats(run(rows, STRATEGIES[0]))
    assert s["avg_win"] > 0 and s["avg_loss"] > 0 and s["avg_trade"] is not None
    sp = s["split"]
    assert sp["older"]["trades"] + sp["recent"]["trades"] == s["trades"]
    assert sp["cut"] == rows[-1][0] - 730 * 86_400_000
    assert stats(run(rows[:500], STRATEGIES[0]))["split"] is None  # under 2 years of data: no split


def test_strategy_results_kept_small_in_memory():
    import random
    from flowradar.btc_strats import STRATEGIES, Coin, StrategyHub
    random.seed(2)
    p, rows = 100.0, []
    for i in range(4000):
        o = p
        p *= 1 + random.gauss(0.0005, 0.02)
        rows.append([1_483_228_800_000 + i * 14_400_000, o, max(o, p) * 1.01, min(o, p) * 0.99, p, 1000.0])
    h = StrategyHub.__new__(StrategyHub)
    h.strats = {s["key"]: s for s in STRATEGIES}
    c = Coin("XUSDT")
    c.candles = {"1d": rows[:700], "4h": rows}
    StrategyHub._compute(h, c)
    for k, r in c.results.items():
        assert len(r.equity) <= 601 and len(r.hold) <= 601 and len(r.events) <= 1
        assert c.summary[k]["trades"] == len(r.trades)  # the summary was made from the full curves first
