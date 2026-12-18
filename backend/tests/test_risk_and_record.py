"""Step 2: daily loss limit + cool-down on orders, and the public signal record."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from flowradar.guard import GuardBlocked, LossGuard
from flowradar.record import GENESIS, SignalRecord, chain_hash, decide, returns
from flowradar.signals import COST, Setup
from flowradar.tradedb import TradeDB

H = 3_600_000
NOON = datetime(2026, 12, 18, 12, tzinfo=timezone.utc).timestamp()


# ---------------- loss guard ----------------
def test_daily_loss_limit_blocks_new_orders_until_midnight(tmp_path):
    g = LossGuard(tmp_path / "g.json")
    g.set(50, 0, NOON)
    g.check("futures", 1000, NOON)  # first order of the day sets the start
    g.placed("futures", NOON)
    g.check("futures", 960, NOON + 60)  # down 40: fine
    with pytest.raises(GuardBlocked, match="Daily loss limit"):
        g.check("futures", 949, NOON + 120)
    with pytest.raises(GuardBlocked):  # stays blocked even if the account bounces back
        g.check("futures", 1010, NOON + 180)
    g.check("spot", 500, NOON + 180)  # spot has its own day
    g.check("futures", 949, NOON + 13 * 3600)  # next UTC day: a new start


def test_cool_down_only_while_down_on_the_day(tmp_path):
    g = LossGuard(None)
    g.set(0, 15, NOON)
    g.check("spot", 1000, NOON)
    g.placed("spot", NOON)
    g.check("spot", 1001, NOON + 60)  # up on the day: no wait
    g.placed("spot", NOON + 60)
    with pytest.raises(GuardBlocked, match="Cool-down"):
        g.check("spot", 990, NOON + 120)
    g.check("spot", 990, NOON + 60 + 15 * 60)


def test_looser_settings_wait_for_the_next_utc_day(tmp_path):
    g = LossGuard(tmp_path / "g.json")
    g.set(50, 10, NOON)
    v = g.set(0, 0, NOON + 60)  # switching it off mid-day
    assert v["daily_loss_usd"] == 50 and v["cooldown_min"] == 10
    assert v["pending"] and v["pending"]["daily_loss_usd"] == 0
    g2 = LossGuard(tmp_path / "g.json")  # kept after a restart
    assert g2.daily_loss_usd == 50 and g2.pending
    assert g2.view(NOON + 13 * 3600)["daily_loss_usd"] == 0  # off from 00:00 UTC
    g.set(30, 20, NOON)  # stricter: at once
    assert g.daily_loss_usd == 30 and g.cooldown_min == 20 and g.pending is None


def test_mixed_change_applies_the_stricter_half_now():
    g = LossGuard(None)
    g.set(100, 5, NOON)
    g.set(200, 30, NOON)  # higher limit (looser) but longer cool-down (stricter)
    assert g.daily_loss_usd == 100 and g.cooldown_min == 30
    assert g.pending["daily_loss_usd"] == 200


# ---------------- signal record ----------------
def candles(n, t0=0, px=100.0):
    return [[t0 + i * H, px, px * 1.001, px * 0.999, px, 1e6, 5e5] for i in range(n)]


def setup(t, side="LONG", entry=100.0, sl=98.0, tp1=104.0):
    return Setup(t, side, "breakout", entry, sl, tp1, tp1 * 1.02, ["test"])


def test_only_brand_new_signals_are_recorded():
    t0 = int(NOON * 1000) - 60 * H
    cs = candles(60, t0)
    now = (cs[-1][0] + H) / 1000 + 300  # five minutes after the newest candle closed
    rec = SignalRecord(None)
    old = setup(40)
    new = setup(59)
    assert rec.observe("BTCUSDT", cs, [(old, "open"), (new, "open"), (setup(59, "SHORT", 100, 102, 96), "win")], now) == 1
    assert rec.observe("BTCUSDT", cs, [(new, "open")], now) == 0  # never twice
    assert rec.rows[0]["prev_hash"] == GENESIS and rec.verify()
    # a restart that finds the same candle hours later doesn't add it after the fact
    rec2 = SignalRecord(None)
    assert rec2.observe("BTCUSDT", cs, [(new, "open")], now + 3 * 3600) == 0


def test_results_after_costs_and_the_hash_chain():
    t0 = int(NOON * 1000) - 60 * H
    cs = candles(60, t0)
    now = (cs[-1][0] + H) / 1000 + 60
    rec = SignalRecord(None)
    rec.observe("BTCUSDT", cs, [(setup(59), "open")], now)
    rec.observe("ETHUSDT", cs, [(setup(59, "SHORT", 100, 102, 96), "open")], now)
    assert rec.rows[1]["prev_hash"] == rec.rows[0]["hash"]
    cs.append([cs[-1][0] + H, 100, 104.5, 99.5, 104, 1e6, 5e5])  # BTC long reaches target 1
    assert rec.update("BTCUSDT", cs, now + 3600) == 1
    r = rec.rows[0]
    assert r["result"] == "win" and r["exit"] == 104.0
    assert r["ret_pct"] == pytest.approx((0.04 - 2 * COST) * 100, abs=1e-3)
    eth = list(cs)
    eth[-1] = [eth[-1][0], 100, 102.5, 99, 101, 1e6, 5e5]  # short hits its stop at 102
    rec.update("ETHUSDT", eth, now + 3600)
    assert rec.rows[1]["result"] == "loss" and rec.rows[1]["ret_pct"] < -2
    v = rec.view()
    assert v["wins"] == 1 and v["losses"] == 1 and v["chain_ok"] and v["rows"][0]["symbol"] == "ETHUSDT"
    rec.rows[0]["entry"] = 99.0  # an edited row breaks the chain
    assert rec.verify() is False


def test_same_candle_stop_and_target_counts_as_a_loss():
    cs = candles(3)
    cs[1] = [H, 100, 105, 97, 100, 1, 1]
    assert decide(cs, 0, "LONG", 100, 98, 104)[0] == "loss"


def test_expired_signal_closes_at_the_last_price():
    cs = candles(50)
    res, k, px = decide(cs, 0, "LONG", 100.0, 90.0, 120.0, horizon=48)
    assert res == "expired" and k == 48 and px == 100.0
    assert decide(candles(10), 0, "LONG", 100.0, 90.0, 120.0) is None  # still open


def test_returns_short_side():
    pct, r = returns("SHORT", 100.0, 102.0, 96.0)
    assert pct == pytest.approx((0.04 - 2 * COST) * 100, abs=1e-3) and r > 1.5


def test_record_is_kept_in_the_database_and_rows_are_never_rewritten(tmp_path):
    db = TradeDB("", tmp_path / "fr.db")
    t0 = int(NOON * 1000) - 60 * H
    cs = candles(60, t0)
    now = (cs[-1][0] + H) / 1000 + 60
    rec = SignalRecord(db)
    rec.load()
    rec.observe("BTCUSDT", cs, [(setup(59), "open")], now)
    rec.flush()
    cs.append([cs[-1][0] + H, 100, 104.5, 99.5, 104, 1e6, 5e5])
    rec.update("BTCUSDT", cs, now + 3600)
    rec.flush()
    again = SignalRecord(TradeDB("", tmp_path / "fr.db"))
    again.load()
    assert len(again.rows) == 1 and again.rows[0]["result"] == "win" and again.verify()
    db.signal_result({**again.rows[0], "result": "loss", "closed": 1, "exit": 1.0, "ret_pct": -9.0, "r": -1.0})
    assert db.signal_rows()[0]["result"] == "win"  # a result is written once
    db.signal_add(again.rows[0])  # adding the same signal again does nothing
    assert len(db.signal_rows()) == 1
    assert chain_hash(GENESIS, again.rows[0]) == again.rows[0]["hash"]
