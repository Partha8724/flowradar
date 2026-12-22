"""Signals paused after the 22 Dec 2026 audit, coin/stop filters, and a record chain that two servers can't fork."""
from __future__ import annotations

import time

from flowradar.record import GENESIS, SignalRecord, chain_hash
from flowradar.signals import AUDIT, SETUP_NAMES, Setup, is_pegged, live_setups, tradable
from flowradar.tradedb import TradeDB
from flowradar.universe import is_stock_token

H = 3_600_000


def flat(n, px=1.0, wiggle=0.0002):
    return [[i * H, px, px * (1 + wiggle), px * (1 - wiggle), px, 1e6, 5e5] for i in range(n)]


def test_every_setup_is_paused_unless_the_owner_switches_it_on():
    assert live_setups("") == set()
    assert live_setups("breakout, breakdown,nonsense") == {"breakout", "breakdown"}
    assert set(AUDIT) == set(SETUP_NAMES)
    assert all(dev < 0 and held < 0 for dev, held, _ in AUDIT.values())  # what the test found, kept with the code


def test_stock_tokens_are_spotted_but_crypto_ending_in_b_is_not():
    assert all(is_stock_token(b) for b in ("NVDAB", "SOXLB", "SNDKB", "SOXSB"))
    assert not any(is_stock_token(b) for b in ("BNB", "ARB", "BTC", "PEPE", "USDC"))


def test_pegged_coins_tight_stops_and_stock_tokens_get_no_setups():
    peg = flat(600)
    assert is_pegged(peg, 599)
    moving = [[i * H, 100 + i, 101 + i, 99 + i, 100.5 + i, 1e6, 5e5] for i in range(600)]
    assert not is_pegged(moving, 599)
    wide = Setup(599, "LONG", "breakout", 100.0, 98.0, 104.0, 106.0)  # stop 2% away
    tight = Setup(599, "LONG", "breakout", 100.0, 99.5, 104.0, 106.0)  # stop 0.5% away: costs are 60% of the risk
    assert tradable("BTCUSDT", moving, wide)
    assert not tradable("BTCUSDT", moving, tight)
    assert not tradable("NVDABUSDT", moving, wide)
    assert not tradable("UUSDT", peg, Setup(599, "LONG", "breakout", 1.0, 0.98, 1.04, 1.06))


def row(rec: SignalRecord, key: str, t: int) -> dict:
    r = {"key": key, "published": t, "symbol": "BTCUSDT", "side": "LONG", "kind": "breakout", "candle": t, "entry": 100.0,
         "sl": 98.0, "tp1": 104.0, "tp2": 106.0, "prev_hash": rec.last_hash, "result": None, "closed": None, "exit": None,
         "ret_pct": None, "r": None}
    r["hash"] = chain_hash(r["prev_hash"], r)
    rec.rows.append(r)
    rec.keys.add(key)
    rec.pending.append(("add", r))
    return r


def test_two_servers_on_one_database_keep_one_straight_chain(tmp_path):
    db = TradeDB("", tmp_path / "r.db")
    a, b = SignalRecord(db), SignalRecord(db)
    a.load()
    b.load()
    row(a, "k1", 1)
    a.flush()
    row(b, "k1", 2)  # b missed a's write: same signal, and a stale head
    row(b, "k2", 3)
    b.flush()
    row(a, "k3", 4)  # and now a is the stale one
    a.flush()
    c = SignalRecord(db)
    c.load()
    assert [r["key"] for r in c.rows] == ["k1", "k2", "k3"]
    assert c.rows[0]["published"] == 1  # the first copy stored is the one kept
    assert c.verify() and c.chain_report()["forks"] == 0 and not a.pending and not b.pending


def test_chain_report_explains_breaks_without_repairing_them():
    rec = SignalRecord(None)
    rows, prev = [], GENESIS
    for i in range(5):
        r = {"key": f"k{i}", "published": 1000 + i, "entry": 100.0, "sl": 98.0, "tp1": 104.0, "tp2": 106.0, "prev_hash": prev}
        r["hash"] = chain_hash(prev, r)
        rows.append(r)
        if i != 1:
            prev = r["hash"]  # row 2 points to the same row as row 1: a fork
    rec.rows = rows
    rep = rec.chain_report()
    assert rec.verify() is False
    assert rep["forks"] == 1 and rep["edited"] == 0 and rep["unlinked"] == 0
    assert rep["last_break"] == 1002 and rep["intact_since"] == 1003
    rows[4]["entry"] = 99.0  # an edited row is still caught
    assert rec.chain_report()["edited"] == 1


def test_paused_setups_are_not_written_to_the_record(monkeypatch):
    monkeypatch.delenv("SIGNAL_SETUPS_LIVE", raising=False)
    from flowradar.signals import SignalEngine

    class Rec:
        pending = []

        def __init__(self):
            self.seen = []

        def observe(self, sym, cs, done):
            self.seen += done

        def update(self, sym, cs):
            return 0

    import random
    rnd = random.Random(5)
    t0 = (int(time.time() * 1000) // H - 500) * H
    p, cs = 100.0, []
    for i in range(500):
        o = p
        p *= 1 + rnd.gauss(0, 0.012)
        qv = rnd.uniform(1e6, 3e6) * (3 if rnd.random() < 0.08 else 1)
        cs.append([t0 + i * H, o, max(o, p) * 1.004, min(o, p) * 0.996, p, qv, qv * rnd.uniform(0.3, 0.7)])

    class Rest:
        async def get(self, path, params, retries=0):
            return [[x[0], x[1], x[2], x[3], x[4], 1, x[0] + H - 1, x[5], 1, 1, x[6], 0] for x in cs[-params["limit"]:]]

    import asyncio
    eng = SignalEngine(Rest(), lambda: {"BTCUSDT": None})
    eng.record = Rec()
    asyncio.run(eng.refresh_coin("BTCUSDT"))
    assert eng.hist["BTCUSDT"], "the setups are still worked out (for the coin chart and the past-results table)"
    assert eng.record.seen == []
    v = eng.view()
    assert v["paused"] and v["signals"] == [] and all(x["paused"] for x in v["setups"].values())
