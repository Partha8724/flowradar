"""Public record of every Signals-page signal, kept from the moment it was first shown.

- A signal is written down only while it is brand new: on the newest closed hourly candle and still undecided.
  Old setups found in price history after a restart are never added, so the record can't be filled after the fact.
- Each row is linked to the one before it by a SHA-256 hash of its time, coin, side, entry, stop and targets.
  Rows are never deleted or edited; the only later write fills in the result once. Anyone can re-check the chain.
- The result uses the same rule as the Signals page (target 1 before the stop within 48 hours; both in one candle
  counts as a loss) and is shown after fees and slippage of 0.15% each side (0.1% fee + 0.05% slippage).
"""
from __future__ import annotations

import hashlib
import logging
import time
from typing import Any

from .signals import COST, LOOKAHEAD, SETUP_NAMES, Setup

log = logging.getLogger("flowradar.record")

H = 3_600_000
GENESIS = "0" * 64
FIELDS = ("key", "published", "symbol", "side", "kind", "candle", "entry", "sl", "tp1", "tp2", "prev_hash", "hash",
          "result", "closed", "exit", "ret_pct", "r")


def chain_hash(prev: str, row: dict) -> str:
    body = "|".join([prev, str(row["key"]), str(int(row["published"])), f"{float(row['entry']):.10g}", f"{float(row['sl']):.10g}",
                     f"{float(row['tp1']):.10g}", f"{float(row['tp2']):.10g}"])
    return hashlib.sha256(body.encode()).hexdigest()


def decide(cs: list[list[float]], t: int, side: str, entry: float, sl: float, tp1: float,
           horizon: int = LOOKAHEAD) -> tuple[str, int, float] | None:
    """(result, deciding candle index, exit price) or None while undecided. Same rule as signals.resolve."""
    end = min(len(cs), t + 1 + horizon)
    for k in range(t + 1, end):
        hi, lo = cs[k][2], cs[k][3]
        if (lo <= sl) if side == "LONG" else (hi >= sl):
            return "loss", k, sl
        if (hi >= tp1) if side == "LONG" else (lo <= tp1):
            return "win", k, tp1
    if end - (t + 1) >= horizon:
        return "expired", end - 1, cs[end - 1][4]
    return None


def returns(side: str, entry: float, sl: float, exit_px: float) -> tuple[float, float]:
    """(% return after costs, R after costs) for one closed signal."""
    d = 1 if side == "LONG" else -1
    pct = (exit_px / entry - 1) * d - 2 * COST
    risk = abs(entry - sl) / entry
    return round(pct * 100, 3), round(pct / risk, 3) if risk else 0.0


class SignalRecord:
    def __init__(self, db: Any) -> None:
        """db: a TradeDB (rows are kept there; with DATABASE_URL they survive restarts on any host)."""
        self.db = db
        self.rows: list[dict] = []
        self.keys: set[str] = set()
        self.pending: list[tuple[str, Any]] = []  # writes waiting for flush(): ("add", row) / ("result", row)
        self.loaded = False

    def load(self) -> None:
        if self.db is not None and getattr(self.db, "ok", False):
            try:
                self.rows = self.db.signal_rows()
            except Exception as e:
                log.warning("signal record could not be read: %s", e)
        self.keys = {r["key"] for r in self.rows}
        self.loaded = True

    @property
    def last_hash(self) -> str:
        return self.rows[-1]["hash"] if self.rows else GENESIS

    def observe(self, sym: str, cs: list[list[float]], done: list[tuple[Setup, str]], now: float | None = None) -> int:
        """Writes down signals on the newest closed candle that are still undecided. Returns how many were added."""
        if not cs:
            return 0
        now = time.time() if now is None else now
        last = len(cs) - 1
        added = 0
        for s, res in done:
            if s.t != last or res != "open":
                continue
            if now * 1000 - (cs[s.t][0] + H) > 2 * H:  # the candle is old: the source lagged, too late to call it live
                continue
            key = f"{sym}|{s.kind}|{s.side}|{int(cs[s.t][0])}"
            if key in self.keys:
                continue
            row = {"key": key, "published": int(now * 1000), "symbol": sym, "side": s.side, "kind": s.kind,
                   "candle": int(cs[s.t][0]), "entry": s.entry, "sl": s.sl, "tp1": s.tp1, "tp2": s.tp2,
                   "prev_hash": self.last_hash, "result": None, "closed": None, "exit": None, "ret_pct": None, "r": None}
            row["hash"] = chain_hash(row["prev_hash"], row)
            self.rows.append(row)
            self.keys.add(key)
            self.pending.append(("add", row))
            added += 1
        return added

    def update(self, sym: str, cs: list[list[float]], now: float | None = None) -> int:
        """Fills in results of this coin's open signals once their outcome is known. Returns how many closed."""
        now = time.time() if now is None else now
        idx = {int(c[0]): i for i, c in enumerate(cs)}
        n = 0
        for r in self.rows:
            if r["symbol"] != sym or r["result"] is not None:
                continue
            t = idx.get(int(r["candle"]))
            if t is None:
                if now * 1000 - r["candle"] > 7 * 24 * H:  # its candles are gone (long outage): say so, don't guess
                    r.update(result="no_data", closed=int(now * 1000))
                    self.pending.append(("result", r))
                    n += 1
                continue
            d = decide(cs, t, r["side"], r["entry"], r["sl"], r["tp1"])
            if d is None:
                continue
            res, k, px = d
            pct, rr = returns(r["side"], r["entry"], r["sl"], px)
            r.update(result=res, closed=int(cs[k][0]) + H, exit=px, ret_pct=pct, r=rr)
            self.pending.append(("result", r))
            n += 1
        return n

    def flush(self) -> None:
        """Saves waiting writes (run it in a thread: the database may be remote)."""
        if self.db is None or not getattr(self.db, "ok", False):
            self.pending.clear()
            return
        while self.pending:
            op, row = self.pending[0]
            try:
                if op == "add":
                    self.db.signal_add(row)
                else:
                    self.db.signal_result(row)
            except Exception as e:
                log.warning("signal record write failed, will retry: %s", e)
                return
            self.pending.pop(0)

    def verify(self) -> bool:
        prev = GENESIS  # the chain must start at the genesis hash, or rows cut from the front would go unnoticed
        for r in self.rows:
            if r["prev_hash"] != prev or chain_hash(prev, r) != r["hash"]:
                return False
            prev = r["hash"]
        return True

    def view(self, limit: int = 200, permanent: bool = True) -> dict:
        closed = [r for r in self.rows if r["result"] in ("win", "loss", "expired")]
        wins = sum(1 for r in closed if r["result"] == "win")
        losses = sum(1 for r in closed if r["result"] == "loss")
        expired = sum(1 for r in closed if r["result"] == "expired")

        def stats(rows: list[dict]) -> dict:
            n = len(rows)
            tot = sum(r["ret_pct"] or 0 for r in rows)
            return {"closed": n, "wins": sum(1 for r in rows if r["result"] == "win"),
                    "win_rate": round(sum(1 for r in rows if r["result"] == "win") / n, 3) if n else None,
                    "avg_pct": round(tot / n, 3) if n else None, "sum_pct": round(tot, 2),
                    "avg_r": round(sum(r["r"] or 0 for r in rows) / n, 3) if n else None}

        by_setup = {k: {"name": v, **stats([r for r in closed if r["kind"] == k])} for k, v in SETUP_NAMES.items()}
        return {
            "since": self.rows[0]["published"] if self.rows else None,
            "total": len(self.rows), "open": sum(1 for r in self.rows if r["result"] is None),
            "wins": wins, "losses": losses, "expired": expired, **{k: v for k, v in stats(closed).items() if k != "wins"},
            "by_setup": by_setup, "chain_ok": self.verify(), "head": self.last_hash, "permanent": permanent,
            "costs": "0.1% fee + 0.05% slippage on entry and on exit", "lookahead_h": LOOKAHEAD,
            "rows": [{k: r[k] for k in FIELDS} for r in reversed(self.rows[-limit:])],
        }
