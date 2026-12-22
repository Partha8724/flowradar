"""Bot arena: a bot above zero by luck is "unproven" (never ranked, best or copied); trades two servers both stored count once."""
from __future__ import annotations

import random

from flowradar.arena import MIN_TRADES_FOR_RANKING, STRATEGIES, Arena, dedupe
from flowradar.tradedb import TradeDB


def make(tmp_path, db=None):
    return Arena(tmp_path / "bot" / "arena.json", None, lambda: {}, lambda s: None, lambda f: 1e9, lambda f: 1e9, db=db)  # type: ignore[arg-type]


def add(a, key, nets, t0=1_700_000_000_000):
    for i, net in enumerate(nets):
        a.stats[key].add(net, net > 0, t0 + i * 60_000)


def test_a_bot_barely_above_zero_is_unproven_not_best(tmp_path):
    a = make(tmp_path)
    noisy, steady = STRATEGIES[0].key, STRATEGIES[1].key
    rnd = random.Random(3)
    nets = [rnd.choice([30.0, -29.0]) for _ in range(93)]  # like Trend Rider on 22 Dec: about +0.4 bps a trade, big swings
    nets[0] += 100 - sum(nets) if sum(nets) <= 0 else 0
    add(a, noisy, nets)
    b = {r["key"]: r for r in a.board()}
    assert b[noisy]["pnl_bps"] > 0 and b[noisy]["status"] == "unproven" and b[noisy]["rank"] is None
    assert a.best() is None and a.best(min_trades=30) is None  # copy-best follows nobody
    add(a, steady, [6.0, 4.0, 5.0, 7.0, 3.0] * 8)  # clearly and steadily above zero
    b = {r["key"]: r for r in a.board()}
    assert b[steady]["status"] == "ranked" and b[steady]["rank"] == 1 and b[steady]["t"] > 2
    assert a.best() == steady


def test_trades_stored_twice_by_two_servers_count_once(tmp_path):
    db = TradeDB("", tmp_path / "f.db")
    k = STRATEGIES[2].key
    row = {"bot": k, "symbol": "SOLUSDT", "side": "LONG", "entry": 59.6, "exit": 59.444055, "opened": 1797802751083,
           "closed": 1797803105722, "net_bps": -33.2, "win": False, "right": False, "reason": "Stop loss", "why": "x", "tier": ""}
    twin = {**row, "opened": row["opened"] + 342, "closed": row["closed"] + 106}  # the other server, a moment later
    later = {**row, "opened": row["opened"] + 600_000, "closed": row["closed"] + 600_000}  # a real second trade
    db.add_trades([row, twin, later])
    a = make(tmp_path, db)
    assert a.stats[k].trades == 2 and a.doubled == 1 and a.view()["doubled"] == 1
    assert len(db.trades()) == 3  # nothing is deleted from the stored record
    kept, n = dedupe([dict(row), dict(twin), dict(twin)])
    assert n == 1 and len(kept) == 2


def test_more_trades_still_needed_before_any_rank(tmp_path):
    a = make(tmp_path)
    add(a, STRATEGIES[0].key, [5.0] * (MIN_TRADES_FOR_RANKING - 1))
    assert a.board()[-1]["status"] == "warming" or all(r["status"] != "ranked" for r in a.board())


def test_saved_stats_without_the_swing_are_never_ranked(tmp_path):
    from flowradar.arena import Stats
    a = make(tmp_path)
    k = STRATEGIES[3].key
    a.stats[k] = Stats(trades=40, wins=30, pnl_bps=200.0, gross_win=300.0, gross_loss=100.0)  # an older arena.json
    r = {x["key"]: x for x in a.board()}[k]
    assert r["status"] == "unproven" and r["t"] is None and a.best() is None
