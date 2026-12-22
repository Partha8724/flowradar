"""Checks the guarded signal-record insert on a real Postgres (DATABASE_URL): two writers must not fork the chain."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from flowradar.record import SignalRecord, chain_hash  # noqa: E402
from flowradar.tradedb import TradeDB  # noqa: E402

db = TradeDB(os.environ["DATABASE_URL"], "/tmp/unused.db")
assert db.ok and db.kind == "postgres", db.kind
a, b = SignalRecord(db), SignalRecord(db)
a.load()
b.load()


def mk(rec, key, t):
    r = {"key": key, "published": t, "symbol": "BTCUSDT", "side": "LONG", "kind": "breakout", "candle": t, "entry": 100.5,
         "sl": 98.0, "tp1": 104.0, "tp2": 106.0, "prev_hash": rec.last_hash, "result": None, "closed": None, "exit": None,
         "ret_pct": None, "r": None}
    r["hash"] = chain_hash(r["prev_hash"], r)
    rec.rows.append(r)
    rec.keys.add(key)
    rec.pending.append(("add", r))


mk(a, "k1", 1797602408558)
a.flush()
mk(b, "k1", 1797602408559)
mk(b, "k2", 1797602408560)
b.flush()
mk(a, "k3", 1797602408561)
a.flush()
c = SignalRecord(db)
c.load()
print([r["key"] for r in c.rows], c.verify(), c.chain_report())
assert [r["key"] for r in c.rows] == ["k1", "k2", "k3"] and c.verify() and not a.pending and not b.pending
print("postgres: guarded insert OK")
