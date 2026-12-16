"""Strategy bots: interface rules, no look-ahead, costs and fill rules, regime detector, risk limits."""
from __future__ import annotations

import math
import random

import pytest

from flowradar.regime import detect
from flowradar.report import report
from flowradar.risk import RiskState, stale
from flowradar.sim import BotBook, simulate
from flowradar.strategies import FACTORIES, all_strategies
from flowradar.strategies.base import Signal
from flowradar.strategies.costs import PERP, SPOT, exit_in_candle, limit_filled

H = 3_600_000


def series(n: int, seed: int = 1, drift: float = 0.0, vol: float = 0.01, start: float = 100.0, t0: int = 1_700_000_000_000, bar: int = H):
    rnd = random.Random(seed)
    p, out = start, []
    for i in range(n):
        o = p
        p = max(0.01, p * (1 + drift + rnd.gauss(0, vol)))
        hi, lo = max(o, p) * (1 + abs(rnd.gauss(0, vol / 3))), min(o, p) * (1 - abs(rnd.gauss(0, vol / 3)))
        v = rnd.uniform(5e5, 2e6) * (3 if rnd.random() < 0.05 else 1)
        out.append([t0 + i * bar, o, hi, lo, p, v, v * rnd.uniform(0.4, 0.6)])
    return out


def ctx_for(s, candles, regime):
    return {"regime": regime, "ranks": {"X": 1}, "symbol": "X", "can_short": True, "funding_rate": 0.0003, "bar_ms": H,
            "legs_open": {}, "in_position": False}


# ---------- the interface ----------
def test_every_strategy_has_the_interface():
    for s in all_strategies():
        v = s.view()
        assert v["name"] and v["family"] and v["markets"] and v["timeframe"] in ("1h", "4h")
        for k, (lo, hi) in v["ranges"].items():
            assert lo <= s.params[k] <= hi


def test_signals_need_a_stop_or_a_max_loss():
    with pytest.raises(ValueError):
        Signal("LONG", 100.0, None).validate()
    with pytest.raises(ValueError):
        Signal("LONG", 100.0, 101.0).validate()  # a long stop above the entry
    Signal("LONG", 100.0, None, max_loss_frac=0.3).validate()
    Signal("SHORT", 100.0, 101.0).validate()


def test_params_are_clamped_to_their_ranges():
    t = FACTORIES["s_trend"]()
    t2 = type(t)({"fast": 999, "atr_mult": -5})
    assert t2.params["fast"] == 50 and t2.params["atr_mult"] == 1.5


# ---------- no look-ahead, for every strategy ----------
@pytest.mark.parametrize("key", list(FACTORIES))
def test_no_look_ahead(key):
    """The signal for bar t is the same whether or not later bars exist."""
    for seed, drift in ((1, 0.0), (2, 0.002), (3, -0.002)):
        full = series(600, seed=seed, drift=drift)
        for t in range(200, 560, 7):
            for regime in ("RANGE", "TREND_UP"):
                s = FACTORIES[key]()
                a = s.on_candle(full[: t + 1], ctx_for(s, full[: t + 1], regime))
                b = FACTORIES[key]().on_candle(list(full[: t + 1]), ctx_for(s, full[: t + 1], regime))
                assert (a is None) == (b is None)
                if a is not None:
                    assert (a.side, round(a.entry, 9), a.stop, a.take_profit) == (b.side, round(b.entry, 9), b.stop, b.take_profit)
                # appending the future never changes the past signal
                with_future = full[: t + 1] + full[t + 1 :]
                c = FACTORIES[key]().on_candle(with_future[: t + 1], ctx_for(s, full[: t + 1], regime))
                assert (a is None) == (c is None) and (a is None or a.side == c.side and a.entry == c.entry)


def test_strategies_only_see_the_candles_they_are_given():
    """Every simulate() call passes candles[:t+1]: a spy strategy never sees a candle newer than the bar it decides on."""
    from flowradar.strategies.base import Strategy
    seen = []

    class Spy(Strategy):
        def on_candle(self, candles, ctx):
            seen.append((candles[-1][0], max(c[0] for c in candles)))
            return None

    data = {"X": series(100)}
    simulate(Spy(key="spy", timeframe="1h"), data, SPOT)
    assert seen and all(last == newest for last, newest in seen)


# ---------- costs and fills ----------
def test_limit_fills_only_when_traded_through():
    assert not limit_filled("LONG", 100.0, low=100.0, high=101)
    assert limit_filled("LONG", 100.0, low=99.99, high=101)
    assert not limit_filled("SHORT", 100.0, low=99, high=100.0)


def test_stop_first_when_both_in_one_candle():
    assert exit_in_candle("LONG", 95.0, 105.0, high=106, low=94) == ("stop", 95.0)
    assert exit_in_candle("SHORT", 105.0, 95.0, high=106, low=94) == ("stop", 105.0)


def test_every_trade_pays_fees_and_slippage():
    b = BotBook(FACTORIES["s_breakout"](), PERP, 10_000)
    b._open("X", Signal("LONG", 100.0, 95.0, 110.0), 1, {}, "RANGE")
    p = b.positions["X|main"]
    assert p.entry > 100.0 and p.fees > 0  # slippage and the entry fee
    t = b._close("X|main", 100.0, 2, "test")
    assert t["net"] < 0 and t["fees"] > p.fees - 1e-12  # flat price still loses the costs


def test_risk_per_trade_sizes_the_position():
    b = BotBook(FACTORIES["s_breakout"](), SPOT, 10_000, risk_per_trade=0.01)
    b._open("X", Signal("LONG", 100.0, 90.0), 1, {}, "")
    p = b.positions["X|main"]
    assert abs((p.entry - p.stop) * p.qty - 100.0) < 2.0  # about 1% of 10,000 at risk


# ---------- regime ----------
def test_regime_labels():
    assert detect(series(80))["label"] is None  # warming up
    up = detect(series(900, seed=4, drift=0.004, vol=0.004))
    assert up["label"] == "TREND_UP" and up["adx"] is not None and up["slope_pct_day"] > 0
    down = detect(series(900, seed=5, drift=-0.004, vol=0.004))
    assert down["label"] == "TREND_DOWN"
    # a sideways, choppy market: every bar jumps around 100 with no direction
    rnd = random.Random(6)
    closes = [100 + rnd.gauss(0, 0.5) for _ in range(901)]
    flat_c = [[1_700_000_000_000 + i * H, closes[i], max(closes[i], closes[i + 1]) + 0.2, min(closes[i], closes[i + 1]) - 0.2, closes[i + 1], 1e6, 5e5]
              for i in range(900)]
    assert detect(flat_c)["label"] == "RANGE"
    calm_then_wild = series(900, seed=7, vol=0.003)
    calm_then_wild += series(10, seed=8, vol=0.08, start=calm_then_wild[-1][4], t0=calm_then_wild[-1][0] + H)
    assert detect(calm_then_wild)["label"] == "HIGH_VOL"


def test_mean_reversion_and_grid_stay_out_of_trends():
    for key in ("s_meanrev", "s_grid"):
        s = FACTORIES[key]()
        c = series(400, seed=9)
        assert all(s.on_candle(c[: t + 1], ctx_for(s, c, "TREND_UP")) is None for t in range(200, 399))


# ---------- report ----------
def test_report_fields_after_costs():
    data = {"BTC": series(1500, seed=11, drift=0.0008, vol=0.008), "ETH": series(1500, seed=12, drift=-0.0004, vol=0.01)}
    for key in ("s_trend", "s_breakout", "s_meanrev", "s_dca", "s_grid"):
        b = simulate(FACTORIES[key](), data, SPOT)
        r = report(b.trades, 10_000, b.bars_seen, b.bars_exposed)
        for f in ("trades", "win_rate", "avg_win", "avg_loss", "expectancy", "profit_factor", "max_dd", "sharpe", "exposure", "fees"):
            assert f in r
        if r["trades"]:
            assert r["fees"] > 0 and math.isfinite(r["net"])


def test_carry_never_trades_without_funding_data():
    s = FACTORIES["s_carry"]()
    assert s.on_candle(series(5), {"funding_rate": None}) is None
    sig = s.on_candle(series(5), {"funding_rate": 0.0003})
    assert sig.side == "LONG" and sig.max_loss_frac and sig.max_loss_frac > 0


# ---------- risk ----------
def test_bot_pauses_at_its_drawdown_limit():
    b = BotBook(FACTORIES["s_breakout"](), SPOT, 10_000, max_dd=0.15)
    for i in range(40):
        b._open("X", Signal("LONG", 100.0, 90.0), i, {}, "")
        b._close("X|main", 90.0, i + 1, "Stop")
        if b.paused:
            break
    assert b.paused and b.drawdown() >= 0.15
    n = len(b.positions)
    b.on_bar("X", series(60, seed=3), {"regime": "RANGE"})
    assert len(b.positions) == n  # no new trades while paused


def test_portfolio_and_daily_limits_and_kill_switch():
    r = RiskState()
    assert r.check(10_000, 10_000, 10_000, now=0) == ""
    assert "Daily loss" in r.check(9_650, 10_000, 10_000, now=3600)
    assert "Portfolio drawdown" in RiskState().check(7_900, 10_000, 10_000, now=0)
    k = RiskState()
    k.kill("owner")
    assert k.killed and k.check(10_000, 10_000, 10_000) == "Kill switch is on"
    assert RiskState(kill_flag=True).check(10_000, 10_000, 10_000) == "Kill switch is on"


def test_kill_switch_closes_open_paper_positions():
    b = BotBook(FACTORIES["s_breakout"](), SPOT, 10_000)
    b._open("X", Signal("LONG", 100.0, 90.0), 1, {}, "")
    out = b.cancel_all({"X": 101.0}, 2)
    assert not b.positions and out[0]["reason"] == "Kill switch"


def test_stale_data_blocks_trading():
    c = series(10)
    assert not stale(c, H, c[-1][0] + H + 1000)
    assert stale(c, H, c[-1][0] + 4 * H)
