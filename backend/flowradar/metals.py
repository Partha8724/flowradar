"""Forex, gold and silver from your MT5 broker (sent by mt5_bridge).

Important: forex and spot XAUUSD / XAGUSD trade over the counter. MT5 has no central
"traded volume" - only your broker's ticks. So for these symbols we show:
  * live bid / ask / spread and today's change
  * tick activity (how fast prices are updating vs normal)
  * tick pressure: how many price moves were UP vs DOWN (a direction proxy, not volume)
Real exchange buy/sell order flow for gold & silver comes from Binance XAUUSDT / XAGUSDT.
"""
from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field

# MT5 tick flags (MqlTick.flags)
TICK_FLAG_BUY = 32
TICK_FLAG_SELL = 64

PRESSURE_WINDOWS = {"1m": 60, "5m": 300, "15m": 900, "1h": 3600}


def category_of(sym: str, path: str = "") -> str:
    p = path.lower()
    s = sym.upper()
    if s.startswith(("XAU", "XAG", "XPT", "XPD")) or "metal" in p:
        return "metals"
    if any(k in p for k in ("index", "indices", "cash", "cfd")) or s.startswith(("US30", "NAS", "SPX", "US500", "GER", "UK100", "JP225")):
        return "indices"
    if any(k in p for k in ("crypto",)):
        return "crypto"
    if any(k in p for k in ("energ", "oil")) or s.startswith(("XTI", "XBR", "USOIL", "UKOIL", "WTI", "BRENT", "XNG")):
        return "energy"
    return "forex"


@dataclass
class MT5Symbol:
    symbol: str
    broker_symbol: str = ""
    description: str = ""
    path: str = ""
    digits: int = 5
    point: float = 0.0
    day_open: float = 0.0
    bid: float = 0.0
    ask: float = 0.0
    last: float = 0.0
    time_msc: int = 0
    # per second: [sec, mid, ticks, up_moves, down_moves]
    seconds: deque = field(default_factory=lambda: deque(maxlen=3600))
    buy_ticks: int = 0  # only if the broker sends exchange-style flags
    sell_ticks: int = 0
    book: dict | None = None
    book_time: float = 0.0
    source: str = "mt5"  # "mt5" (your broker, via mt5_bridge) or a public exchange: "okx", "binance" (pricefeed.py)
    _last_mid: float = 0.0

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
        mid = self.mid()
        up = 1 if self._last_mid and mid > self._last_mid else 0
        down = 1 if self._last_mid and mid < self._last_mid else 0
        self._last_mid = mid
        sec = tm // 1000
        if self.seconds and self.seconds[-1][0] == sec:
            row = self.seconds[-1]
            row[1] = mid
            row[2] += 1
            row[3] += up
            row[4] += down
        elif not self.seconds or sec > self.seconds[-1][0]:
            self.seconds.append([sec, mid, 1, up, down])

    def mid(self) -> float:
        if self.bid and self.ask:
            return (self.bid + self.ask) / 2
        return self.bid or self.ask or self.last

    def _sum(self, seconds: int) -> tuple[int, int, int]:
        cutoff = int(time.time()) - seconds
        ticks = ups = downs = 0
        for s, _, c, u, d in reversed(self.seconds):
            if s <= cutoff:
                break
            ticks += c
            ups += u
            downs += d
        return ticks, ups, downs

    def pressure(self) -> dict:
        out = {}
        for k, secs in PRESSURE_WINDOWS.items():
            ticks, ups, downs = self._sum(secs)
            moves = ups + downs
            out[k] = {
                "ticks": ticks,
                "up": ups,
                "down": downs,
                "up_pct": round(ups / moves * 100, 1) if moves else 50.0,
            }
        return out

    def view(self, series_sec: int = 900) -> dict:
        age = (time.time() * 1000 - self.time_msc) / 1000 if self.time_msc else None
        tpm1 = self._sum(60)[0]
        covered_min = min(60.0, max(1.0, (time.time() - self.seconds[0][0]) / 60)) if self.seconds else 0
        tpm60 = self._sum(3600)[0] / covered_min if covered_min else 0
        mid = self.mid()
        spread = self.ask - self.bid if self.bid and self.ask else None
        pip = self.point * 10 if self.point and self.digits in (3, 5) else self.point
        sampled = self.source != "mt5"  # a public feed is read every few seconds: its updates are not market ticks
        return {
            "symbol": self.symbol,
            "source": self.source,
            "broker_symbol": self.broker_symbol,
            "description": self.description,
            "category": category_of(self.symbol, self.path),
            "digits": self.digits,
            "bid": self.bid,
            "ask": self.ask,
            "mid": round(mid, self.digits + 1),
            "spread": round(spread, self.digits) if spread is not None else None,
            "spread_pips": round(spread / pip, 1) if spread is not None and pip else None,
            "day_open": self.day_open,
            "chg_pct": round((mid - self.day_open) / self.day_open * 100, 3) if self.day_open and mid else None,
            "last_tick_age_sec": round(age, 1) if age is not None else None,
            "ticks_1m": None if sampled else tpm1,
            "tick_activity": round(tpm1 / tpm60, 2) if tpm60 and covered_min >= 10 and not sampled else None,
            "pressure": self.pressure(),
            "broker_buy_ticks": self.buy_ticks,
            "broker_sell_ticks": self.sell_ticks,
            "book": self.book if self.book and time.time() - self.book_time < 10 else None,
            "series": [[s[0], round(s[1], self.digits + 1)] for s in list(self.seconds)[-series_sec:]],
        }


class MetalsState:
    """State for every symbol the MT5 bridge sends (forex, metals, indices...)."""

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
        elif typ == "info":
            for it in msg.get("items", []):
                s = self.get(it["symbol"])
                s.description = it.get("description") or s.description
                s.path = it.get("path") or s.path
                s.digits = int(it.get("digits") or s.digits)
                s.point = float(it.get("point") or s.point)
                if it.get("day_open"):
                    s.day_open = float(it["day_open"])
        elif typ == "ticks":
            for t in msg.get("items", []):
                sym = t.get("symbol")
                if sym:
                    s = self.get(sym)
                    s.source = t.get("source") or "mt5"  # the MT5 bridge sends none; pricefeed.py names its exchange
                    s.add_tick(t)
        elif typ == "book":
            s = self.get(msg["symbol"])
            s.book = {"bids": msg.get("bids", []), "asks": msg.get("asks", [])}
            s.book_time = time.time()

    def view(self, series_sec: int = 900) -> dict:
        return {
            "bridge_connected": self.bridge_connected,
            "bridge_info": self.bridge_info,
            "last_seen_sec": round(time.time() - self.last_seen, 1) if self.last_seen else None,
            "symbols": {k: v.view(series_sec) for k, v in self.symbols.items()},
        }
