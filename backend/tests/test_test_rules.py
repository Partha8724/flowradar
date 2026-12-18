"""The 3 paper-only test rules, the shared risk guard, and the guard in the arena and strategy bots."""
from __future__ import annotations

import asyncio
import math
import random

from flowradar.arena import ARENA_RISK
from flowradar.risk import GateLimits, RiskGate, atr_stop, position_size, stop_ok
from flowradar.sim import BotBook
from flowradar.strategies import FACTORIES
from flowradar.strategies.base import Signal
from flowradar.strategies.costs import Costs
from flowradar.testrules import BY_KEY, COST, GENESIS, H, PaperRules, chain_hash, check, simulate

T0 = 1_780_000_000_000 // (4 * H) * (4 * H)


def uptrend(n: int, step: int, seed: int = 1, drift: float = 0.002, vol: float = 0.004) -> list[list[float]]:
    rnd = random.Random(seed)
    c, out = 100.0, []
    for i in range(n):
        o = c
        c = c * math.exp(drift + rnd.gauss(0, vol))
        out.append([T0 + i * step, o, max(o, c) * 1.001, min(o, c) * 0.999, c])
    return out


# ---------------------------------------------------------------- the rules
def test_negative_funding_dip_rule_fires_only_with_all_three_parts():
    r1 = BY_KEY["r1"]
    bars = uptrend(300, 4 * H)
    o = bars[-1][4]
    bars.append([bars[-1][0] + 4 * H, o, o * 1.001, o * 0.985, o * 0.988])  # a hard drop, still far above the average
    close = bars[-1][0] + 4 * H
    seen = check(r1, bars, {"funding": [(close - 3 * H, -0.0001)]})
    assert seen and seen["ret_z"] < -1 and seen["trend_up"] and seen["funding"] < 0
    assert check(r1, bars, {"funding": [(close - 3 * H, 0.0001)]}) is None  # positive funding: no
    assert check(r1, bars, {"funding": [(close - 20 * H, -0.0001)]}) is None  # funding too old: no guess
    assert check(r1, bars, {}) is None  # no funding data: no signal
    assert check(r1, bars[:-1], {"funding": [(close - 3 * H, -0.0001)]}) is None  # a normal candle: no


def test_open_interest_flush_rule():
    r3 = BY_KEY["r3"]
    bars = uptrend(200, 4 * H, seed=2)
    rnd = random.Random(5)
    oi, v = [], 1e9
    last_close = bars[-1][0] + 4 * H
    for t in range(bars[0][0], last_close + 1, H):
        v *= math.exp(rnd.gauss(0, 0.004))
        oi.append((t, v))
    oi[-1] = (oi[-1][0], oi[-1][1] * 0.8)  # 20% of open interest gone in the last hour
    assert check(r3, bars, {"oi": oi})
    assert check(r3, bars, {"oi": oi[:-20]}) is None  # open interest data stopped: no signal


def test_top_traders_turn_long_rule():
    r2 = BY_KEY["r2"]
    rnd = random.Random(7)
    c, bars = 100.0, []
    for i in range(500):
        o = c
        c = c * math.exp(-0.002 + rnd.gauss(0, 0.002))  # a clean fall
        bars.append([T0 + i * H, o, max(o, c) * 1.0005, min(o, c) * 0.9995, c])
    top, v = [], 1.0
    for b in bars:
        v *= math.exp(rnd.gauss(0, 0.003))
        top.append((b[0] + H, v))
    assert check(r2, bars, {"top": top}) is None
    top[-1] = (top[-1][0], top[-1][1] * 1.3)  # top traders add longs fast
    seen = check(r2, bars, {"top": top})
    assert seen and seen["breakdown"] and seen["clean_trend"] > 0.35 and seen["top_chg_z"] > 2


# ---------------------------------------------------------------- the trade, as tested
def bar(t, o, h, l, c):
    return [T0 + t * 4 * H, o, h, l, c]


def test_trade_target_stop_gap_and_time_exit():
    r = BY_KEY["r1"]  # SHORT, target 0.5 ATR, stop 3 ATR, 24 candles
    a = 2.0
    base = [bar(0, 100, 101, 99, 100)]
    assert simulate(r, base, 0, a)["state"] == "waiting"
    t = simulate(r, base + [bar(1, 100, 100.5, 98.5, 99)], 0, a)  # target 99 reached
    assert t["state"] == "closed" and t["why"] == "target" and t["exit"] == 99
    assert abs(t["ret"] - (0.01 - COST)) < 1e-12
    t = simulate(r, base + [bar(1, 100, 106.5, 98.5, 99)], 0, a)  # stop 106 and target in one candle: stop first
    assert t["why"] == "stop" and t["exit"] == 106
    t = simulate(r, base + [bar(1, 100, 100.5, 99.5, 100), bar(2, 108, 109, 107, 108)], 0, a)  # gap past the stop
    assert t["why"] == "stop" and t["exit"] == 108
    flat = base + [bar(k, 100, 100.4, 99.6, 100.1) for k in range(1, 30)]
    t = simulate(r, flat, 0, a)
    assert t["why"] == "time" and t["closed"] == flat[24][0] + 4 * H
    assert simulate(r, flat[:10], 0, a)["state"] == "open"
    # a short pays funding when it is negative
    t = simulate(r, flat, 0, a, [(flat[3][0], -0.001)])
    assert abs(t["funding"] + 0.001) < 1e-12 and abs(t["ret"] - ((1 - 100.1 / 100) - COST - 0.001)) < 1e-12


# ---------------------------------------------------------------- the engine, record and paper bot
class FakeExchange:
    def __init__(self) -> None:
        self.bars = uptrend(300, 4 * H)
        self.fund = -0.0001
        self.calls = 0

    async def fetch(self, sym, tf):
        self.calls += 1
        if tf == "1h":
            raise RuntimeError("HTTP 451")
        close = self.bars[-1][0] + 4 * H
        return [list(b) for b in self.bars], {"funding": [(close - 3 * H, self.fund)], "oi": []}, "Binance"

    def add(self, o, h, l, c):
        self.bars.append([self.bars[-1][0] + 4 * H, o, h, l, c])


def run(x):
    return asyncio.run(x)


def test_engine_records_new_signals_and_fills_results_with_a_valid_chain():
    ex = FakeExchange()
    pr = PaperRules(ex.fetch, coins=["BTCUSDT"])
    o = ex.bars[-1][4]
    ex.add(o, o * 1.001, o * 0.985, o * 0.988)
    now = (ex.bars[-1][0] + 4 * H) / 1000 + 300
    assert run(pr.step(now)) == 1
    row = pr.rows[0]
    assert row["rule"] == "r1" and row["state"] == "waiting" and row["prev_hash"] == GENESIS
    assert row["hash"] == chain_hash(GENESIS, row) and pr.verify()
    assert "1h" in " ".join(pr.errors)  # the failing source is reported, not hidden
    assert run(pr.step(now + 60)) == 0  # same candle: nothing new, nothing fetched again
    # next candle opens at the close and reaches the target (0.5 ATR below)
    c = ex.bars[-1][4]
    ex.add(c, c * 1.001, c * 0.95, c * 0.96)
    run(pr.step(now + 4 * 3600))
    row = pr.rows[0]
    assert row["state"] == "closed" and row["why"] == "target" and row["entry"] == c
    assert row["ret_pct"] > 0 and row["paper"]["taken"] and row["paper"]["pnl"] > 0
    assert abs(row["paper"]["risk_usd"] - 100) < 0.01  # 1% of the 10,000 pretend account at risk
    assert pr.equity > 10_000 and pr.verify()
    v = pr.view()
    assert v["live"]["closed"] == 1 and v["rules"][0]["live"]["wins"] == 1 and v["chain_ok"]
    row["atr"] = 123.0  # anyone editing a row breaks the chain
    assert not pr.verify()


def test_old_candles_are_never_added_after_the_fact():
    ex = FakeExchange()
    pr = PaperRules(ex.fetch, coins=["BTCUSDT"])
    o = ex.bars[-1][4]
    ex.add(o, o * 1.001, o * 0.985, o * 0.988)
    late = (ex.bars[-1][0] + 4 * H) / 1000 + 5 * 3600  # the source lagged a whole candle
    assert run(pr.step(late)) == 0 and not pr.rows


def test_paper_bot_respects_its_risk_limits():
    pr = PaperRules(lambda s, t: None)
    now = T0 / 1000
    for k in range(6):
        row = {"symbol": f"C{k}USDT", "entry": 100.0, "sl": 103.0, "state": "open"}
        pr.rows.append(row)
        pr._paper_open(row, now)
    taken = [r for r in pr.rows if r["paper"]["taken"]]
    assert len(taken) == 5 and "limit 5" in pr.rows[-1]["paper"]["skipped"]
    same = {"symbol": "C0USDT", "entry": 100.0, "sl": 103.0, "state": "open"}
    pr.rows.append(same)
    pr._paper_open(same, now)
    assert not same["paper"]["taken"]
    # three losses in a row pause the bot
    for r in taken[:3]:
        r.update(state="closed", ret_pct=-3.2, why="stop")
        pr._paper_close(r, now)
    nxt = {"symbol": "ZUSDT", "entry": 100.0, "sl": 103.0, "state": "open"}
    pr._paper_open(nxt, now + 60)
    assert not nxt["paper"]["taken"] and ("losses in a row" in nxt["paper"]["skipped"] or "Daily loss" in nxt["paper"]["skipped"])


# ---------------------------------------------------------------- the shared risk guard
def test_position_size_and_atr_stop():
    assert abs(position_size(10_000, 0.01, 100, 95) - 20) < 1e-9  # 5 per coin x 20 coins = 100 = 1%
    assert position_size(10_000, 0.01, 100, 99.9, max_notional_frac=1.0) == 100  # capped at 1x the account
    assert position_size(10_000, 0.01, 100, 100) == 0 and position_size(0, 0.01, 100, 95) == 0
    assert atr_stop("LONG", 100, 2, 3) == 94 and atr_stop("SHORT", 100, 2, 3) == 106
    assert stop_ok(20, 10, 2.5) and not stop_ok(30, 10, 2.5)


def test_gate_daily_loss_streak_drawdown_and_open_limits():
    g = RiskGate(GateLimits(daily_loss=0.03, loss_streak=3, streak_pause_sec=3600, max_dd=0.15, max_open=2, max_per_coin=1))
    day = 1_780_000_000.0 // 86400 * 86400 + 3600
    assert g.reason(day, equity=10_000) == ""
    assert "limit 2" in g.reason(day, equity=10_000, open_total=2)
    assert "this coin" in g.reason(day, equity=10_000, open_coin=1)
    g.on_close(-200, day, 9_800)
    g.on_close(+50, day, 9_850)
    g.on_close(-160, day, 9_690)
    assert "Daily loss" in g.reason(day + 60, equity=9_690)  # 310 lost of a 10,000 day start
    assert g.reason(day + 86400, equity=9_690) == ""  # a new UTC day starts fresh
    for _ in range(3):
        g.on_close(-10, day + 86400, 9_680)
    assert "losses in a row" in g.reason(day + 86400 + 60, equity=9_660)
    assert g.reason(day + 86400 + 3700, equity=9_660) == ""
    g.peak = 12_000
    assert "Drawdown" in g.reason(day + 86400 + 3700, equity=10_000)


def test_arena_guard_in_bps_and_stop_cap():
    g = RiskGate(ARENA_RISK, unit="bps")
    now = 1_780_000_000.0
    assert g.allow(now, open_total=0, open_coin=0, stop_dist=25, target_dist=40)
    assert not g.allow(now, stop_dist=60, target_dist=20) and "wider than the target" in g.last_reason
    assert not g.allow(now, open_total=3)
    for _ in range(5):
        g.on_close(-30, now)
    assert not g.allow(now + 10) and "losses in a row" in g.last_reason
    g.paused_until = 0
    for _ in range(4):
        g.on_close(-40, now)
        g.on_close(1, now)
    assert not g.allow(now + 10) and "Daily loss" in g.last_reason  # -306 bps today
    s = g.state(now)
    assert s["blocked"] >= 4 and s["reason"]


def test_strategy_bot_stops_new_trades_after_daily_loss():
    b = BotBook(FACTORIES["s_breakout"](), Costs(0.0, 0.0, 0.0), 10_000)
    day_ms = 1_780_000_000_000 // 86_400_000 * 86_400_000
    for k in range(2):
        b._open("X", Signal("LONG", 100.0, 80.0), day_ms + k, {}, "")
        b._close("X|main", 60.0, day_ms + k + 1, "Stop")  # gapped past the stop: about 2% lost each time
    assert b._held(day_ms + 10) and "Daily loss" in b.risk_note
    assert not b._held(day_ms + 86_400_000)  # next UTC day
    st = b.state()
    b2 = BotBook(FACTORIES["s_breakout"](), Costs(0.0, 0.0, 0.0), 10_000)
    b2.load_state(st)
    assert b2.gate.day_pnl == b.gate.day_pnl
