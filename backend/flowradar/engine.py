"""Order-flow engine: buy/sell delta, CVD, whale trades, volume spikes and signals.

All numbers come from Binance aggTrade events. In an aggTrade, field "m" = "buyer is the
market maker". So m == True means the SELLER was the aggressive taker (a market sell),
and m == False means an aggressive market BUY.
"""
from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field

WINDOWS: dict[str, int] = {"1m": 60, "5m": 300, "15m": 900, "1h": 3600}
HISTORY_SEC = 3600


@dataclass(slots=True)
class Bucket:
    sec: int
    buy_q: float = 0.0  # aggressive buy volume in quote (USDT)
    sell_q: float = 0.0
    buy_b: float = 0.0  # in base units (coins)
    sell_b: float = 0.0
    trades: int = 0
    whale_buys: int = 0
    whale_sells: int = 0
    whale_buy_q: float = 0.0
    whale_sell_q: float = 0.0
    close: float = 0.0
    cvd: float = 0.0  # cumulative (buy - sell) in quote at end of this second
    open: float = 0.0  # first / highest / lowest trade price in this second
    high: float = 0.0
    low: float = 0.0


_FIELDS = ("buy_q", "sell_q", "buy_b", "sell_b", "trades", "whale_buys", "whale_sells", "whale_buy_q", "whale_sell_q")


class _Window:
    __slots__ = ("seconds", "buckets", "tot")

    def __init__(self, seconds: int) -> None:
        self.seconds = seconds
        self.buckets: deque[Bucket] = deque()
        self.tot = dict.fromkeys(_FIELDS, 0.0)

    def evict(self, now_sec: int) -> None:
        limit = now_sec - self.seconds
        b = self.buckets
        while b and b[0].sec <= limit:
            old = b.popleft()
            for f in _FIELDS:
                self.tot[f] -= getattr(old, f)


@dataclass
class SymbolFlow:
    market: str
    symbol: str
    last_price: float = 0.0
    open_24h: float = 0.0
    quote_volume_24h: float = 0.0
    cvd: float = 0.0
    started_at: float = field(default_factory=time.time)
    book: dict = field(default_factory=dict)
    signal_5m: str = "NEUTRAL"
    today: dict = field(default_factory=dict)  # live from the <symbol>@kline_1d stream

    def __post_init__(self) -> None:
        self.windows = {k: _Window(v) for k, v in WINDOWS.items()}
        self.history: deque[Bucket] = deque(maxlen=HISTORY_SEC)
        self.current: Bucket | None = None
        self.recent_trades: deque[tuple] = deque(maxlen=400)  # (time_ms, price, qty, is_buy, usd)

    def whale_threshold(self, fraction: float, lo: float, hi: float) -> float:
        return max(lo, min(hi, self.quote_volume_24h * fraction))

    def _bucket(self, sec: int) -> Bucket:
        cur = self.current
        if cur is not None and sec < cur.sec:
            return cur  # late event: count it in the current second, keeps buckets ordered
        if cur is None or cur.sec != sec:
            cur = Bucket(sec=sec, close=self.last_price, cvd=self.cvd)
            self.current = cur
            self.history.append(cur)
            for w in self.windows.values():
                w.buckets.append(cur)
        return cur

    def add_trade(self, t_ms: int, price: float, qty: float, is_buy: bool, whale_usd: float) -> bool:
        """Returns True if the trade is a whale trade."""
        usd = price * qty
        sec = t_ms // 1000
        b = self._bucket(sec)
        if b.trades == 0:
            b.open = b.high = b.low = price
        else:
            if price > b.high:
                b.high = price
            if price < b.low:
                b.low = price
        is_whale = usd >= whale_usd
        tot_updates: list[tuple[str, float]] = [("trades", 1)]
        b.trades += 1
        if is_buy:
            b.buy_q += usd
            b.buy_b += qty
            self.cvd += usd
            tot_updates += [("buy_q", usd), ("buy_b", qty)]
            if is_whale:
                b.whale_buys += 1
                b.whale_buy_q += usd
                tot_updates += [("whale_buys", 1), ("whale_buy_q", usd)]
        else:
            b.sell_q += usd
            b.sell_b += qty
            self.cvd -= usd
            tot_updates += [("sell_q", usd), ("sell_b", qty)]
            if is_whale:
                b.whale_sells += 1
                b.whale_sell_q += usd
                tot_updates += [("whale_sells", 1), ("whale_sell_q", usd)]
        b.close = price
        b.cvd = self.cvd
        self.last_price = price
        for w in self.windows.values():
            # the bucket may belong to a window only if it is still inside it
            for f, v in tot_updates:
                w.tot[f] += v
        self.recent_trades.append((t_ms, price, qty, is_buy, round(usd, 2)))
        return is_whale

    def tick(self, now_sec: int | None = None) -> None:
        now_sec = int(time.time()) if now_sec is None else now_sec
        for w in self.windows.values():
            w.evict(now_sec)

    def window_stats(self, key: str, heavy_delta: float, heavy_spike: float, lean_delta: float) -> dict:
        w = self.windows[key]
        t = w.tot
        buy, sell = max(t["buy_q"], 0.0), max(t["sell_q"], 0.0)
        total = buy + sell
        delta = buy - sell
        ratio = delta / total if total > 0 else 0.0
        # compare with the average volume for the same length of time over the last 24h
        expected = self.quote_volume_24h * (w.seconds / 86400) if self.quote_volume_24h else 0.0
        # if we have been running for less than the window, scale expectation down
        covered = min(w.seconds, max(1.0, time.time() - self.started_at))
        expected *= covered / w.seconds
        spike = total / expected if expected > 0 else 0.0
        sig = classify(ratio, spike, heavy_delta, heavy_spike, lean_delta)
        return {
            "buy_usd": round(buy),
            "sell_usd": round(sell),
            "volume_usd": round(total),
            "buy_qty": _qty(t["buy_b"]),
            "sell_qty": _qty(t["sell_b"]),
            "net_qty": _qty(t["buy_b"] - t["sell_b"]),
            "delta_usd": round(delta),
            "delta_ratio": round(ratio, 3),
            "buy_pct": round(buy / total * 100, 1) if total else 50.0,
            "spike": round(spike, 2),
            "trades": int(t["trades"]),
            "whale_buys": int(t["whale_buys"]),
            "whale_sells": int(t["whale_sells"]),
            "whale_buy_usd": round(max(t["whale_buy_q"], 0)),
            "whale_sell_usd": round(max(t["whale_sell_q"], 0)),
            "signal": sig,
            "score": round(ratio * min(spike, 5.0), 3),
        }

    def flows_compact(self) -> dict:
        """Bought / sold (USD and coins) for every timeframe at once - used by the scanner."""
        out = {}
        for key, w in self.windows.items():
            t = w.tot
            b, s_ = max(t["buy_q"], 0.0), max(t["sell_q"], 0.0)
            out[key] = {
                "b": round(b), "s": round(s_), "d": round(b - s_),
                "bq": _qty(t["buy_b"]), "sq": _qty(t["sell_b"]),
            }
        return out

    def candles(self, interval_sec: int, limit: int = 500) -> list[list[float]]:
        """Candles built from live trades since FlowRadar started: [t, o, h, l, c, volume_usd, bought_usd]."""
        out: list[list[float]] = []
        cur: list[float] | None = None
        for b in list(self.history):
            if b.trades == 0:
                continue
            t = b.sec // interval_sec * interval_sec
            vol = b.buy_q + b.sell_q
            if cur is None or cur[0] != t:
                cur = [t, b.open, b.high, b.low, b.close, vol, b.buy_q]
                out.append(cur)
            else:
                cur[2] = max(cur[2], b.high)
                cur[3] = min(cur[3], b.low)
                cur[4] = b.close
                cur[5] += vol
                cur[6] += b.buy_q
        return [[c[0], c[1], c[2], c[3], c[4], round(c[5]), round(c[6])] for c in out[-limit:]]

    def change_24h_pct(self) -> float:
        if not self.open_24h:
            return 0.0
        return round((self.last_price - self.open_24h) / self.open_24h * 100, 2)

    def cvd_series(self, seconds: int = 900) -> list[list[float]]:
        out = []
        for b in list(self.history)[-seconds:]:
            out.append([b.sec, b.close, round(b.cvd)])
        return out


def _qty(v: float) -> float:
    """Round coin quantities sensibly (BTC needs decimals, PEPE does not)."""
    a = abs(v)
    if a >= 1000:
        return round(v)
    if a >= 1:
        return round(v, 3)
    return float(f"{v:.6g}")


def classify(ratio: float, spike: float, heavy_delta: float, heavy_spike: float, lean_delta: float) -> str:
    if ratio >= heavy_delta and spike >= heavy_spike:
        return "HEAVY_BUY"
    if ratio <= -heavy_delta and spike >= heavy_spike:
        return "HEAVY_SELL"
    if ratio >= lean_delta:
        return "BUYING"
    if ratio <= -lean_delta:
        return "SELLING"
    return "NEUTRAL"
