"""Gold / silver data coming from your MT5 broker through mt5_bridge.

Important: spot XAUUSD / XAGUSD is an over-the-counter market. MT5 "volume" is TICK volume
from ONE broker, not real traded volume. We show it as price + activity, and pair it with
Binance XAUUSDT / XAGUSDT perpetuals for real exchange order flow.
"""
from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field

# MT5 tick flags (MqlTick.flags)
TICK_FLAG_BID = 2
TICK_FLAG_ASK = 4
TICK_FLAG_LAST = 8
TICK_FLAG_VOLUME = 16
TICK_FLAG_BUY = 32
TICK_FLAG_SELL = 64


@dataclass
class MT5Symbol:
    symbol: str
    broker_symbol: str = ""
    bid: float = 0.0
    ask: float = 0.0
    last: float = 0.0
    time_msc: int = 0
    digits: int = 2
    ticks: deque = field(default_factory=lambda: deque(maxlen=20000))  # (time_msc, bid, ask)
    second_mid: deque = field(default_factory=lambda: deque(maxlen=3600))  # (sec, mid, tick_count)
    buy_ticks: int = 0  # only if the broker sends real exchange-style flags
    sell_ticks: int = 0
    book: dict | None = None
    book_time: float = 0.0

    def add_tick(self, t: dict) -> None:
        bid, ask = float(t.get("bid") or 0), float(t.get("ask") or 0)
        if bid > 0:
            self.bid = bid
        if ask > 0:
            self.ask = ask
        if t.get("last"):
            self.last = float(t["last"])
        tm = int(t.get("time_msc") or time.time() * 1000)
        self.time_msc = max(self.time_msc, tm)
        flags = int(t.get("flags") or 0)
        if flags & TICK_FLAG_BUY:
            self.buy_ticks += 1
        if flags & TICK_FLAG_SELL:
            self.sell_ticks += 1
        self.ticks.append((tm, self.bid, self.ask))
        sec = tm // 1000
        mid = (self.bid + self.ask) / 2 if self.bid and self.ask else self.bid or self.ask
        if self.second_mid and self.second_mid[-1][0] == sec:
            s, _, c = self.second_mid[-1]
            self.second_mid[-1] = (s, mid, c + 1)
        else:
            self.second_mid.append((sec, mid, 1))

    def ticks_per_min(self, minutes: int = 1) -> int:
        cutoff = int(time.time()) - 60 * minutes
        return sum(c for s, _, c in self.second_mid if s > cutoff)

    def mid(self) -> float:
        if self.bid and self.ask:
            return (self.bid + self.ask) / 2
        return self.bid or self.ask or self.last

    def view(self) -> dict:
        age = (time.time() * 1000 - self.time_msc) / 1000 if self.time_msc else None
        tpm1 = self.ticks_per_min(1)
        covered_min = min(60.0, max(1.0, (time.time() - self.second_mid[0][0]) / 60)) if self.second_mid else 0
        tpm60 = self.ticks_per_min(60) / covered_min if covered_min else 0
        return {
            "symbol": self.symbol,
            "broker_symbol": self.broker_symbol,
            "bid": self.bid,
            "ask": self.ask,
            "mid": round(self.mid(), 5),
            "spread": round(self.ask - self.bid, 5) if self.bid and self.ask else None,
            "last_tick_age_sec": round(age, 1) if age is not None else None,
            "ticks_1m": tpm1,
            "tick_activity": round(tpm1 / tpm60, 2) if tpm60 and covered_min >= 10 else None,
            "broker_buy_ticks": self.buy_ticks,
            "broker_sell_ticks": self.sell_ticks,
            "book": self.book if self.book and time.time() - self.book_time < 10 else None,
            "series": [[s, round(m, 5)] for s, m, _ in list(self.second_mid)[-900:]],
        }


class MetalsState:
    def __init__(self) -> None:
        self.symbols: dict[str, MT5Symbol] = {}
        self.bridge_connected = False
        self.bridge_info: dict = {}
        self.last_seen = 0.0

    def get(self, sym: str) -> MT5Symbol:
        s = self.symbols.get(sym)
        if s is None:
            s = self.symbols[sym] = MT5Symbol(sym)
        return s

    def handle(self, msg: dict) -> None:
        self.last_seen = time.time()
        typ = msg.get("type")
        if typ == "hello":
            self.bridge_info = {k: msg.get(k) for k in ("broker", "server", "terminal", "symbols")}
            for canon, broker in (msg.get("symbols") or {}).items():
                self.get(canon).broker_symbol = broker
        elif typ == "ticks":
            for t in msg.get("items", []):
                sym = t.get("symbol")
                if sym:
                    self.get(sym).add_tick(t)
        elif typ == "book":
            s = self.get(msg["symbol"])
            s.book = {"bids": msg.get("bids", []), "asks": msg.get("asks", [])}
            s.book_time = time.time()

    def view(self) -> dict:
        return {
            "bridge_connected": self.bridge_connected,
            "bridge_info": self.bridge_info,
            "last_seen_sec": round(time.time() - self.last_seen, 1) if self.last_seen else None,
            "symbols": {k: v.view() for k, v in self.symbols.items()},
        }
