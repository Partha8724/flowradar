"""The 10 BTC strategies: every shared rule from the spec, on hand-made candles."""
from __future__ import annotations

import random

import pytest

from flowradar.btc_strats import COST, STRATEGIES, BTCStrategies, clean_params, run, stats

D = 86_400_000


def candles(closes, highs=None, lows=None):
    out = []
    for i, c in enumerate(closes):
        h = highs[i] if highs else c
        lo = lows[i] if lows else c
        out.append([i * D, c, h, lo, c, 1.0])
    return out


def strat(t, **p):
    base = {"A": {"FAST": 2, "SLOW": 4, "TP": 0.04, "SL": 0.15}, "B": {"LOOK": 3, "TREND": 3, "TP": 0.04, "SL": 0.15},
            "C": {"FAST": 2, "SLOW": 4, "TP": 0.04, "LOCK": 0.03, "TRAIL": 0.10, "SL": 0.15}, "D": {"ENTRY": 3, "EXIT": 2}}[t]
    return {"key": "x", "name": "x", "group": "g", "tf": "1d", "type": t, "params": {**base, **p}}


def test_ten_strategies_with_the_spec_defaults():
    assert [s["key"] for s in STRATEGIES] == [f"b{i}" for i in range(1, 11)]
    b9, b10 = STRATEGIES[8], STRATEGIES[9]
    assert b9["tf"] == "4h" and b9["type"] == "C" and b9["params"] == {"FAST": 20, "SLOW": 200, "TP": 0.04, "LOCK": 0.02, "TRAIL": 0.08, "SL": 0.15}
    assert b10["params"] == {"ENTRY": 150, "EXIT": 75} and STRATEGIES[6]["params"]["TRAIL"] == 0.20


def test_highest_high_excludes_the_current_candle_and_costs_are_charged():
    # Donchian 3/2: candle 3 closes at 105 above the previous 3 highs (100) -> buy, even though its own high is 110
    # (one extra warm-up candle: a buy needs the condition to be FALSE on the candle before)
    cl = [100, 100, 100, 100, 105, 106, 90]
    hi = [100, 100, 100, 100, 110, 106, 90]
    r = run(candles(cl, hi, cl), strat("D"))
    assert r.events[0] == {"time": 4 * D, "kind": "BUY", "reason": "Buy", "price": 105}
    t = r.trades[0]
    assert t["reason"] == "Channel exit" and t["exit_price"] == 90  # 90 < lowest low of the 2 candles before (105)
    assert abs(t["profit"] - (90 / 105 * (1 - COST) / (1 + COST) - 1)) < 1e-6  # 0.1% fee + 0.05% slippage each side


def test_fresh_signal_rule_and_no_reentry_until_the_condition_resets():
    # type B, LOOK=3, TREND=3: price keeps making new highs -> condition stays true; TP hit -> exit; still true -> no rebuy
    cl = [100, 100, 100, 100, 101, 102, 106, 107, 108, 100, 109, 110]
    r = run(candles(cl), strat("B", TP=0.04))
    kinds = [(e["kind"], e["time"] // D) for e in r.events]
    assert kinds[0] == ("BUY", 4) and kinds[1] == ("SELL", 6)  # 106/101-1 >= 4%
    assert ("BUY", 7) not in kinds and ("BUY", 8) not in kinds  # condition never switched off
    assert ("BUY", 10) in kinds  # off at candle 9 (below the trend average), on again at 10


def test_type_c_uses_the_stop_loss_until_tp_then_the_locked_trailing_stop():
    s = strat("C", FAST=2, SLOW=3, TP=0.04, LOCK=0.03, TRAIL=0.10, SL=0.15)
    cl = [100, 100, 99, 98, 103, 104, 110, 120, 107, 106]  # buys at 103 (fast crosses above slow)
    r = run(candles(cl), s)
    buy = r.events[0]
    assert buy["kind"] == "BUY"
    entry = buy["price"]
    t = r.trades[0]
    # TP reached at 110 (+6.8%); peak 120 -> stop = max(entry*1.03, 120*0.9=108) = 108; 107 <= 108 -> trailing stop
    assert t["reason"] == "Trailing stop" and t["exit_price"] == 107 and max(entry * 1.03, 108) == 108


def test_type_c_stop_loss_before_tp():
    s = strat("C", FAST=2, SLOW=3, SL=0.10)
    cl = [100, 100, 99, 98, 103, 100, 95, 92]
    r = run(candles(cl), s)
    assert r.trades and r.trades[0]["reason"] in ("Stop loss", "Trend exit")
    if r.trades[0]["reason"] == "Stop loss":
        assert r.trades[0]["exit_price"] / r.trades[0]["entry_price"] - 1 <= -0.10


def test_live_status_shows_targets_and_the_locked_stop():
    s = strat("C", FAST=2, SLOW=3, TP=0.04, LOCK=0.03, TRAIL=0.10)
    r = run(candles([100, 100, 99, 98, 103, 104, 110, 120]), s)
    st = r.status
    assert st["in_trade"] and st["locked"] and abs(st["stop_level"] - 108) < 1e-9 and st["lock_pct"] == 0.03
    r2 = run(candles([100, 100, 99, 98, 103, 104]), s)
    assert r2.status["in_trade"] and not r2.status["locked"] and abs(r2.status["take_profit"] - 103 * 1.04) < 1e-9


@pytest.mark.parametrize("key", [s["key"] for s in STRATEGIES])
def test_no_future_data(key):
    """Signals up to candle k are the same whether or not later candles exist."""
    rnd = random.Random(3)
    p, cl, hi, lo = 100.0, [], [], []
    for _ in range(700):
        p *= 1 + rnd.gauss(0.0015, 0.03)
        cl.append(p)
        hi.append(p * 1.01)
        lo.append(p * 0.99)
    s = next(x for x in STRATEGIES if x["key"] == key)
    s = {**s, "params": {k: (max(2, v // 4) if isinstance(v, int) else v) for k, v in s["params"].items()}}  # shorter lengths, more trades
    full = run(candles(cl, hi, lo), s)
    for k in (300, 450, 600):
        part = run(candles(cl[:k], hi[:k], lo[:k]), s)
        assert part.events == [e for e in full.events if e["time"] < k * D]


def test_stats_and_buy_and_hold():
    r = run(candles([100, 100, 100, 100, 105, 106, 90], [100, 100, 100, 100, 110, 106, 90], [100, 100, 100, 100, 105, 106, 90]), strat("D"))
    st = stats(r)
    assert st["trades"] == 1 and st["win_rate"] == 0 and st["dollar_became"] < 1 and st["max_drawdown"] < 0
    assert abs(st["hold_became"] - 0.9 * (1 - COST) / (1 + COST)) < 1e-4


def test_settings_are_validated():
    p = {"FAST": 20, "SLOW": 200, "TP": 0.04, "SL": 0.15}
    assert clean_params("A", {"TP": "0.05"}, p)["TP"] == 0.05
    for bad in ({"FAST": 300}, {"SL": 5}, {"NOPE": 1}, {"TP": "x"}):
        with pytest.raises(ValueError):
            clean_params("A", bad, p)


class FakeRest:
    def __init__(self, n_days=400):
        rnd = random.Random(5)
        self.k = {}
        for tf, step, n in (("1d", D, n_days), ("4h", D // 6, n_days * 6)):
            p, rows = 1000.0, []
            for i in range(n):
                o = p
                p *= 1 + rnd.gauss(0.001, 0.02)
                t0 = 1_483_228_800_000 + i * step
                rows.append([t0, o, max(o, p) * 1.005, min(o, p) * 0.995, p, 1.0, t0 + step - 1])
            self.k[tf] = rows

    async def get(self, path, params, retries=0):
        rows = [r for r in self.k[params["interval"]] if r[0] >= params["startTime"]]
        return rows[: params["limit"]]


class Info:
    def __init__(self, v):
        self.quote_volume_24h, self.base = v, ""


SYMS = {"BTCUSDT": Info(9e9), "ETHUSDT": Info(5e9), "SOLUSDT": Info(1e9), "DOGEUSDT": Info(5e8)}


async def test_any_coin_downloads_in_pages_and_settings_apply_to_all(tmp_path):
    hub = BTCStrategies(FakeRest(), tmp_path, symbols_fn=lambda: SYMS)
    c = await hub.ensure("ETHUSDT")
    assert len(c.candles["4h"]) == 2400 and len(c.candles["1d"]) == 400  # 3 pages of 1000 for 4h
    v = hub.view("ETHUSDT")
    assert v["symbol"] == "ETHUSDT" and not v["loading"] and len(v["strategies"]) == 10 and all(s["stats"] for s in v["strategies"])
    hub.set_params("b1", {"TP": 0.05})
    assert BTCStrategies(FakeRest(), tmp_path).strats["b1"]["params"]["TP"] == 0.05  # remembered
    await hub.ensure("ETHUSDT")
    assert hub.view("ETHUSDT")["strategies"][0]["stats"]  # recalculated with the new setting
    hub.set_params("b1", None)
    assert hub.strats["b1"]["params"]["TP"] == 0.04
    d = hub.detail("ETHUSDT", "b7")
    assert d["equity"] and d["hold"] and d["defaults"]["TRAIL"] == 0.20 and d["symbol"] == "ETHUSDT"


async def test_board_covers_the_top_coins_and_unknown_coins_are_refused(tmp_path):
    hub = BTCStrategies(FakeRest(), tmp_path, symbols_fn=lambda: SYMS)
    assert hub.board_symbols()[:2] == ["BTCUSDT", "ETHUSDT"]
    for s in hub.board_symbols():
        await hub.ensure(s, touch=False)
    b = hub.board()
    assert len(b["coins"]) == 4 and all(not r["loading"] and len(r["cells"]) == 10 for r in b["coins"])
    assert hub.valid("SOLUSDT") and not hub.valid("FAKEUSDT") and not hub.valid("../x")


async def test_candles_leave_memory_but_results_stay(tmp_path):
    import time as _t
    hub = BTCStrategies(FakeRest(), tmp_path, symbols_fn=lambda: SYMS)
    c = await hub.ensure("SOLUSDT")
    c.used = _t.time() - 10_000
    await hub.ensure("SOLUSDT", touch=False)
    assert c.candles is None and c.results  # dropped from memory, kept on disk
    c2 = await hub.ensure("SOLUSDT")
    assert c2.candles and len(c2.candles["1d"]) == 400  # read back from disk


class StubbornRest(FakeRest):
    """Ignores startTime and always returns the newest rows (like a cache or a mirror): must not loop forever."""
    async def get(self, path, params, retries=0):
        return self.k[params["interval"]][-params["limit"]:]


async def test_download_stops_when_the_source_ignores_the_start_time(tmp_path):
    import asyncio
    hub = BTCStrategies(StubbornRest(), tmp_path, symbols_fn=lambda: SYMS)
    c = await asyncio.wait_for(hub.ensure("BTCUSDT"), 5)
    assert 0 < len(c.candles["4h"]) <= 1000
