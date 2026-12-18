"""Big traders board: what Binance's biggest futures accounts hold, next to everyone else (all real Binance data).

Binance publishes three free 5-minute series for every USD-M perpetual (latest 30 days):
  /futures/data/topLongShortPositionRatio  - top traders by POSITIONS: share of their open positions that are long
  /futures/data/topLongShortAccountRatio   - top traders by ACCOUNTS: share of those accounts that are net long
  /futures/data/globalLongShortAccountRatio - ALL accounts: share that are net long (the crowd)
"Top traders" = the 20% of accounts with the highest margin balance (Binance's definition).

The board polls a short list of coins every 5 minutes (request weight 0, limit 1000 requests / 5 min per IP),
keeps 24 hours of each series and serves now / change over 1h and 24h / big traders vs the crowd.
When Binance refuses this server (HTTP 451, e.g. a US address), `blocked` is set and the web app asks Binance
from the visitor's own browser instead (same three addresses).
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Callable

from .binance_rest import BinanceBlocked, BinanceBusy

log = logging.getLogger("flowradar.bigtraders")

SERIES = {
    "pos": "/futures/data/topLongShortPositionRatio",
    "acc": "/futures/data/topLongShortAccountRatio",
    "all": "/futures/data/globalLongShortAccountRatio",
}
STEP_MS = 300_000  # Binance's 5-minute buckets
KEEP_MS = 24 * 3_600_000 + STEP_MS
FIRST_LIMIT = 289  # 24 h + 1 bucket of 5-minute points on the first read
NEXT_LIMIT = 6  # afterwards only the newest points
CHART_EVERY_MS = 1_800_000  # one chart point per 30 min = 49 points for 24 h


def parse(rows: Any) -> dict[int, float]:
    """Binance answer -> {timestamp ms: share long (0..1)}; bad rows are skipped."""
    out: dict[int, float] = {}
    if not isinstance(rows, list):
        return out
    for r in rows:
        try:
            out[int(r["timestamp"])] = float(r["longAccount"])
        except (KeyError, TypeError, ValueError):
            continue
    return out


def lean(long_pct: float) -> str:
    """Plain label for a share long: 55%+ = LONG, 45% or less = SHORT, else EVEN."""
    if long_pct >= 55:
        return "LONG"
    if long_pct <= 45:
        return "SHORT"
    return "EVEN"


def _at(series: dict[int, float], ts: int) -> float | None:
    """Value at or just before ts (within 10 minutes)."""
    best = None
    for t in sorted(series):
        if t <= ts:
            best = t
        else:
            break
    if best is None or ts - best > 2 * STEP_MS:
        return None
    return series[best]


def build_row(symbol: str, data: dict[str, dict[int, float]]) -> dict | None:
    """One coin's numbers from its three series. Percentages are 0..100 with one decimal."""
    pos = data.get("pos") or {}
    if not pos:
        return None
    last = max(pos)
    now = pos[last] * 100
    row: dict = {
        "symbol": symbol, "base": symbol.removesuffix("USDT"), "time": last,
        "top_pos_long": round(now, 1), "lean": lean(now),
    }
    acc = data.get("acc") or {}
    if acc:
        row["top_acc_long"] = round(acc[max(acc)] * 100, 1)
    crowd = data.get("all") or {}
    if crowd:
        row["all_long"] = round(crowd[max(crowd)] * 100, 1)
        row["gap"] = round(now - row["all_long"], 1)  # + = big traders more long than the crowd
    for key, ago in (("chg_1h", 3_600_000), ("chg_24h", 24 * 3_600_000)):
        old = _at(pos, last - ago)
        if old is not None:
            row[key] = round(now - old * 100, 1)  # change in percentage points
    chart = []
    for t in sorted(pos):
        if (last - t) % CHART_EVERY_MS == 0:
            c = _at(crowd, t) if crowd else None
            chart.append([t, round(pos[t] * 100, 1), round(c * 100, 1) if c is not None else None])
    row["chart"] = chart
    return row


class BigTradersBoard:
    def __init__(self, rest: Any, symbols: Callable[[], list[str]], cycle_sec: float = 300.0) -> None:
        self.rest = rest
        self.symbols = symbols
        self.cycle_sec = cycle_sec
        self.data: dict[str, dict[str, dict[int, float]]] = {}
        self.error: str | None = None
        self.blocked = False  # Binance refuses this server: the browser asks Binance itself
        self.updated = 0  # ms of the last good read

    def merge(self, symbol: str, key: str, rows: Any) -> None:
        s = self.data.setdefault(symbol, {}).setdefault(key, {})
        s.update(parse(rows))
        if s:
            cut = max(s) - KEEP_MS
            for t in [t for t in s if t < cut]:
                del s[t]

    async def poll(self, symbol: str) -> None:
        for key, path in SERIES.items():
            have = self.data.get(symbol, {}).get(key)
            params = {"symbol": symbol, "period": "5m", "limit": NEXT_LIMIT if have else FIRST_LIMIT}
            self.merge(symbol, key, await self.rest.get(path, params, retries=1))
        self.updated = int(time.time() * 1000)

    async def run(self) -> None:
        await asyncio.sleep(5)
        while True:
            syms = self.symbols()
            try:
                for sym in syms:
                    await self.poll(sym)
                    await asyncio.sleep(0.5)
                self.error, self.blocked = None, False
                await asyncio.sleep(self.cycle_sec)
            except asyncio.CancelledError:
                raise
            except BinanceBlocked as e:
                self.blocked = True
                self.error = "Binance does not send futures data to this server's location."
                log.warning("big traders: %s", e)
                await asyncio.sleep(1800)
            except BinanceBusy as e:
                self.error = str(e)
                log.warning("big traders: %s", e)
                await asyncio.sleep(900)
            except Exception as e:  # network trouble: keep going
                self.error = f"big traders: {e}"[:200]
                log.warning("big traders: %s", e)
                await asyncio.sleep(60)

    def rows(self, symbols: list[str]) -> list[dict]:
        out = []
        for sym in symbols:
            r = build_row(sym, self.data.get(sym) or {})
            if r:
                out.append(r)
        return out
