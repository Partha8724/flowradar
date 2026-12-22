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

from .signals import COST, LOOKAHEAD, PAUSED_SINCE, SETUP_NAMES, Setup, live_setups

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
                    linked = getattr(self.db, "signal_add_linked", None)
                    ok = None
                    if linked is not None:
                        try:
                            ok = linked(row)
                        except Exception as e:  # the guarded insert is not supported here: plain insert, as before
                            log.warning("signal record: linked insert failed (%s), plain insert instead", str(e)[:160])
                    if ok is None:
                        self.db.signal_add(row)
                    elif not ok:
                        self._resync()  # another server wrote first: link our new rows onto the stored chain
                        continue
                else:
                    self.db.signal_result(row)
            except Exception as e:
                log.warning("signal record write failed, will retry: %s", e)
                return
            self.pending.pop(0)

    def _resync(self) -> None:
        """Another server shares this database and wrote rows we don't have. Reload the stored chain and put our
        unsaved new rows on top of it (re-linked, so the chain never forks). Stored rows are never touched; a signal
        the other server already stored is dropped from our unsaved list (it is in the record once, as theirs)."""
        stored = self.db.signal_rows()
        keys = {r["key"] for r in stored}
        mine = [r for op, r in self.pending if op == "add" and r["key"] not in keys]
        results = [(op, r) for op, r in self.pending if op == "result"]
        self.rows, self.keys = stored, keys
        self.pending = []
        for r in mine:
            r["prev_hash"] = self.last_hash
            r["hash"] = chain_hash(r["prev_hash"], r)
            self.rows.append(r)
            self.keys.add(r["key"])
            self.pending.append(("add", r))
        by_key = {r["key"]: r for r in self.rows}
        for _, r in results:  # results we worked out still apply to the stored copy of the same signal
            s = by_key.get(r["key"])
            if s is not None and s["result"] is None and r["result"] is not None:
                s.update({k: r[k] for k in ("result", "closed", "exit", "ret_pct", "r")})
                self.pending.append(("result", s))
        log.info("signal record: another server wrote first; reloaded %d stored rows, re-linked %d new", len(stored), len(mine))

    def verify(self) -> bool:
        prev = GENESIS  # the chain must start at the genesis hash, or rows cut from the front would go unnoticed
        for r in self.rows:
            if r["prev_hash"] != prev or chain_hash(prev, r) != r["hash"]:
                return False
            prev = r["hash"]
        return True

    def chain_report(self) -> dict:
        """Where the chain breaks and why, for the public page. Never repairs anything: past rows stay as stored.
        edited  = rows whose hash no longer matches their own content (a changed row)
        unlinked = rows pointing to a previous hash that is not in the record (a removed row, or a row another
                   server wrote with the same signal that the database kept only once)
        forks   = two rows pointing to the same previous row (two servers writing at once)."""
        known = {GENESIS}
        edited, unlinked, seen_prev, forks = [], [], set(), []
        for r in self.rows:
            if chain_hash(r["prev_hash"], r) != r["hash"]:
                edited.append(r["published"])
            if r["prev_hash"] not in known:
                unlinked.append(r["published"])
            if r["prev_hash"] in seen_prev:
                forks.append(r["published"])
            seen_prev.add(r["prev_hash"])
            known.add(r["hash"])
        breaks = edited + unlinked + forks
        last_break = max(breaks) if breaks else None
        since = None
        if last_break is not None:
            later = [r["published"] for r in self.rows if r["published"] > last_break]
            since = min(later) if later else None
        return {"edited": len(edited), "unlinked": len(unlinked), "forks": len(forks),
                "first_break": min(breaks) if breaks else None, "last_break": last_break, "intact_since": since}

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

        live = live_setups()
        by_setup = {k: {"name": v, **stats([r for r in closed if r["kind"] == k]), "paused": k not in live}
                    for k, v in SETUP_NAMES.items()}
        return {
            "since": self.rows[0]["published"] if self.rows else None,
            "total": len(self.rows), "open": sum(1 for r in self.rows if r["result"] is None),
            "wins": wins, "losses": losses, "expired": expired, **{k: v for k, v in stats(closed).items() if k != "wins"},
            "by_setup": by_setup, "paused": not live, "paused_since": PAUSED_SINCE, "chain_ok": self.verify(), "chain": self.chain_report(), "head": self.last_hash, "permanent": permanent,
            "costs": "0.1% fee + 0.05% slippage on entry and on exit", "lookahead_h": LOOKAHEAD,
            "rows": [{k: r[k] for k in FIELDS} for r in reversed(self.rows[-limit:])],
        }
