"""Big-trader positioning on Binance USD-M futures (all real Binance data).

Three sources:
1. Open interest (REST /fapi/v1/openInterest), polled round-robin. Open interest = number of contracts
   that are open. Combined with who was aggressive at the same time (aggTrade buy/sell) it tells us
   what kind of positions are being opened or closed:
       OI up   + market buying  -> new LONGS opened
       OI up   + market selling -> new SHORTS opened
       OI down + market buying  -> SHORTS closing (buying back)
       OI down + market selling -> LONGS closing (selling out)
2. Top-trader long/short position ratio (REST /futures/data/topLongShortPositionRatio, 5m data) =
   what the biggest accounts on Binance hold, next to all accounts (globalLongShortAccountRatio).
3. Liquidations (stream !forceOrder@arr): positions closed by force. SELL = a long was liquidated.
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable

from .binance_rest import BinanceBlocked, BinanceBusy, BinanceREST
from .engine import SymbolFlow

log = logging.getLogger("flowradar.positions")

KINDS = {
    "NEW_LONGS": "opened new LONGS",
    "NEW_SHORTS": "opened new SHORTS",
    "SHORTS_CLOSING": "closed SHORTS (bought back)",
    "LONGS_CLOSING": "closed LONGS (sold out)",
    "LONG_LIQUIDATED": "LONG liquidated",
    "SHORT_LIQUIDATED": "SHORT liquidated",
}


def classify(oi_change: float, taker_delta: float) -> str:
    if oi_change > 0:
        return "NEW_LONGS" if taker_delta >= 0 else "NEW_SHORTS"
    if oi_change < 0:
        return "SHORTS_CLOSING" if taker_delta >= 0 else "LONGS_CLOSING"
    return "FLAT"


def taker_delta_since(f: SymbolFlow, since_sec: float) -> float:
    """Aggressive buy minus sell (USD) after since_sec."""
    d = 0.0
    for b in reversed(f.history):
        if b.sec <= since_sec:
            break
        d += b.buy_q - b.sell_q
    return d


@dataclass
class SymPos:
    oi: deque = field(default_factory=lambda: deque(maxlen=400))  # (ts, coins)
    top: dict = field(default_factory=dict)
    liqs: deque = field(default_factory=lambda: deque(maxlen=300))  # (ts_ms, side_of_position, usd, price)


class PositionTracker:
    def __init__(
        self,
        rest: BinanceREST,
        flows: Callable[[], dict[str, SymbolFlow]],
        priority: Callable[[], list[str]],
        threshold: Callable[[SymbolFlow], float],
        on_event: Callable[[dict], None],
        oi_cycle_sec: float = 30.0,
        top_cycle_sec: float = 300.0,
    ) -> None:
        self.rest = rest
        self.flows = flows
        self.priority = priority
        self.threshold = threshold
        self.on_event = on_event
        self.oi_cycle_sec = oi_cycle_sec
        self.top_cycle_sec = top_cycle_sec
        self.data: dict[str, SymPos] = {}
        self.events: deque[dict] = deque(maxlen=300)
        self.error: str | None = None
        self._last_focus_poll: dict[str, float] = {}
        self.funding: dict[str, float] = {}  # last funding rate per symbol (fraction per 8h)

    def _pos(self, sym: str) -> SymPos:
        p = self.data.get(sym)
        if p is None:
            p = self.data[sym] = SymPos()
        return p

    def _emit(self, ev: dict) -> None:
        self.events.append(ev)
        self.on_event(ev)

    # ---------- open interest ----------
    def add_oi(self, sym: str, coins: float, ts: float | None = None) -> dict | None:
        """Store an open-interest sample; returns an event if big traders moved."""
        ts = ts or time.time()
        p = self._pos(sym)
        prev = p.oi[-1] if p.oi else None
        p.oi.append((ts, coins))
        f = self.flows().get(sym)
        if prev is None or f is None or f.last_price <= 0 or ts - prev[0] > 180:
            return None
        d_coins = coins - prev[1]
        d_usd = d_coins * f.last_price
        if abs(d_usd) < self.threshold(f):
            return None
        delta = taker_delta_since(f, prev[0])
        kind = classify(d_usd, delta)
        ev = {
            "type": "position", "market": "futures", "symbol": sym, "base": sym.removesuffix("USDT"),
            "kind": kind, "text": KINDS[kind], "usd": round(abs(d_usd)), "qty": abs(d_coins),
            "oi_change_usd": round(d_usd), "taker_delta_usd": round(delta), "price": f.last_price,
            "interval_sec": round(ts - prev[0]), "time": int(ts * 1000),
        }
        self._emit(ev)
        return ev

    def _oi_at(self, sym: str, ago: float) -> tuple[float, float] | None:
        p = self.data.get(sym)
        if not p or not p.oi:
            return None
        target = p.oi[-1][0] - ago
        best = None
        for ts, v in p.oi:
            if ts <= target + 20:
                best = (ts, v)
            else:
                break
        return best

    # ---------- liquidations ----------
    def on_liquidation(self, d: dict) -> None:
        o = d.get("o") or {}
        try:
            sym = o["s"]
            qty = float(o.get("z") or o.get("l") or o["q"])
            price = float(o.get("ap") or o["p"])
            t = int(o.get("T") or time.time() * 1000)
        except (KeyError, ValueError, TypeError):
            return
        f = self.flows().get(sym)
        if f is None or qty <= 0 or price <= 0:
            return
        usd = qty * price
        side = "LONG" if o.get("S") == "SELL" else "SHORT"  # a forced SELL closes a long
        self._pos(sym).liqs.append((t, side, usd, price))
        if usd >= self.threshold(f) * 0.5:
            kind = f"{side}_LIQUIDATED"
            self._emit({
                "type": "position", "market": "futures", "symbol": sym, "base": sym.removesuffix("USDT"),
                "kind": kind, "text": KINDS[kind], "usd": round(usd), "qty": qty, "price": price, "time": t,
            })

    # ---------- views ----------
    def detail(self, sym: str) -> dict | None:
        p = self.data.get(sym)
        f = self.flows().get(sym)
        if p is None or f is None:
            return None
        out: dict = {"error": self.error}
        if sym in self.funding:
            out["funding_rate"] = self.funding[sym]
        if p.oi:
            ts, coins = p.oi[-1]
            out["oi_coins"] = coins
            out["oi_usd"] = round(coins * f.last_price)
            out["oi_age_sec"] = round(time.time() - ts)
            for key, ago in (("5m", 300), ("1h", 3600)):
                old = self._oi_at(sym, ago)
                if old and ts - old[0] >= ago * 0.5:
                    ch = coins - old[1]
                    delta = taker_delta_since(f, old[0])
                    out[f"oi_chg_{key}_usd"] = round(ch * f.last_price)
                    out[f"oi_chg_{key}_pct"] = round(ch / old[1] * 100, 3) if old[1] else 0.0
                    out[f"state_{key}"] = classify(ch, delta) if abs(ch / old[1] if old[1] else 0) > 0.0005 else "FLAT"
        if p.top:
            out["top"] = p.top
        now_ms = time.time() * 1000
        hour = [x for x in p.liqs if now_ms - x[0] < 3_600_000]
        out["liq_1h"] = {
            "long_usd": round(sum(x[2] for x in hour if x[1] == "LONG")),
            "short_usd": round(sum(x[2] for x in hour if x[1] == "SHORT")),
            "count": len(hour),
        }
        out["events"] = [e for e in self.events if e["symbol"] == sym][-20:]
        return out

    def compact(self, sym: str) -> dict | None:
        d = self.detail(sym)
        if not d or "oi_usd" not in d:
            return None
        return {
            "s": d.get("state_5m"), "oi": d.get("oi_usd"), "oi5": d.get("oi_chg_5m_pct"),
            "tl": (d.get("top") or {}).get("top_long_pct"),
        }

    # ---------- polling ----------
    async def run(self) -> None:
        await asyncio.gather(self._oi_loop(), self._top_loop(), self._funding_loop())

    async def _funding_loop(self) -> None:
        """Funding rate of every perpetual in one call, every minute."""
        while True:
            try:
                j = await self.rest.get("/fapi/v1/premiumIndex", retries=1)
                if isinstance(j, list):
                    self.funding = {x["symbol"]: float(x.get("lastFundingRate") or 0) for x in j if "symbol" in x}
            except asyncio.CancelledError:
                raise
            except (BinanceBlocked, BinanceBusy) as e:
                log.warning("funding rates: %s", e)
                await asyncio.sleep(840)
            except Exception as e:
                log.warning("funding rates: %s", e)
            await asyncio.sleep(60)

    async def _oi_loop(self) -> None:
        while True:
            syms = list(self.flows())
            if not syms:
                await asyncio.sleep(5)
                continue
            gap = max(0.12, self.oi_cycle_sec / len(syms))
            try:
                for sym in syms:
                    # coins people are watching get fresh numbers every ~5s
                    for fs in self.priority():
                        if fs in self.flows() and time.time() - self._last_focus_poll.get(fs, 0) > 5:
                            self._last_focus_poll[fs] = time.time()
                            await self._poll_oi(fs)
                    if time.time() - self._last_focus_poll.get(sym, 0) > 5:
                        await self._poll_oi(sym)
                    await asyncio.sleep(gap)
                self.error = None
            except asyncio.CancelledError:
                raise
            except BinanceBlocked as e:
                self.error = f"Open interest blocked here ({e}). Run FlowRadar on your PC for big-trader positions."
                log.warning(self.error)
                await asyncio.sleep(900)
            except BinanceBusy as e:
                self.error = str(e)
                await asyncio.sleep(120)
            except Exception as e:  # network trouble - keep going
                self.error = f"open interest: {e}"
                log.warning("open interest loop: %s", e)
                await asyncio.sleep(30)

    async def _poll_oi(self, sym: str) -> None:
        j = await self.rest.get("/fapi/v1/openInterest", {"symbol": sym}, retries=1)
        if isinstance(j, dict) and "openInterest" in j:
            self.add_oi(sym, float(j["openInterest"]), float(j.get("time", time.time() * 1000)) / 1000 or None)

    async def _top_loop(self) -> None:
        await asyncio.sleep(10)
        while True:
            syms = self.priority() + [s for s in self.flows() if s not in self.priority()]
            try:
                for sym in syms:
                    await self._poll_top(sym)
                    await asyncio.sleep(max(0.6, self.top_cycle_sec / max(1, len(syms)) / 2))
            except asyncio.CancelledError:
                raise
            except (BinanceBlocked, BinanceBusy) as e:
                log.warning("top trader ratio: %s", e)
                await asyncio.sleep(900)
            except Exception as e:
                log.warning("top trader ratio: %s", e)
                await asyncio.sleep(60)

    async def _poll_top(self, sym: str) -> None:
        params = {"symbol": sym, "period": "5m", "limit": 1}
        top = await self.rest.get("/futures/data/topLongShortPositionRatio", params, retries=1)
        glob = await self.rest.get("/futures/data/globalLongShortAccountRatio", params, retries=1)
        out: dict = {}
        if isinstance(top, list) and top:
            out["top_long_pct"] = round(float(top[-1]["longAccount"]) * 100, 1)
            out["top_ratio"] = float(top[-1]["longShortRatio"])
            out["time"] = int(top[-1].get("timestamp", 0))
        if isinstance(glob, list) and glob:
            out["all_long_pct"] = round(float(glob[-1]["longAccount"]) * 100, 1)
        if out:
            self._pos(sym).top = out
