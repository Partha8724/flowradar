"""Order-flow engine: buy/sell delta, CVD, whale trades, volume spikes and signals.

All numbers come from Binance aggTrade events. In an aggTrade, field "m" = "buyer is the
market maker". So m == True means the SELLER was the aggressive taker (a market sell),
and m == False means an aggressive market BUY.
"""
from __future__ import annotations

import math
import time
from array import array
from collections import deque
from dataclasses import dataclass, field

WINDOWS: dict[str, int] = {"1m": 60, "5m": 300, "15m": 900, "1h": 3600}
HISTORY_SEC = 3600
BOOK_SMOOTH_SEC = 10  # the buyers-vs-sellers reading of the order book shown to people is averaged over this many seconds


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
    buys: int = 0  # how many of the trades were buys; -1 = not known (minutes filled in from Binance candles)


_ALL = ("sec", "buy_q", "sell_q", "buy_b", "sell_b", "trades", "whale_buys", "whale_sells", "whale_buy_q", "whale_sell_q",
        "close", "cvd", "open", "high", "low", "buys")
_INTS = {"sec", "trades", "buys", "whale_buys", "whale_sells"}


class FrozenBucket(array):
    """A finished second, packed into one block of numbers. Reads like a Bucket (b.buy_q, b.sec ...) but takes about a
    fifth of the memory: an hour of seconds for 200 coins would not fit a small server as separate objects."""
    __slots__ = ()

    def __new__(cls, b: "Bucket") -> "FrozenBucket":
        return super().__new__(cls, "d", [float(getattr(b, f)) for f in _ALL])


for _i, _f in enumerate(_ALL):
    setattr(FrozenBucket, _f, property((lambda i: lambda self: int(self[i]))(_i) if _f in _INTS else (lambda i: lambda self: self[i])(_i)))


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
        self.backfill_since: float | None = None  # first minute filled from Binance klines after a restart
        self.book_hist: deque[tuple[float, float, float]] = deque(maxlen=600)  # (time, bid_usd, ask_usd) for smoothing
        self.windows = {k: _Window(v) for k, v in WINDOWS.items()}
        self.history: deque[Bucket] = deque(maxlen=HISTORY_SEC)
        self.current: Bucket | None = None
        # Footprint: for each of the last 61 minutes, how much was bought and sold at each price step.
        self.foot_step = 0.0
        self.foot: deque[list] = deque(maxlen=61)  # [minute, {step: [buys, buy_usd, sells, sell_usd]} or a packed array]
        self.recent_trades: deque[tuple] = deque(maxlen=400)  # (time_ms, price, qty, is_buy, usd, trade_id)
        # Binance aggregate-trade ids already counted. The same trade can arrive twice when two stream
        # connections overlap (a reconnect or a coin-list change): counting it again would double the volume.
        self._seen_ids: deque[int] = deque(maxlen=1500)
        self._seen_set: set[int] = set()
        self._next_id = 0  # ids for trades that come without an exchange id (tests, other sources)

    @property
    def data_since(self) -> float:
        """Earliest second the windows hold data for (earlier than the start after a backfill)."""
        return self.started_at if self.backfill_since is None else min(self.started_at, self.backfill_since)

    def whale_threshold(self, fraction: float, lo: float, hi: float) -> float:
        return max(lo, min(hi, self.quote_volume_24h * fraction))

    # ---------- after a restart ----------
    def backfill(self, minutes: list[dict]) -> int:
        """Add closed 1-minute candles from before this server started (Binance klines with taker-buy volume),
        so the 15m and 1h windows are complete right after a restart. Returns how many minutes were added."""
        start = int(self.started_at)
        first_live = self.windows["1h"].buckets[0].sec if self.windows["1h"].buckets else start
        now = int(time.time())
        rows = sorted((m for m in minutes if m["sec"] + 60 <= min(start, first_live)), key=lambda m: m["sec"])
        if not rows:
            return 0
        added = 0
        for m in reversed(rows):  # newest first, each pushed to the front so the buckets stay in time order
            b = FrozenBucket(Bucket(sec=int(m["sec"]), buy_q=m["buy_q"], sell_q=m["sell_q"], buy_b=m["buy_b"], sell_b=m["sell_b"],
                                    trades=int(m["trades"]), close=m["c"], open=m["o"], high=m["h"], low=m["l"], buys=-1))
            for w in self.windows.values():
                if b.sec > now - w.seconds:
                    w.buckets.appendleft(b)
                    for f in _FIELDS:
                        w.tot[f] += getattr(b, f)
            added += 1
        self.backfill_since = float(rows[0]["sec"]) if self.backfill_since is None else min(self.backfill_since, rows[0]["sec"])
        return added

    def covered_sec(self, key: str) -> int:
        """How many seconds of the window we really have data for (less than the window right after a restart)."""
        return int(min(WINDOWS[key], max(0.0, time.time() - self.data_since)))

    def coverage(self) -> dict:
        """Windows that are not complete yet: {"1h": [12, 60]} = 12 of 60 minutes collected."""
        out = {}
        for k, sec in WINDOWS.items():
            c = self.covered_sec(k)
            if c < sec - 30:
                out[k] = [c // 60, sec // 60]
        return out

    # ---------- order book reading for people ----------
    def set_book(self, book: dict, now: float | None = None) -> None:
        """Keep the raw book summary (the bots read it) and a short history to smooth what people see."""
        self.book = book
        if book and "bid_usd" in book:
            t = time.time() if now is None else now
            self.book_hist.append((t, float(book["bid_usd"]), float(book["ask_usd"])))

    def book_view(self, now: float | None = None) -> dict:
        """The book summary with bid/ask money and buyers-vs-sellers averaged over BOOK_SMOOTH_SEC seconds,
        so it does not flip from 92% to 32% buyers within seconds."""
        if not self.book:
            return {}
        t = time.time() if now is None else now
        pts = [(b, a) for (ts, b, a) in self.book_hist if ts >= t - BOOK_SMOOTH_SEC]
        if not pts:
            return {**self.book, "smooth_sec": 0}
        b = sum(x for x, _ in pts) / len(pts)
        a = sum(y for _, y in pts) / len(pts)
        return {**self.book, "bid_usd": round(b), "ask_usd": round(a), "imbalance": round((b - a) / (b + a), 3) if (b + a) else 0.0,
                "imbalance_now": self.book.get("imbalance"), "smooth_sec": BOOK_SMOOTH_SEC}

    def _bucket(self, sec: int) -> Bucket:
        cur = self.current
        if cur is not None and sec < cur.sec:
            return cur  # late event: count it in the current second, keeps buckets ordered
        if cur is None or cur.sec != sec:
            if cur is not None:  # the previous second is finished: pack it to save memory
                fb = FrozenBucket(cur)
                if self.history and self.history[-1] is cur:
                    self.history[-1] = fb
                for w in self.windows.values():
                    if w.buckets and w.buckets[-1] is cur:
                        w.buckets[-1] = fb
            cur = Bucket(sec=sec, close=self.last_price, cvd=self.cvd)
            self.current = cur
            self.history.append(cur)
            for w in self.windows.values():
                w.buckets.append(cur)
        return cur

    def seen_trade(self, trade_id: int) -> bool:
        """True if this exchange trade id was already counted; otherwise remembers it."""
        if trade_id in self._seen_set:
            return True
        if len(self._seen_ids) == self._seen_ids.maxlen:
            self._seen_set.discard(self._seen_ids[0])
        self._seen_ids.append(trade_id)
        self._seen_set.add(trade_id)
        return False

    def add_trade(self, t_ms: int, price: float, qty: float, is_buy: bool, whale_usd: float, trade_id: int | None = None) -> bool:
        """Returns True if the trade is a whale trade. A trade id that was already counted is ignored."""
        if trade_id is not None:
            if self.seen_trade(trade_id):
                return False
            if trade_id > self._next_id:
                self._next_id = trade_id  # a trade with no id still gets a larger one than every real id
        else:
            self._next_id += 1
            trade_id = self._next_id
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
            b.buys += 1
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
        self._foot_add(sec // 60, price, usd, is_buy)
        b.close = price
        b.cvd = self.cvd
        self.last_price = price
        for w in self.windows.values():
            # the bucket may belong to a window only if it is still inside it
            for f, v in tot_updates:
                w.tot[f] += v
        self.recent_trades.append((t_ms, price, qty, is_buy, round(usd, 2), trade_id))
        return is_whale

    def _foot_add(self, minute: int, price: float, usd: float, is_buy: bool) -> None:
        if not self.foot_step:  # one step per coin, about 0.02% of its price, rounded to 1, 2 or 5
            raw = price * 0.0002
            base = 10.0 ** math.floor(math.log10(raw))
            self.foot_step = next(base * k for k in (1, 2, 5, 10) if base * k >= raw * 0.999)
        if not self.foot or minute > self.foot[-1][0]:
            if self.foot:  # pack the finished minute to save memory
                self.foot[-1][1] = array("d", [x for step, v in self.foot[-1][1].items() for x in (step, *v)])
            self.foot.append([minute, {}])
        row = self.foot[-1][1].setdefault(int(price / self.foot_step), [0, 0.0, 0, 0.0])
        i = 0 if is_buy else 2
        row[i] += 1
        row[i + 1] += usd

    def footprint(self, first_minute: int):
        """(price, buys, buy_usd, sells, sell_usd) for every price step traded since first_minute."""
        for minute, data in self.foot:
            if minute < first_minute:
                continue
            rows = data.items() if isinstance(data, dict) else ((data[i], data[i + 1:i + 5]) for i in range(0, len(data), 5))
            for step, v in rows:
                yield (step + 0.5) * self.foot_step, v[0], v[1], v[2], v[3]

    def trades_after(self, cursor: int) -> list[tuple]:
        """Recent trades newer than the cursor (a trade id). A cursor that is a time in ms (from a page
        loaded before trade ids were sent) is read as a time instead."""
        if cursor > 100_000_000_000:  # a millisecond time, not an id
            return [t for t in self.recent_trades if t[0] > cursor]
        return [t for t in self.recent_trades if t[5] > cursor]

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
        covered = min(w.seconds, max(1.0, time.time() - self.data_since))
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
