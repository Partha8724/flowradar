"""Big trades kept in the database, so a restart or a deploy doesn't empty the whale list, /whales and the daily note.

Rows go into the same database as the signal record (tradedb.TradeDB): Postgres with DATABASE_URL, which survives
restarts on any host; otherwise a SQLite file, which survives on a normal disk but not on Render's free plan.
Only the last day (plus a little) is kept: that is all the whale list, the free preview and the note ever show.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any

log = logging.getLogger("flowradar.whalestore")

DAY_MS = 86_400_000
KEEP_MS = 26 * 3_600_000  # a day and a bit: the note looks back 24 hours
PRUNE_EVERY_SEC = 3600
SINCE_KEY = "whales_since"  # when this database started keeping big trades (for "the note covers since ...")


class WhaleStore:
    def __init__(self, db: Any) -> None:
        self.db = db
        self.pending: list[dict] = []
        self.since: int | None = None  # ms: big trades are complete in the database from here on
        self._pruned = 0.0
        self._lock = threading.Lock()

    @property
    def ok(self) -> bool:
        return self.db is not None and bool(getattr(self.db, "ok", False))

    @property
    def permanent(self) -> bool:
        try:
            return self.ok and bool(self.db.view()["permanent"])
        except Exception:
            return False

    def load(self, now_ms: int, started_ms: int) -> list[dict]:
        """Big trades of the last KEEP_MS, oldest first. Also sets `since` (never later than this start)."""
        self.since = started_ms
        if not self.ok:
            return []
        try:
            raw = self.db.get(SINCE_KEY)
            first = int(raw) if raw else None
            if first is None:
                self.db.put(SINCE_KEY, str(started_ms))
                first = started_ms
            self.since = min(first, started_ms)
            rows = [_parse(d) for d in self.db.whales_since(now_ms - KEEP_MS)]
            return [r for r in rows if r is not None]
        except Exception as e:
            log.warning("saved big trades could not be read: %s", e)
            return []

    def add(self, ev: dict) -> None:
        if self.ok:
            self.pending.append(ev)
            if len(self.pending) > 20_000:  # database away for a long time: keep the newest
                del self.pending[:-20_000]

    def flush(self, now: float | None = None) -> int:
        """Saves waiting big trades (run it in a thread: the database may be remote). Returns how many were saved."""
        with self._lock:
            if not self.ok:
                self.pending.clear()
                return 0
            batch = self.pending[:]
            if batch:
                try:
                    rows = [(int(ev.get("time") or 0), json.dumps(ev, separators=(",", ":"))) for ev in batch]
                    self.db.whales_add(rows)
                except Exception as e:
                    log.warning("big trades not saved yet, will retry: %s", e)
                    return 0
                del self.pending[:len(batch)]
            now = time.time() if now is None else now
            if now - self._pruned >= PRUNE_EVERY_SEC:
                self._pruned = now
                try:
                    self.db.whales_prune(int(now * 1000) - KEEP_MS)
                except Exception as e:
                    log.warning("old big trades not removed: %s", e)
            return len(batch)


def _parse(data: str) -> dict | None:
    try:
        d = json.loads(data)
    except (TypeError, ValueError):
        return None
    return d if isinstance(d, dict) and d.get("time") and d.get("symbol") else None
