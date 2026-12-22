"""Permanent record of every closed Bot Arena trade (plus the bots' learned state).

- Default: SQLite file next to the other data (data/flowradar.db) - survives restarts on a PC or any server
  with a normal disk.
- DATABASE_URL=postgres://user:pass@host:5432/db - an outside Postgres database (e.g. a free Neon / Supabase
  database). Use this on hosts whose disk is wiped on every deploy, like Render's free plan.

Stats and "X trades in Y hours" are rebuilt from this table at start-up, so restarts and deploys lose nothing.
"""
from __future__ import annotations

import json
import logging
import sqlite3
import ssl
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

log = logging.getLogger("flowradar.tradedb")

SIGNAL_COLS = ("key", "published", "symbol", "side", "kind", "candle", "entry", "sl", "tp1", "tp2", "prev_hash", "hash",
               "result", "closed", "exit", "ret_pct", "r")
SIGNAL_LOCK = 7_042_026  # Postgres advisory lock id for appending to signal_record
COLS = ("bot", "symbol", "side", "entry", "exit", "opened", "closed", "net_bps", "win", "right_dir", "reason", "why", "tier")


class TradeDB:
    def __init__(self, url: str = "", sqlite_path: str | Path = "flowradar.db") -> None:
        self.url = url.strip()
        self.kind = "postgres" if self.url.startswith(("postgres://", "postgresql://")) else "sqlite"
        self._lock = threading.Lock()
        self._conn: Any = None
        self.sqlite_path = Path(sqlite_path)
        self.error = ""
        try:
            self._connect()
            self._schema()
        except Exception as e:
            self.error = str(e)
            log.error("trade database unavailable (%s) - bot history will not survive restarts", e)
            self._conn = None

    @property
    def ok(self) -> bool:
        return self._conn is not None

    @property
    def remote(self) -> bool:
        return self.kind == "postgres"

    # ---------- connection ----------
    def _connect(self) -> None:
        if self.kind == "sqlite":
            self.sqlite_path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(str(self.sqlite_path), check_same_thread=False, timeout=10)
            self._conn.execute("PRAGMA journal_mode=WAL")
            return
        import pg8000.dbapi  # pure Python, only needed for Postgres

        u = urlparse(self.url)
        q = dict(x.split("=", 1) for x in (u.query or "").split("&") if "=" in x)
        ctx = None if q.get("sslmode") == "disable" else ssl.create_default_context()
        self._conn = pg8000.dbapi.connect(
            user=unquote(u.username or ""), password=unquote(u.password or ""), host=u.hostname or "localhost",
            port=u.port or 5432, database=(u.path or "/").lstrip("/") or "postgres", ssl_context=ctx, timeout=20)
        self._conn.autocommit = True

    def _sql(self, q: str) -> str:
        return q.replace("?", "%s") if self.kind == "postgres" else q

    def _exec(self, q: str, args: tuple | list = (), many: bool = False, fetch: bool = False) -> list:
        with self._lock:
            for attempt in (1, 2):
                try:
                    cur = self._conn.cursor()
                    if many:
                        cur.executemany(self._sql(q), args)
                    else:
                        cur.execute(self._sql(q), args)
                    rows = cur.fetchall() if fetch else []
                    if self.kind == "sqlite":
                        self._conn.commit()
                    return list(rows)
                except Exception:
                    if attempt == 2 or self.kind == "sqlite":
                        raise
                    self._connect()  # a dropped Postgres connection: reconnect once
        return []

    def _schema(self) -> None:
        pk = "BIGSERIAL PRIMARY KEY" if self.kind == "postgres" else "INTEGER PRIMARY KEY AUTOINCREMENT"
        self._exec(f"""CREATE TABLE IF NOT EXISTS arena_trades (id {pk}, bot TEXT NOT NULL, symbol TEXT, side TEXT,
            entry DOUBLE PRECISION, exit DOUBLE PRECISION, opened BIGINT, closed BIGINT NOT NULL, net_bps DOUBLE PRECISION,
            win INTEGER, right_dir INTEGER, reason TEXT, why TEXT, tier TEXT)""")
        self._exec("CREATE INDEX IF NOT EXISTS arena_trades_closed ON arena_trades (closed)")
        self._exec("CREATE TABLE IF NOT EXISTS kv (name TEXT PRIMARY KEY, value TEXT, updated BIGINT)")
        # the public signal record: rows are only added, and the result is filled in once (see record.py)
        self._exec(f"""CREATE TABLE IF NOT EXISTS signal_record (id {pk}, key TEXT NOT NULL UNIQUE, published BIGINT NOT NULL,
            symbol TEXT, side TEXT, kind TEXT, candle BIGINT, entry DOUBLE PRECISION, sl DOUBLE PRECISION, tp1 DOUBLE PRECISION,
            tp2 DOUBLE PRECISION, prev_hash TEXT, hash TEXT, result TEXT, closed BIGINT, exit DOUBLE PRECISION,
            ret_pct DOUBLE PRECISION, r DOUBLE PRECISION)""")
        # big trades of the last day, so restarts don't empty the whale list and the daily note (see whalestore.py)
        self._exec(f"CREATE TABLE IF NOT EXISTS whale_trades (id {pk}, time BIGINT NOT NULL, data TEXT NOT NULL)")
        self._exec("CREATE INDEX IF NOT EXISTS whale_trades_time ON whale_trades (time)")

    # ---------- trades ----------
    def add_trades(self, rows: list[dict]) -> None:
        if not self.ok or not rows:
            return
        vals = [tuple(_val(r, c) for c in COLS) for r in rows]
        self._exec(f"INSERT INTO arena_trades ({','.join(COLS)}) VALUES ({','.join('?' * len(COLS))})", vals, many=True)

    def trades(self) -> list[dict]:
        if not self.ok:
            return []
        rows = self._exec(f"SELECT {','.join(COLS)} FROM arena_trades ORDER BY closed, id", fetch=True)
        return [dict(zip(COLS, r)) for r in rows]

    # ---------- public signal record ----------
    def signal_add(self, row: dict) -> None:
        if not self.ok:
            return
        cols = [c for c in SIGNAL_COLS if c not in ("result", "closed", "exit", "ret_pct", "r")]
        verb = "INSERT INTO" if self.kind == "postgres" else "INSERT OR IGNORE INTO"
        tail = " ON CONFLICT (key) DO NOTHING" if self.kind == "postgres" else ""
        self._exec(f"{verb} signal_record ({','.join(cols)}) VALUES ({','.join('?' * len(cols))}){tail}", tuple(row[c] for c in cols))

    def signal_add_linked(self, row: dict) -> bool:
        """Adds a row only if it links to the newest stored row (and its key is new), in one statement, so two servers
        sharing this database can't fork the hash chain. True when this exact row is stored now."""
        if not self.ok:
            return False
        cols = [c for c in SIGNAL_COLS if c not in ("result", "closed", "exit", "ret_pct", "r")]
        genesis = "0" * 64
        insert = (f"INSERT INTO signal_record ({','.join(cols)}) SELECT {','.join('?' * len(cols))} "
                  "WHERE NOT EXISTS (SELECT 1 FROM signal_record WHERE key = ?) "
                  "AND COALESCE((SELECT hash FROM signal_record ORDER BY id DESC LIMIT 1), ?) = ?")
        args = tuple(row[c] for c in cols) + (row["key"], genesis, row["prev_hash"])
        if self.kind == "sqlite":  # one connection per file and SQLite writes one at a time: the statement is enough
            self._exec(insert, args)
            got = self._exec("SELECT hash FROM signal_record WHERE key = ?", (row["key"],), fetch=True)
            return bool(got) and got[0][0] == row["hash"]
        # Postgres: two servers can run the statement at the same moment and both see the same head. A lock held by
        # this connection while it checks and inserts makes them take turns; the insert runs as its own statement
        # after the lock is taken, so it sees the other server's row. A dropped connection releases the lock.
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("SELECT pg_advisory_lock(%s)", (SIGNAL_LOCK,))
            cur.fetchall()
            try:
                cur.execute(self._sql(insert), args)
                cur.execute(self._sql("SELECT hash FROM signal_record WHERE key = ?"), (row["key"],))
                got = cur.fetchall()
            finally:
                cur.execute("SELECT pg_advisory_unlock(%s)", (SIGNAL_LOCK,))
                cur.fetchall()
        return bool(got) and got[0][0] == row["hash"]

    def signal_result(self, row: dict) -> None:
        """Fills in a result once; a row that already has one is never changed."""
        if not self.ok:
            return
        self._exec("UPDATE signal_record SET result = ?, closed = ?, exit = ?, ret_pct = ?, r = ? WHERE key = ? AND result IS NULL",
                   (row["result"], row["closed"], row["exit"], row["ret_pct"], row["r"], row["key"]))

    def signal_rows(self) -> list[dict]:
        if not self.ok:
            return []
        rows = self._exec(f"SELECT {','.join(SIGNAL_COLS)} FROM signal_record ORDER BY id", fetch=True)
        return [dict(zip(SIGNAL_COLS, r)) for r in rows]

    # ---------- big trades (whalestore.py) ----------
    def whales_add(self, rows: list[tuple[int, str]]) -> None:
        if not self.ok or not rows:
            return
        self._exec("INSERT INTO whale_trades (time, data) VALUES (?, ?)", rows, many=True)

    def whales_since(self, ms: int) -> list[str]:
        if not self.ok:
            return []
        return [r[0] for r in self._exec("SELECT data FROM whale_trades WHERE time >= ? ORDER BY time, id", (ms,), fetch=True)]

    def whales_prune(self, before_ms: int) -> None:
        if self.ok:
            self._exec("DELETE FROM whale_trades WHERE time < ?", (before_ms,))

    # ---------- learned state (brain.json / arena.json) ----------
    def put(self, name: str, value: str) -> None:
        if not self.ok:
            return
        if self.kind == "postgres":
            self._exec("INSERT INTO kv (name, value, updated) VALUES (?, ?, ?) ON CONFLICT (name) DO UPDATE SET value = EXCLUDED.value, updated = EXCLUDED.updated",
                       (name, value, int(time.time())))
        else:
            self._exec("INSERT OR REPLACE INTO kv (name, value, updated) VALUES (?, ?, ?)", (name, value, int(time.time())))

    def get(self, name: str) -> str | None:
        if not self.ok:
            return None
        r = self._exec("SELECT value FROM kv WHERE name = ?", (name,), fetch=True)
        return r[0][0] if r else None

    def view(self) -> dict:
        return {"kind": self.kind, "ok": self.ok, "error": self.error, "permanent": self.ok and (self.remote or not _wiped_disk())}


def _val(r: dict, c: str) -> Any:
    if c == "right_dir":
        return int(bool(r.get("right", r.get("right_dir", 0))))
    if c == "win":
        return int(bool(r.get("win")))
    v = r.get(c)
    return json.dumps(v) if isinstance(v, (dict, list)) else v


def _wiped_disk() -> bool:
    import os
    return bool(os.environ.get("RENDER"))  # Render's free plan has no permanent disk
