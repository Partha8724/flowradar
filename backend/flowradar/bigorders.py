"""Detects REAL big limit orders in the order book - and the ones that get pulled.

A big order only counts as "placed" after it has stayed in the book for `persist_sec`
(default 10s). Orders that appear and vanish faster are counted as "flashed" - they were
probably never meant to be filled (spoofing) and are NOT shown as real orders.

When a real big order disappears:
  * "filled"  - price reached it, so it was (at least partly) traded
  * "pulled"  - it was cancelled before price got there
  * levels that simply scroll out of the top-20 window as price moves are ignored
"""
from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field


@dataclass
class _Level:
    first_ms: int
    usd: float
    qty: float
    announced: bool = False
    peak_usd: float = 0.0


@dataclass
class WallTracker:
    persist_sec: float = 10.0
    levels: dict[tuple[str, float], _Level] = field(default_factory=dict)
    flashes: deque = field(default_factory=lambda: deque(maxlen=500))  # ms timestamps of quick, likely-fake walls
    real_placed: deque = field(default_factory=lambda: deque(maxlen=500))

    def update(self, bids: list[list[float]], asks: list[list[float]], threshold: float, last_price: float, now_ms: int | None = None) -> list[dict]:
        now = now_ms if now_ms is not None else int(time.time() * 1000)
        events: list[dict] = []
        if not bids or not asks:
            return events
        seen: set[tuple[str, float]] = set()
        for side, levels in (("BID", bids), ("ASK", asks)):
            for p, q in levels:
                usd = p * q
                key = (side, p)
                lv = self.levels.get(key)
                if usd >= threshold:
                    seen.add(key)
                    if lv is None:
                        self.levels[key] = _Level(now, usd, q, peak_usd=usd)
                    else:
                        lv.usd, lv.qty = usd, q
                        lv.peak_usd = max(lv.peak_usd, usd)
                        if not lv.announced and now - lv.first_ms >= self.persist_sec * 1000:
                            lv.announced = True
                            self.real_placed.append(now)
                            events.append({"event": "placed", "side": side, "price": p, "usd": round(usd), "qty": q, "age_sec": round((now - lv.first_ms) / 1000)})
                elif lv is not None and lv.announced and usd >= threshold * 0.3:
                    seen.add(key)  # still mostly there (partly filled / reduced): keep watching
                    lv.usd, lv.qty = usd, q
        lowest_bid = bids[-1][0]
        highest_ask = asks[-1][0]
        for key in [k for k in self.levels if k not in seen]:
            side, p = key
            lv = self.levels.pop(key)
            in_window = (side == "BID" and p >= lowest_bid) or (side == "ASK" and p <= highest_ask)
            if not in_window:
                continue  # scrolled out of view as price moved - not a cancel
            if not lv.announced:
                self.flashes.append(now)
                continue
            reached = last_price > 0 and ((side == "BID" and last_price <= p) or (side == "ASK" and last_price >= p))
            events.append({
                "event": "filled" if reached else "pulled",
                "side": side, "price": p, "usd": round(lv.peak_usd), "qty": lv.qty,
                "age_sec": round((now - lv.first_ms) / 1000),
            })
        return events

    def counts(self, window_sec: int = 3600) -> dict:
        cutoff = int(time.time() * 1000) - window_sec * 1000
        return {
            "real_placed_1h": sum(1 for t in self.real_placed if t >= cutoff),
            "flashed_1h": sum(1 for t in self.flashes if t >= cutoff),
            "resting": [
                {"side": s, "price": p, "usd": round(lv.usd), "qty": lv.qty, "age_sec": round((time.time() * 1000 - lv.first_ms) / 1000)}
                for (s, p), lv in sorted(self.levels.items(), key=lambda kv: -kv[1].usd) if lv.announced
            ][:10],
        }
