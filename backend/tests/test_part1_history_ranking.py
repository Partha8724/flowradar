"""Part 1: bot history survives restarts, closed trades are append-only, and only proven bots are ranked or "best"."""
from __future__ import annotations

import inspect

from flowradar import tradedb
from flowradar.arena import MIN_TRADES_FOR_RANKING, STRATEGIES, Arena, PaperPos
from flowradar.tradedb import TradeDB


def make(tmp_path, db=None):
    return Arena(tmp_path / "bot" / "arena.json", None, lambda: {}, lambda s: None, lambda f: 1e9, lambda f: 1e9, db=db)  # type: ignore[arg-type]


def add(a: Arena, key: str, nets: list[float], t0: int = 1_700_000_000_000) -> None:
    for i, net in enumerate(nets):
        rec = {"symbol": "BTCUSDT", "side": "LONG", "entry": 1.0, "exit": 1.0, "opened": t0 + i * 60_000, "closed": t0 + i * 60_000 + 30_000,
               "net_bps": net, "win": net > 0, "reason": "Take profit", "why": "test", "tier": ""}
        a.stats[key].add(net, net > 0, rec["closed"])
        a.db_queue.append({**rec, "bot": key, "right": net > 0})


def test_history_and_tracking_since_survive_a_restart(tmp_path):
    a = make(tmp_path, TradeDB("", tmp_path / "flowradar.db"))
    k = STRATEGIES[1].key
    add(a, k, [5.0] * 25)
    a.flush_db()
    b = make(tmp_path, TradeDB("", tmp_path / "flowradar.db"))  # restart: a new process reads the same database
    row = next(r for r in b.board() if r["key"] == k)
    assert row["trades"] == 25
    assert b.view()["tracking_since"] == 1_700_000_000_000


def test_open_trades_survive_a_restart(tmp_path):
    a = make(tmp_path)
    k = STRATEGIES[2].key
    a.open[(k, "ETHUSDT")] = PaperPos(k, "ETHUSDT", "LONG", 3000.0, 1_700_000_000.0, 40, 30, 600, 0.7, "test", [0.1, 0.2], True)
    a.path.parent.mkdir(parents=True, exist_ok=True)
    a.save()
    b = make(tmp_path)
    p = b.open[(k, "ETHUSDT")]
    assert p.entry == 3000.0 and p.taken and p.side == "LONG"


def test_closed_trades_are_append_only():
    src = inspect.getsource(tradedb.TradeDB)
    assert "DELETE FROM arena_trades" not in src and "UPDATE arena_trades" not in src


def test_ranking_rule_never_calls_a_new_or_losing_bot_best(tmp_path):
    a = make(tmp_path)
    new, loser, winner, small_winner = (s.key for s in STRATEGIES[:4])
    add(a, new, [50.0] * 3)  # great start, but only 3 trades
    add(a, loser, [-4.0] * 40)  # plenty of trades, losing
    add(a, small_winner, [2.0] * (MIN_TRADES_FOR_RANKING - 1))  # one short of the threshold
    b = {r["key"]: r for r in a.board()}
    assert a.best() is None  # nobody qualifies yet
    assert b[new]["rank"] is None and b[new]["status"] == "warming"
    assert b[loser]["rank"] is None and b[loser]["status"] == "below_zero"
    assert b[small_winner]["rank"] is None and b[small_winner]["status"] == "warming"
    add(a, winner, [3.0] * MIN_TRADES_FOR_RANKING)
    b = {r["key"]: r for r in a.board()}
    assert a.best() == winner and b[winner]["rank"] == 1 and b[winner]["status"] == "ranked"
    assert all(r["rank"] is None for r in a.board() if r["key"] != winner)
    assert a.view()["best"] == winner and a.view()["min_trades"] == MIN_TRADES_FOR_RANKING
