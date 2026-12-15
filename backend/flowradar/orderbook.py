"""Local order book kept in sync with Binance diff-depth streams.

Implements Binance's documented procedures:

SPOT  (/api/v3/depth + <symbol>@depth@100ms)
  1. buffer events, remember U of the first one
  2. fetch snapshot; if snapshot.lastUpdateId < first U -> fetch again
  3. drop buffered events with u <= lastUpdateId
  4. first remaining event must contain lastUpdateId+1 in [U, u]
  5. for each event: u < book_id -> ignore; U > book_id + 1 -> gap -> resync; else apply, book_id = u

FUTURES (/fapi/v1/depth + <symbol>@depth@100ms)
  1-2 as above
  3. drop events with u < lastUpdateId
  4. first processed event must have U <= lastUpdateId <= u
  5. each next event's pu must equal the previous event's u, else resync
Quantities are absolute; qty 0 removes the level.
"""
from __future__ import annotations

import heapq
import logging
from collections import deque

log = logging.getLogger("flowradar.book")


class NeedResync(Exception):
    pass


class LocalOrderBook:
    def __init__(self, market: str, symbol: str) -> None:
        assert market in ("spot", "futures")
        self.market = market
        self.symbol = symbol
        self.bids: dict[float, float] = {}
        self.asks: dict[float, float] = {}
        self.update_id = 0
        self.synced = False
        self.buffer: deque[dict] = deque(maxlen=5000)
        self._prev_u: int | None = None
        self.resyncs = 0
        self.last_event_ms = 0

    # ----- stream side -----
    def on_event(self, ev: dict) -> None:
        """Feed one diff-depth event. Raises NeedResync on a sequence gap."""
        self.last_event_ms = ev.get("E", 0)
        if not self.synced:
            self.buffer.append(ev)
            return
        self._apply_checked(ev)

    def reset(self) -> None:
        self.synced = False
        self.bids.clear()
        self.asks.clear()
        self.buffer.clear()
        self._prev_u = None
        self.update_id = 0
        self.resyncs += 1

    # ----- snapshot side -----
    def first_buffered_U(self) -> int | None:
        return self.buffer[0]["U"] if self.buffer else None

    def apply_snapshot(self, snap: dict) -> bool:
        """Apply REST snapshot + buffered events. Returns False if a newer snapshot is needed."""
        last_id = int(snap["lastUpdateId"])
        first_U = self.first_buffered_U()
        if self.market == "spot" and first_U is not None and last_id < first_U - 1:
            # snapshot is older than the first event we have -> need a newer snapshot
            return False
        self.bids = {float(p): float(q) for p, q in snap.get("bids", []) if float(q) > 0}
        self.asks = {float(p): float(q) for p, q in snap.get("asks", []) if float(q) > 0}
        self.update_id = last_id
        self._prev_u = None

        pending = list(self.buffer)
        self.buffer.clear()
        first = True
        for ev in pending:
            U, u = ev["U"], ev["u"]
            if self.market == "spot":
                if u <= last_id:
                    continue
                if first and not (U <= last_id + 1 <= u):
                    return False
            else:
                if u < last_id:
                    continue
                if first and not (U <= last_id <= u):
                    return False
            if first:
                self._apply(ev)
                first = False
            else:
                self._apply_checked(ev)
        self.synced = True
        return True

    # ----- helpers -----
    def _apply_checked(self, ev: dict) -> None:
        if self.market == "spot":
            if ev["u"] < self.update_id:
                return
            if ev["U"] > self.update_id + 1:
                raise NeedResync(f"{self.symbol} spot gap: U={ev['U']} book={self.update_id}")
        else:
            if self._prev_u is not None and ev.get("pu") != self._prev_u:
                raise NeedResync(f"{self.symbol} futures gap: pu={ev.get('pu')} prev_u={self._prev_u}")
        self._apply(ev)

    def _apply(self, ev: dict) -> None:
        for p, q in ev.get("b", []):
            pf, qf = float(p), float(q)
            if qf == 0:
                self.bids.pop(pf, None)
            else:
                self.bids[pf] = qf
        for p, q in ev.get("a", []):
            pf, qf = float(p), float(q)
            if qf == 0:
                self.asks.pop(pf, None)
            else:
                self.asks[pf] = qf
        self.update_id = ev["u"]
        self._prev_u = ev["u"]

    # ----- views -----
    def best_bid(self) -> float | None:
        return max(self.bids) if self.bids else None

    def best_ask(self) -> float | None:
        return min(self.asks) if self.asks else None

    def top(self, n: int) -> tuple[list[list[float]], list[list[float]]]:
        bids = heapq.nlargest(n, self.bids.items())
        asks = heapq.nsmallest(n, self.asks.items())
        return [[p, q] for p, q in bids], [[p, q] for p, q in asks]


def book_stats(bids: list[list[float]], asks: list[list[float]], wall_multiple: float) -> dict:
    """Summary used by the scanner: imbalance and the biggest walls (in USD)."""
    if not bids or not asks:
        return {}
    bid_usd = [p * q for p, q in bids]
    ask_usd = [p * q for p, q in asks]
    tb, ta = sum(bid_usd), sum(ask_usd)
    best_bid, best_ask = bids[0][0], asks[0][0]
    mid = (best_bid + best_ask) / 2
    all_sizes = sorted(bid_usd + ask_usd)
    median = all_sizes[len(all_sizes) // 2] if all_sizes else 0
    ib = max(range(len(bids)), key=lambda i: bid_usd[i])
    ia = max(range(len(asks)), key=lambda i: ask_usd[i])
    bid_wall = {"price": bids[ib][0], "usd": round(bid_usd[ib]), "dist_pct": round((mid - bids[ib][0]) / mid * 100, 3)}
    ask_wall = {"price": asks[ia][0], "usd": round(ask_usd[ia]), "dist_pct": round((asks[ia][0] - mid) / mid * 100, 3)}
    return {
        "bid": best_bid,
        "ask": best_ask,
        "spread_pct": round((best_ask - best_bid) / mid * 100, 4) if mid else None,
        "bid_usd": round(tb),
        "ask_usd": round(ta),
        "bid_qty": round(sum(q for _, q in bids), 6),
        "ask_qty": round(sum(q for _, q in asks), 6),
        "imbalance": round((tb - ta) / (tb + ta), 3) if (tb + ta) else 0.0,
        "bid_wall": bid_wall | {"is_wall": median > 0 and bid_usd[ib] >= wall_multiple * median},
        "ask_wall": ask_wall | {"is_wall": median > 0 and ask_usd[ia] >= wall_multiple * median},
    }
