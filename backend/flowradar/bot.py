"""FlowRadar AI bot - DEMO MONEY ONLY.

What it does
1. Every few seconds it reads each bot coin's live order book and order flow and turns them into
   15 numbers ("features"): book imbalance near / far from the price, wall bias, buy-sell pressure
   over 10s / 60s / 5m, recent price move, activity, whales, spread, open interest, top-trader longs.
2. A small online model (logistic regression) turns the features into "chance the price is higher in
   N seconds". It LEARNS ALL THE TIME: every sample is checked N seconds later against what really
   happened and the model is corrected (gradient step). Bot trades that lost are learned again with
   extra weight - this is how it learns from its mistakes.
3. When the model is confident enough (and has learned enough samples) it opens a trade on the
   Binance DEMO account (demo-fapi / demo-api), with take-profit, stop-loss and a time limit.

Safety
- Orders ALWAYS go to Binance's demo servers. The bot never talks to the live trading API.
- Order size, open positions, trades per day and leverage are capped.
- After several losses in a row it pauses and keeps learning without trading.
Learning on past data does not guarantee future profit - this is an experiment on fake money.
"""
from __future__ import annotations

import asyncio
import dataclasses
import json
import logging
import math
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .config import Settings
from .engine import SymbolFlow
from .ml import Head
from .forward import screen
from .trading import TradeError, Trader, floor_step

log = logging.getLogger("flowradar.bot")

FEATURES: list[tuple[str, str]] = [
    ("imb20", "Order book: buy vs sell orders (top 20 levels)"),
    ("imb_near", "Order book: buy vs sell orders within 0.25%"),
    ("imb_far", "Order book: buy vs sell orders within 1%"),
    ("wall_bias", "Bigger wall below vs above the price"),
    ("flow10", "Buy/sell pressure, last 10s"),
    ("flow60", "Buy/sell pressure, last 60s"),
    ("flow300", "Buy/sell pressure, last 5m"),
    ("ret10", "Price move, last 10s"),
    ("ret60", "Price move, last 60s"),
    ("ret300", "Price move, last 5m"),
    ("activity", "Trading activity vs normal"),
    ("whales", "Whale buys vs whale sells, 5m"),
    ("spread", "Spread"),
    ("oi5", "Open interest change, 5m"),
    ("top_long", "Top traders long %"),
    ("vol5m", "Volatility, last 5m"),
    ("vol1h", "Volatility, last 1h"),
    ("trend", "Trend (fast vs slow average, 1-min)"),
    ("er15m", "Trend cleanness (efficiency, 15m)"),
    ("tod_sin", "Time of day (a)"),
    ("tod_cos", "Time of day (b)"),
    ("funding", "Funding rate"),
]
# indexes used by strategies
I_NEAR, I_FLOW10, I_FLOW60, I_RET300, I_ACT, I_VOL5, I_TREND, I_ER = 1, 4, 5, 9, 10, 15, 17, 18
NF = len(FEATURES)


# ---------------------------------------------------------------- features
def _window(f: SymbolFlow, now: int, sec: int) -> tuple[float, float, float, float]:
    """buy, sell, whale buy, whale sell (USD) in the last `sec` seconds."""
    b = s = wb = ws = 0.0
    for k in reversed(f.history):
        if k.sec <= now - sec:
            break
        b += k.buy_q
        s += k.sell_q
        wb += k.whale_buy_q
        ws += k.whale_sell_q
    return b, s, wb, ws


def _price_ago(f: SymbolFlow, now: int, sec: int) -> float:
    for k in reversed(f.history):
        if k.sec <= now - sec and k.close > 0:
            return k.close
    return 0.0


def _ratio(a: float, b: float) -> float:
    return (a - b) / (a + b) if a + b > 0 else 0.0


def minute_closes(f: SymbolFlow, now: int, minutes: int = 60) -> list[float]:
    """Last trade price of each of the last N minutes (oldest first), carried forward over gaps."""
    by_min: dict[int, float] = {}
    for k in reversed(f.history):
        m = k.sec // 60
        if m <= now // 60 - minutes:
            break
        if k.close > 0 and m not in by_min:
            by_min[m] = k.close
    out, last = [], 0.0
    for m in range(now // 60 - minutes + 1, now // 60 + 1):
        last = by_min.get(m, last)
        if last > 0:
            out.append(last)
    return out


def ema(vals: list[float], n: int) -> float:
    if not vals:
        return 0.0
    k, e = 2 / (n + 1), vals[0]
    for v in vals[1:]:
        e = v * k + e * (1 - k)
    return e


def _std(xs: list[float]) -> float:
    if len(xs) < 2:
        return 0.0
    m = sum(xs) / len(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def regime(f: SymbolFlow, now: int) -> tuple[float, float, float, float]:
    """(5m volatility bps, 1h volatility bps, trend bps, efficiency ratio 15m)."""
    closes = minute_closes(f, now, 60)
    px = f.last_price
    # 10-second returns over 5 minutes, scaled to a 5-minute move
    tens = []
    for k in reversed(f.history):
        if k.sec <= now - 300:
            break
        if k.sec % 10 == 0 and k.close > 0:
            tens.append(k.close)
    r10 = [(b / a - 1) * 1e4 for a, b in zip(tens[1:], tens[:-1]) if a > 0]
    vol5 = _std(r10) * math.sqrt(30) if r10 else 0.0
    r1m = [(b / a - 1) * 1e4 for a, b in zip(closes[:-1], closes[1:]) if a > 0]
    vol1h = _std(r1m) * math.sqrt(60) if r1m else 0.0
    trend = (ema(closes, 10) / ema(closes, 30) - 1) * 1e4 if len(closes) >= 15 and px > 0 else 0.0
    last15 = closes[-16:]
    path = sum(abs(b - a) for a, b in zip(last15[:-1], last15[1:]))
    er = abs(last15[-1] - last15[0]) / path if len(last15) >= 5 and path > 0 else 0.0
    return vol5, vol1h, trend, er


def _depth_imbalance(bids: list, asks: list, mid: float, pct: float) -> float:
    lo, hi = mid * (1 - pct / 100), mid * (1 + pct / 100)
    b = sum(p * q for p, q in bids if p >= lo)
    a = sum(p * q for p, q in asks if p <= hi)
    return _ratio(b, a)


def build_features(f: SymbolFlow, book: tuple[list, list] | None, pos: dict | None, now: int | None = None) -> list[float] | None:
    now = now or int(time.time())
    px = f.last_price
    st = f.book or {}
    if px <= 0 or not st:
        return None
    imb20 = float(st.get("imbalance") or 0.0)
    near = far = imb20
    if book and book[0] and book[1]:
        mid = (book[0][0][0] + book[1][0][0]) / 2
        near = _depth_imbalance(book[0], book[1], mid, 0.25)
        far = _depth_imbalance(book[0], book[1], mid, 1.0)
    bw, aw = st.get("bid_wall") or {}, st.get("ask_wall") or {}
    wall = math.log((float(bw.get("usd") or 0) + 1) / (float(aw.get("usd") or 0) + 1))
    b10, s10, _, _ = _window(f, now, 10)
    b60, s60, _, _ = _window(f, now, 60)
    b300, s300, wb, ws = _window(f, now, 300)

    def ret(sec: int) -> float:
        old = _price_ago(f, now, sec)
        return (px / old - 1) * 1e4 if old > 0 else 0.0  # basis points

    normal_60s = f.quote_volume_24h / 1440 if f.quote_volume_24h else 0.0
    activity = math.log1p((b60 + s60) / normal_60s) if normal_60s > 0 else 0.0
    spread = float(st.get("spread_pct") or 0.0) * 100  # bps
    pos = pos or {}
    oi5 = float(pos.get("oi_chg_5m_pct") or 0.0)
    top = (pos.get("top") or {}).get("top_long_pct")
    top_long = (float(top) - 50.0) / 10.0 if top is not None else 0.0
    vol5, vol1h, trend, er = regime(f, now)
    hour = (now % 86400) / 3600
    funding = float(pos.get("funding_rate") or 0.0) * 1e4  # bps per 8h
    return [imb20, near, far, wall, _ratio(b10, s10), _ratio(b60, s60), _ratio(b300, s300),
            ret(10), ret(60), ret(300), activity, _ratio(wb, ws), spread, oi5, top_long,
            vol5, vol1h, trend, er, math.sin(hour / 24 * 2 * math.pi), math.cos(hour / 24 * 2 * math.pi), funding]


# ---------------------------------------------------------------- model

def _avg_fill(order: dict, last: float) -> float:
    """Average fill price of a Binance order answer, or 0 when it is missing or clearly wrong (more than 5% from the market)."""
    try:
        qty = float(order.get("executedQty") or 0)
        avg = float(order.get("avgPrice") or 0) or (float(order.get("cummulativeQuoteQty") or 0) / qty if qty else 0.0)
    except (TypeError, ValueError):
        return 0.0
    if avg <= 0 or (last > 0 and abs(avg / last - 1) > 0.05):
        return 0.0
    return avg

class OnlineModel:
    """Logistic regression trained one sample at a time, with running feature scaling."""

    def __init__(self, n: int = NF, lr: float = 0.03, l2: float = 1e-4) -> None:
        self.n, self.lr, self.l2 = n, lr, l2
        self.w = [0.0] * n
        self.b = 0.0
        self.count = 0
        self.mean = [0.0] * n
        self.m2 = [0.0] * n
        self.g2 = [1e-8] * (n + 1)  # AdaGrad memory

    def _scale(self, x: list[float]) -> list[float]:
        out = []
        for i, v in enumerate(x):
            var = self.m2[i] / self.count if self.count > 1 else 1.0
            sd = math.sqrt(var) if var > 1e-12 else 1.0
            out.append(max(-5.0, min(5.0, (v - self.mean[i]) / sd)))
        return out

    def observe(self, x: list[float]) -> None:
        """Update the running mean / variance (Welford)."""
        self.count += 1
        for i, v in enumerate(x):
            d = v - self.mean[i]
            self.mean[i] += d / self.count
            self.m2[i] += d * (v - self.mean[i])

    def predict(self, x: list[float]) -> float:
        z = self.b + sum(w * v for w, v in zip(self.w, self._scale(x)))
        return 1 / (1 + math.exp(-max(-30.0, min(30.0, z))))

    def contributions(self, x: list[float]) -> list[float]:
        return [w * v for w, v in zip(self.w, self._scale(x))]

    def learn(self, x: list[float], y: int, weight: float = 1.0) -> float:
        """One gradient step. Returns the error before the step."""
        xs = self._scale(x)
        p = 1 / (1 + math.exp(-max(-30.0, min(30.0, self.b + sum(w * v for w, v in zip(self.w, xs))))))
        err = (p - y) * weight
        for i, v in enumerate(xs):
            g = err * v + self.l2 * self.w[i]
            self.g2[i] += g * g
            self.w[i] -= self.lr * g / math.sqrt(self.g2[i])
        self.g2[-1] += err * err
        self.b -= self.lr * err / math.sqrt(self.g2[-1])
        return p - y

    def to_dict(self) -> dict:
        return {"w": self.w, "b": self.b, "count": self.count, "mean": self.mean, "m2": self.m2, "g2": self.g2}

    @classmethod
    def from_dict(cls, d: dict) -> "OnlineModel":
        m = cls()
        if len(d.get("w", [])) == m.n:
            m.w, m.b, m.count = list(d["w"]), float(d["b"]), int(d["count"])
            m.mean, m.m2, m.g2 = list(d["mean"]), list(d["m2"]), list(d["g2"])
        return m


# ---------------------------------------------------------------- bot
@dataclass
class BotSettings:
    symbols: list[str]
    order_usd: float = 100.0
    confidence: float = 0.55
    tp_bps: float = 40.0
    sl_bps: float = 25.0
    max_hold_sec: int = 600
    max_open: int = 3
    leverage: int = 2
    strategy: str = "ai"  # ai | a Bot Arena strategy key | best
    markets: list = field(default_factory=list)  # futures and/or spot ([] = the server's bot market)

    def clean(self, cap_usd: float, max_lev: int) -> None:
        self.symbols = [s.upper().strip() for s in self.symbols if s.strip()][:12]
        self.order_usd = max(10.0, min(float(self.order_usd), cap_usd))
        self.confidence = max(0.52, min(float(self.confidence), 0.95))
        self.tp_bps = max(3.0, min(float(self.tp_bps), 500.0))
        self.sl_bps = max(3.0, min(float(self.sl_bps), 500.0))
        self.max_hold_sec = int(max(30, min(int(self.max_hold_sec), 86400)))
        self.max_open = int(max(1, min(int(self.max_open), 10)))
        self.leverage = int(max(1, min(int(self.leverage), max_lev)))
        if not isinstance(self.strategy, str) or not self.strategy:
            self.strategy = "ai"


@dataclass
class Position:
    symbol: str
    side: str  # LONG / SHORT
    qty: float
    entry: float
    usd: float
    opened: float
    p: float
    x: list[float]
    reasons: list[str]
    close_qty: str = ""
    tp_bps: float = 0.0  # 0 = use the runner's settings
    sl_bps: float = 0.0
    hold_sec: int = 0
    strategy: str = "ai"
    maker: bool = False
    trail: bool = False
    best: float = 0.0
    tier: str = ""
    market: str = ""


@dataclass
class Sample:
    t: float
    price: float
    x: list[float]
    p: float


@dataclass
class Pending:
    """A market snapshot waiting for its future: which barrier does the price hit first?"""
    t: float
    price: float
    x: list[float]
    up: float  # bps target for a LONG (stop for a SHORT is the same distance)
    dn: float  # bps stop for a LONG (target for a SHORT)
    p_dir: float
    hi: float = 0.0
    lo: float = 0.0
    long_res: int = -1  # -1 open, 1 target first, 0 stop first / time out
    short_res: int = -1


def barriers(x: list[float], cfg: Settings) -> tuple[float, float]:
    """Volatility-scaled profit target / stop (bps): bigger when the coin moves more."""
    vol5 = x[I_VOL5] if x else 0.0
    sigma = max(8.0, vol5)
    up = max(cfg.bot_min_tp_bps, min(300.0, 1.5 * sigma))
    dn = max(cfg.bot_min_tp_bps * 0.6, min(200.0, 1.0 * sigma))
    return round(up, 1), round(dn, 1)


class Brain:
    """The shared learning part.

    Three prediction heads, each a team of a linear model + a neural network mixed by Hedge:
      dir   - is the price higher in N seconds?            (shown as "chance up")
      long  - does a LONG hit its profit target before its stop?   (triple-barrier label)
      short - does a SHORT hit its profit target before its stop?
    It learns from every market snapshot and from every finished trade (mistakes count extra),
    tests itself before learning (honest accuracy), checks its calibration and notices market changes.
    """

    def __init__(self, cfg: Settings, path: Path) -> None:
        self.cfg = cfg
        self.path = path
        self.heads = {"dir": Head(NF, seed=1), "long": Head(NF, seed=2), "short": Head(NF, seed=3)}
        self.tape_time: dict[str, int] = {}
        self.tape_id: dict[str, int] = {}
        self.samples: dict[str, deque[Pending]] = {}
        self.recent: deque[int] = deque(maxlen=1000)  # dir head: 1 = right
        self.recent_conf: deque[int] = deque(maxlen=300)
        self.acc_history: deque[list] = deque(maxlen=500)  # [time, accuracy, confident accuracy, samples]
        self.signals: dict[str, dict] = {}
        self.features: dict[str, list[float]] = {}
        self.learned_trades = 0
        self.observed = 0
        self.drifts: deque[dict] = deque(maxlen=20)
        self.confidence = cfg.bot_confidence
        if path.exists():
            try:
                d = json.loads(path.read_text())
                if d.get("nf") == NF:
                    for k, h in self.heads.items():
                        h.load(d.get("heads", {}).get(k, {}))
                    self.recent.extend(d.get("recent", []))
                    self.recent_conf.extend(d.get("recent_conf", []))
                    self.acc_history.extend(d.get("acc_history", []))
                    self.drifts.extend(d.get("drifts", []))
                    self.learned_trades = int(d.get("learned_trades", 0))
                    self.observed = int(d.get("observed", 0))
            except Exception as e:
                log.warning("bot: could not load brain (%s) - starting fresh", e)

    @property
    def count(self) -> int:
        return self.observed

    def save(self) -> None:
        d = {"nf": NF, "heads": {k: h.to_dict() for k, h in self.heads.items()}, "recent": list(self.recent),
             "recent_conf": list(self.recent_conf), "acc_history": list(self.acc_history), "drifts": list(self.drifts),
             "learned_trades": self.learned_trades, "observed": self.observed}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(d))
        tmp.replace(self.path)

    def reset(self) -> None:
        self.heads = {"dir": Head(NF, seed=1), "long": Head(NF, seed=2), "short": Head(NF, seed=3)}
        self.recent.clear()
        self.recent_conf.clear()
        self.acc_history.clear()
        self.samples.clear()
        self.tape_time.clear()
        self.tape_id.clear()
        self.features.clear()
        self.signals.clear()
        self.drifts.clear()
        self.learned_trades = 0
        self.observed = 0
        self.save()

    def accuracy(self, confident: bool = False) -> float | None:
        d = self.recent_conf if confident else self.recent
        return round(sum(d) / len(d), 4) if d else None

    def reasons(self, x: list[float], head: str = "dir", k: int = 3) -> list[str]:
        h = self.heads[head]
        lin = h.models[0]
        xs = h.scaler.transform(x)
        c = [w * v for w, v in zip(lin.w, xs)]
        skip = {"tod_sin", "tod_cos"}  # time of day helps the model but is not a useful "reason" to show
        idx = [i for i in sorted(range(NF), key=lambda i: -c[i]) if FEATURES[i][0] not in skip][:k]
        return [f"{FEATURES[i][1]} {'↑' if xs[i] > 0 else '↓'}" for i in idx if c[i] > 0.02]

    def ready(self) -> tuple[bool, str]:
        need = self.cfg.bot_min_samples
        got = min(self.heads["long"].learned, self.heads["short"].learned)
        if got < need:
            return False, f"Learning first: {got}/{need} finished market tests"
        acc = self.accuracy(True)
        if acc is not None and len(self.recent_conf) >= 50 and acc < 0.5:
            return False, f"Confident predictions are only {acc * 100:.0f}% right - learning more before trading"
        return True, ""

    def _fees(self) -> float:
        maker = self.cfg.bot_entry == "maker"
        return (self.cfg.bot_maker_fee_bps if maker else self.cfg.bot_fee_bps) + self.cfg.bot_fee_bps

    def decide(self, sym: str, min_p: float) -> tuple[str, float, float, float, float] | None:
        """(side, chance to win, expected bps, target, stop) if a trade has positive expected value."""
        s = self.signals.get(sym)
        if not s:
            return None
        best = None
        for side, p, ev in (("LONG", s["p_long"], s["ev_long"]), ("SHORT", s["p_short"], s["ev_short"])):
            if p >= min_p and ev >= self.cfg.bot_min_ev_bps and (best is None or ev > best[2]):
                best = (side, p, ev, s["tp"], s["sl"])
        if best and s.get("checks", {}).get(best[0]) != "Pass":
            return None
        return best

    def step(self, now: float, syms: list[str], flows: dict[str, SymbolFlow],
             book: Callable[[str], Any], positions: Callable[[str], Any]) -> None:
        horizon = self.cfg.bot_horizon_sec
        t_ms = int(now * 1000)
        for sym in syms:
            f = flows.get(sym)
            self.signals.pop(sym, None)
            self.features.pop(sym, None)
            if f is None:
                self.samples.pop(sym, None)
                continue
            px = f.last_price
            q = self.samples.setdefault(sym, deque(maxlen=3000))
            tape = f.recent_trades
            if not tape or not 0 <= t_ms - tape[-1][0] <= 5000 or not 0 < px < math.inf:
                q.clear()
                self.tape_time.pop(sym, None)
                self.tape_id.pop(sym, None)
                continue
            # Old bucket highs/lows can precede the prediction. Process only new prints.
            previous = self.tape_time.get(sym, tape[-1][0])
            if (tape[-1][0] < previous or tape[-1][0] - previous > 5000 or
                    (len(tape) == tape.maxlen and tape[0][0] > previous)):
                q.clear()  # cannot reconstruct the first touch across lost data
            # Exchange timestamps can trail the server clock. Keep the last observed
            # print as the cursor rather than dropping late arrivals every step.
            last_id = self.tape_id.get(sym, -1)
            self.tape_id[sym] = tape[-1][5]
            self.tape_time[sym] = tape[-1][0]
            ticks = sorted((row[0], i, row[1]) for i, row in enumerate(tape)
                           if (row[0] > previous or (row[0] == previous and row[5] > last_id))
                           and row[0] <= t_ms and 0 < row[1] < math.inf)
            for s in list(q):
                expiry = int((s.t + horizon) * 1000)
                timed_out = t_ms >= expiry
                before = s.long_res, s.short_res
                for ts, _, price in ticks:
                    if ts > expiry or min(s.long_res, s.short_res) >= 0:
                        break
                    if ts <= s.t * 1000:
                        continue
                    move = (price / s.price - 1) * 1e4
                    if s.long_res < 0:
                        if move <= -s.dn:
                            s.long_res = 0
                        elif move >= s.up:
                            s.long_res = 1
                    if s.short_res < 0:
                        if move >= s.dn:
                            s.short_res = 0
                        elif move <= -s.up:
                            s.short_res = 1
                if timed_out:
                    s.long_res = max(0, s.long_res)
                    s.short_res = max(0, s.short_res)
                for head, old, result in (("long", before[0], s.long_res), ("short", before[1], s.short_res)):
                    if old < 0 <= result and self.heads[head].learn(s.x, result, t_ms):
                        self.drifts.append({"time": t_ms, "head": head, "symbol": sym})
                if timed_out:
                    end = next((r[1] for r in reversed(tape) if max(s.t * 1000, expiry - 5000) < r[0] <= expiry), None)
                    if end and 0 < end < math.inf:
                        move = (end / s.price - 1) * 1e4
                        if abs(move) >= self.cfg.bot_min_move_bps:
                            y = int(move > 0)
                            right = int((s.p_dir >= 0.5) == bool(y))
                            self.recent.append(right)
                            if abs(s.p_dir - 0.5) >= 0.1:
                                self.recent_conf.append(right)
                            self.heads["dir"].learn(s.x, y, t_ms)
                    q.remove(s)
            # 2) new snapshot + predictions
            x = build_features(f, book(sym), positions(sym), int(now))
            if x is None or not all(map(math.isfinite, x)):
                continue
            for h in self.heads.values():
                h.scaler.observe(x)
            self.observed += 1
            p_dir = self.heads["dir"].predict(x)
            p_long, p_short = self.heads["long"].predict(x), self.heads["short"].predict(x)
            up, dn = barriers(x, self.cfg)
            # Reserve one quoted spread for execution friction in addition to fees.
            fees = self._fees() + max(0., float(f.book.get("spread_pct") or 0.) * 100)
            checks = {side: screen(f, now, "ai", side, up, dn, fees,
                                   x[I_TREND], x[I_ER], x[I_VOL5], x[I_RET300], x[I_FLOW10], x[I_FLOW60])
                      for side in ("LONG", "SHORT")}
            ev_long = p_long * up - (1 - p_long) * dn - fees
            ev_short = p_short * up - (1 - p_short) * dn - fees
            if not q or now - q[-1].t >= self.cfg.bot_sample_sec:
                q.append(Pending(now, px, x, up, dn, p_dir, px, px))
            self.features[sym] = x
            best = "long" if ev_long >= ev_short else "short"
            self.signals[sym] = {
                "p": round(p_dir, 4), "p_long": round(p_long, 4), "p_short": round(p_short, 4),
                "ev_long": round(ev_long, 2), "ev_short": round(ev_short, 2), "tp": up, "sl": dn,
                "price": px, "checks": checks, "reasons": self.reasons(x, best), "time": t_ms,
            }
        if int(now) % 300 == 0 and self.recent and (not self.acc_history or t_ms - self.acc_history[-1][0] > 200_000):
            self.acc_history.append([t_ms, self.accuracy(), self.accuracy(True), self.observed])

    def learn_from_trade(self, pos: Position, exit_px: float) -> str:
        """Learn the trade again; a wrong trade counts extra (learn from mistakes)."""
        if len(pos.x) != NF:
            return "Learned by the bot you copy."
        d = 1 if pos.side == "LONG" else -1
        move = (exit_px / pos.entry - 1) * 1e4 * d if pos.entry else 0.0
        won = move - self._fees() > 0
        head = self.heads["long" if pos.side == "LONG" else "short"]
        lin = head.models[0]
        xs = head.scaler.transform(pos.x)
        contrib = [w * v for w, v in zip(lin.w, xs)]
        before = list(lin.w)
        head.learn(pos.x, int(won), int(time.time() * 1000), weight=1.0 if won else self.cfg.bot_mistake_weight)
        self.learned_trades += 1
        if won:
            return "Worked - the signals that led here were reinforced."
        worst = sorted(range(NF), key=lambda i: -contrib[i])[:2]
        parts = [f"{FEATURES[i][1]} ({before[i]:+.2f} → {lin.w[i]:+.2f})" for i in worst if contrib[i] > 0]
        return "Mistake - now trusting less: " + "; ".join(parts) if parts else "Mistake - learned from it."

    def view(self) -> dict:
        heads = {}
        for k, h in self.heads.items():
            heads[k] = {"learned": h.learned, "models": [{"name": n, "weight": round(w, 3)} for n, w in zip(h.hedge.names, h.hedge.weights())],
                        "calibration": h.calib.view(), "drift_events": h.drift.events[-5:],
                        "fast_relearn": h.learned < h.boost_until}
        lg = self.heads["long"]
        imp = lg.models[1].importance()
        lin = lg.models[0].w
        mx = max(imp) or 1.0
        return {
            "engine": "v2: linear + neural network team, triple-barrier labels, expected-value decisions",
            "samples": self.observed, "learned_trades": self.learned_trades,
            "accuracy": self.accuracy(), "accuracy_n": len(self.recent),
            "confident_accuracy": self.accuracy(True), "confident_n": len(self.recent_conf),
            "weights": [{"key": k, "label": lbl, "w": round(w, 4), "importance": round(i / mx, 3)}
                        for (k, lbl), w, i in zip(FEATURES, lin, imp)],
            "heads": heads, "drifts": list(self.drifts)[-10:][::-1],
            "history": list(self.acc_history)[-200:],
        }


def demo_trader(cfg: Settings, session: Any, key: str, secret: str, symbols_fn: Callable, price_fn: Callable,
                log_path: str, max_order_usd: float, max_per_day: int) -> Trader:
    """A Trader that can ONLY reach Binance's demo servers."""
    demo_cfg = dataclasses.replace(
        cfg, trading_enabled=True, trading_mode="testnet", app_password=cfg.app_password or "demo",
        max_order_usd=max_order_usd, max_orders_per_day=max_per_day, max_leverage=cfg.bot_max_leverage,
        trade_symbols=[], trade_log=log_path,
        binance_api_key=key, binance_api_secret=secret, binance_futures_api_key=key, binance_futures_api_secret=secret,
        spot_trade_rest_live=cfg.spot_trade_rest_test, futures_trade_rest_live=cfg.futures_trade_rest_test,
    )
    t = Trader(session, demo_cfg, symbols_fn, price_fn)
    for acc in t.accounts.values():
        assert acc.base in (cfg.spot_trade_rest_test, cfg.futures_trade_rest_test), "demo trader must use demo servers"
    return t


class Runner:
    """One account's trading: its own key, settings, open trades and history."""

    def __init__(self, bot: "Bot", rid: str, key: str, secret: str) -> None:
        cfg = bot.cfg
        self.bot, self.cfg, self.rid = bot, cfg, rid
        self.market = bot.market
        self.has_keys = bool(key and secret)
        self.trader = demo_trader(cfg, bot.session, key, secret, bot.symbols_fn, bot.price_fn,
                                  str(bot.dir / f"orders-{rid}.jsonl"), cfg.bot_max_order_usd, cfg.bot_max_orders_per_day)
        self.path = bot.dir / f"runner-{rid}.json"
        self.settings = BotSettings(symbols=list(cfg.bot_symbols), order_usd=cfg.bot_order_usd, confidence=cfg.bot_confidence,
                                    tp_bps=cfg.bot_tp_bps, sl_bps=cfg.bot_sl_bps, max_hold_sec=cfg.bot_max_hold_sec,
                                    max_open=cfg.bot_max_open, leverage=cfg.bot_leverage)
        self.running = False
        self.paused_until = 0.0
        self.pause_reason = ""
        self.open: dict[str, Position] = {}
        self.trades: deque[dict] = deque(maxlen=300)
        self.errors: deque[dict] = deque(maxlen=30)
        self.cooldown: dict[str, float] = {}
        self.lev_set: set[str] = set()
        self.pending: dict[str, dict] = {}  # maker entry orders waiting to fill
        self.diag: dict[str, str] = {}  # per coin: why it did / didn't trade just now
        self.loss_streak = 0
        self._load()
        self.settings.clean(cfg.bot_max_order_usd, cfg.bot_max_leverage)

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            d = json.loads(self.path.read_text())
            for k, v in (d.get("settings") or {}).items():
                if hasattr(self.settings, k):
                    setattr(self.settings, k, v)
            self.running = bool(d.get("running")) and self.has_keys
            self.trades.extend(d.get("trades", []))
            for sym, pd in (d.get("open") or {}).items():
                self.open[sym] = Position(**pd)
            self.pending.update(d.get("pending") or {})
        except Exception as e:
            log.warning("bot runner %s: could not load (%s)", self.rid[:6], e)

    def save(self) -> None:
        d = {"settings": dataclasses.asdict(self.settings), "running": self.running, "trades": list(self.trades),
             "open": {k: dataclasses.asdict(v) for k, v in self.open.items()}, "pending": self.pending}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(d))
        tmp.replace(self.path)

    # ---------- control ----------
    def start(self) -> None:
        if not self.has_keys:
            raise TradeError("Connect a Binance DEMO API key first.")
        self.running = True
        self.paused_until = 0.0
        self.loss_streak = 0
        self.save()

    def stop(self) -> None:
        self.running = False
        self.save()

    def update_settings(self, d: dict) -> None:
        for k in ("order_usd", "confidence", "tp_bps", "sl_bps", "max_hold_sec", "max_open", "leverage"):
            if k in d and d[k] is not None:
                setattr(self.settings, k, d[k])
        if isinstance(d.get("strategy"), str) and (d["strategy"] in ("ai", "best") or d["strategy"] in self.bot.arena.by_key):
            self.settings.strategy = d["strategy"]
        if isinstance(d.get("markets"), list):
            avail = self.bot.available_markets()
            self.settings.markets = [m for m in ("futures", "spot") if m in d["markets"] and m in avail]
        if isinstance(d.get("symbols"), list):
            tracked = set(self.bot.flows())
            self.settings.symbols = [s for s in (x.upper() for x in d["symbols"]) if s in tracked]
        self.settings.clean(self.cfg.bot_max_order_usd, self.cfg.bot_max_leverage)
        self.lev_set.clear()
        self.save()

    # ---------- markets ----------
    # One account can trade futures and spot at the same time. Trades are keyed "BTCUSDT" (futures)
    # or "BTCUSDT@spot" so the same coin can be open in both.
    def _k(self, sym: str, m: str) -> str:
        return sym if m == "futures" else f"{sym}@{m}"

    @staticmethod
    def _split(k: str) -> tuple[str, str]:
        if "@" in k:
            sym, m = k.split("@", 1)
            return sym, m
        return k, "futures"

    def _flows(self, m: str) -> dict:
        return self.bot.market_flows(m)

    def _markets(self) -> list[str]:
        avail = self.bot.available_markets()
        if not self.settings.markets:  # not chosen yet: trade every market this server has (futures + spot)
            return [m for m in ("futures", "spot") if m in avail] or [self.bot.market]
        ms = [m for m in self.settings.markets if m in avail]
        return ms or [self.bot.market]

    # ---------- trading ----------
    async def step(self, now: float) -> None:
        for k in list(self.pending):
            await self._check_pending(k, now)
        for k in list(self.open):
            await self._manage(k, now)
        keys = [self._k(sym, m) for sym in self.settings.symbols for m in self._markets()]
        if not self.running:
            self.diag = {k: "Bot is stopped - press Start bot" for k in keys}
        elif now < self.paused_until:
            self.diag = {k: self.pause_reason for k in keys}
        elif self.settings.strategy == "ai":
            for sym in self.settings.symbols:
                await self._maybe_open(sym, now)
        else:
            f = self.follows()
            for k in keys:
                if k not in self.open and k not in self.pending:
                    self.diag[k] = (f"Waiting for {self.bot.arena.by_key[f].name} to take a trade on this coin" if f
                                    else "Copy-best mode: no bot has 30+ trades with a result clearly above zero yet")

    def follows(self) -> str:
        """The arena strategy this runner copies ("" = its own AI logic)."""
        s = self.settings.strategy
        if s == "best":
            return self.bot.arena.best(min_trades=30) or ""  # copy-best keeps its own, stricter 30-trade rule
        return "" if s == "ai" else s

    def _gate(self, k: str, side: str, m: str, now: float) -> str | None:
        """Why this coin+market can't open now (None = it can)."""
        sym = self._split(k)[0]
        if k in self.open:
            return "In a trade"
        if k in self.pending:
            return "Limit order waiting to fill"
        if len(self.open) + len(self.pending) >= self.settings.max_open:
            return f"Max open trades reached ({self.settings.max_open})"
        if now < self.cooldown.get(k, 0):
            return f"Resting {int(self.cooldown[k] - now)}s after the last trade / problem"
        if side == "SHORT" and m == "spot":
            return "Signal is SHORT - spot can only buy, so only futures takes it"
        if sym not in self._flows(m):
            return f"{sym} is not tracked on {m}"
        return None

    async def copy(self, p: Any, now: float) -> None:
        """Copy a trade that an arena bot just took (same side, same exits), on this account's demo key."""
        if not self.running or now < self.paused_until or p.symbol not in self.settings.symbols:
            return
        name = self.bot.arena.by_key[p.strategy].name
        if p.decision != "Pass":
            for m in self._markets():
                self.diag[self._k(p.symbol, m)] = f"{name} · paper only · {p.decision or 'unverified entry'}"
            return
        for m in self._markets():
            k = self._k(p.symbol, m)
            why = self._gate(k, p.side, m, now)
            if why:
                self.diag[k] = why
                continue
            self.diag[k] = f"Copying {p.side} from {name}"
            await self._open(p.symbol, p.side, now, 0.5 + p.strength / 2, list(p.x), [f"{name}: {p.reason}"],
                             p.tp_bps, p.sl_bps, p.hold_sec, p.strategy, self.settings.order_usd * p.size, p.trail, p.tier, m)

    async def _maybe_open(self, sym: str, now: float) -> None:
        brain = self.bot.brain
        keys = [(self._k(sym, m), m) for m in self._markets()]
        ok, why = brain.ready()
        sig = brain.signals.get(sym)
        x = brain.features.get(sym)
        if not ok:
            for k, _ in keys:
                self.diag[k] = why
            return
        if not sig or x is None or not 0 <= now * 1000 - sig["time"] <= 5000:
            for k, _ in keys:
                self.diag[k] = "No fresh live data for this coin"
            return
        d = brain.decide(sym, self.settings.confidence)
        if d is None:
            bl = "LONG" if sig["ev_long"] >= sig["ev_short"] else "SHORT"
            p = sig["p_long"] if bl == "LONG" else sig["p_short"]
            ev = sig["ev_long"] if bl == "LONG" else sig["ev_short"]
            msg = (f"Best is {bl}: {p * 100:.0f}% chance (needs {self.settings.confidence * 100:.0f}%), "
                   f"expected {ev:+.1f}bps after fees (needs +{self.cfg.bot_min_ev_bps:g})")
            check = sig.get("checks", {}).get(bl)
            if check and check != "Pass":
                msg = f"Waiting · {check}. " + msg
            for k, _ in keys:
                if k not in self.open and k not in self.pending:
                    self.diag[k] = msg
            return
        side, p, ev, tp, sl = d
        b = tp / sl if sl else 1.0
        kelly = max(0.0, p - (1 - p) / b)
        usd = self.settings.order_usd * max(0.25, min(1.0, kelly / 0.25))
        for k, m in keys:
            why = self._gate(k, side, m, now)
            if why:
                self.diag[k] = why
                continue
            self.diag[k] = f"Opening {side}: {p * 100:.0f}% chance, {ev:+.1f}bps expected"
            await self._open(sym, side, now, p, list(x), [f"expects {ev:+.0f}bps after fees"] + sig["reasons"],
                             tp, sl, self.settings.max_hold_sec, "ai", usd, market=m)

    async def _open(self, sym: str, side: str, now: float, p: float, x: list[float], reasons: list[str],
                    tp: float = 0.0, sl: float = 0.0, hold: int = 0, strategy: str = "ai", usd: float = 0.0,
                    trail: bool = False, tier: str = "", market: str = "") -> None:
        m = market or self.bot.market
        k = self._k(sym, m)
        f = self._flows(m).get(sym)
        if f is None or k in self.pending:
            return
        usd = round(usd or self.settings.order_usd, 2)
        info = self.trader.symbols_fn(m).get(sym)
        mn = (info.min_notional if info else 0.0) or 0.0
        if mn and usd < mn * 1.03:
            # Binance refuses orders below its minimum value (e.g. $100 for BTC futures): size up if allowed
            if self.settings.order_usd >= mn * 1.03:
                usd = round(mn * 1.03, 2)
            else:
                self.diag[k] = f"Your size ${self.settings.order_usd:g} is below Binance's minimum ${mn:g} for {sym} {m} - raise 'Size per trade'"
                self._error(sym, self.diag[k])
                self.cooldown[k] = now + 600
                return
        maker = self.cfg.bot_entry == "maker"
        book = f.book or {}
        limit = float(book.get("bid" if side == "LONG" else "ask") or 0)
        try:
            if m == "futures" and sym not in self.lev_set:
                await self.trader.set_leverage(sym, self.settings.leverage)
                self.lev_set.add(sym)
            req = {"market": m, "symbol": sym, "side": "BUY" if side == "LONG" else "SELL", "usd": usd}
            if maker and limit > 0:
                req.update({"type": "LIMIT", "price": limit, "post_only": True, "at_touch": True})
            else:
                req["type"] = "MARKET"
            res = await self.trader.place(req)
        except Exception as e:
            self._error(sym, f"open {side} ({m}): {e}")
            self.cooldown[k] = now + 300
            return
        order = res.get("order") or {}
        if req["type"] == "LIMIT":
            # wait for the maker order to fill (checked every step, cancelled after BOT_MAKER_WAIT_SEC)
            self.pending[k] = {"id": order.get("orderId"), "side": side, "placed": now, "p": p, "x": x, "reasons": reasons,
                               "tp": tp, "sl": sl, "hold": hold, "strategy": strategy, "usd": usd,
                               "limit": float((res.get("sent") or {}).get("price") or limit),  # the price actually sent
                               "trail": trail, "tier": tier, "market": m}
            return
        self._record_open(k, side, now, order, res.get("sent") or {}, f.last_price, p, x, reasons, tp, sl, hold, strategy, usd, False,
                          trail, tier)

    async def _check_pending(self, k: str, now: float) -> None:
        pd = self.pending.get(k)
        if not pd:
            return
        sym, m = self._split(k)
        try:
            o = await self.trader.get_order(m, sym, pd["id"])
            status = o.get("status")
            too_old = now - pd["placed"] >= self.cfg.bot_maker_wait_sec or not self.running
            if too_old and status in ("NEW", "PARTIALLY_FILLED"):
                await self.trader.cancel(m, sym, pd["id"])
                o = await self.trader.get_order(m, sym, pd["id"])
                status = "DONE"
        except Exception as e:
            self._error(sym, f"maker order check ({m}): {e}")
            if now - pd["placed"] > 120:
                self.pending.pop(k, None)
            return
        if status in ("NEW", "PARTIALLY_FILLED"):
            return  # still waiting
        self.pending.pop(k, None)
        if float(o.get("executedQty") or 0) <= 0:
            self.cooldown[k] = now + 30  # not filled (price moved away) - no trade, no fee
            return
        f = self._flows(m).get(sym)
        self._record_open(k, pd["side"], now, o, {}, f.last_price if f else pd["limit"], pd["p"], pd["x"], pd["reasons"],
                          pd["tp"], pd["sl"], pd["hold"], pd["strategy"], pd["usd"], True, pd.get("trail", False), pd.get("tier", ""))

    def _record_open(self, k: str, side: str, now: float, order: dict, sent: dict, last: float, p: float, x: list[float],
                     reasons: list[str], tp: float, sl: float, hold: int, strategy: str, usd: float, maker: bool,
                     trail: bool = False, tier: str = "") -> None:
        sym, m = self._split(k)
        qty = float(order.get("executedQty") or 0) or float(sent.get("quantity") or 0)
        if m == "spot":  # fee is taken from the coin we bought
            base = sym.removesuffix("USDT")
            fee = sum(float(fl.get("commission") or 0) for fl in order.get("fills", []) if fl.get("commissionAsset") == base)
            qty = max(qty - fee, 0.0)
            if not order.get("fills"):
                qty *= 0.999  # fills unknown (maker order): leave room for the 0.1% fee taken in the coin
        avg = (float(order.get("avgPrice") or 0) or (float(order.get("cummulativeQuoteQty") or 0) / qty if qty else 0)
               or float(order.get("price") or 0) or last)
        if last > 0 and avg > 0 and abs(avg / last - 1) > 0.05:
            avg = last  # a fill price far from the market is a data error - don't trust it
        filled_usd = qty * avg if qty and avg else usd
        self.open[k] = Position(sym, side, qty, avg, round(filled_usd, 2), now, p, x, reasons,
                                tp_bps=tp, sl_bps=sl, hold_sec=hold, strategy=strategy, maker=maker, trail=trail, tier=tier, market=m)
        log.info("bot[%s] OPEN %s %s %s qty=%s @ %s (%s)", self.rid[:6], side, sym, m, qty, avg, strategy)
        self.save()

    async def _manage(self, k: str, now: float) -> None:
        pos = self.open[k]
        f = self._flows(pos.market or self._split(k)[1]).get(pos.symbol)
        px = f.last_price if f else 0.0
        if px <= 0:
            return
        d = 1 if pos.side == "LONG" else -1
        move = (px / pos.entry - 1) * 1e4 * d if pos.entry else 0.0
        reason = None
        tp = pos.tp_bps or self.settings.tp_bps
        sl = pos.sl_bps or self.settings.sl_bps
        hold = pos.hold_sec or self.settings.max_hold_sec
        pos.best = max(pos.best, move)
        from .arena import trailing_stop
        stop = trailing_stop(pos.best, sl, pos.trail, self.cfg.bot_maker_fee_bps + self.cfg.bot_fee_bps)
        if move >= tp:
            reason = "Take profit"
        elif move <= stop:
            reason = "Stop loss" if stop <= -sl else "Locked profit" if stop > 0 else "Break-even stop"
        elif now - pos.opened >= hold:
            reason = "Time limit"
        elif not self.running and self.cfg.bot_close_on_stop:
            reason = "Bot stopped"
        if reason:
            await self.close(k, reason, px, now)

    async def close(self, k: str, reason: str, px: float | None = None, now: float | None = None) -> dict | None:
        pos = self.open.get(k)
        if not pos:
            return None
        sym = pos.symbol
        m = pos.market or self._split(k)[1]
        now = now or time.time()
        f = self._flows(m).get(sym)
        px = px or (f.last_price if f else pos.entry)
        info = self.trader.symbols_fn(m).get(sym)
        step = (info.market_step or info.step_size) if info else 0
        qty = float(floor_step(pos.qty, step)) if step else pos.qty
        if qty <= 0:
            self._error(sym, f"close ({m}): amount {pos.qty} is below Binance's smallest step - left as dust in the account")
        try:
            if qty > 0:
                res = await self.trader.place({"market": m, "symbol": sym, "type": "MARKET",
                                               "side": "SELL" if pos.side == "LONG" else "BUY", "qty": qty,
                                               "reduce_only": m == "futures"})
                fill = _avg_fill((res or {}).get("order") or {}, px)
                if fill:
                    px = fill  # the price Binance really filled, not the last price on screen
        except TradeError as e:
            msg = str(e)
            if not ("ReduceOnly" in msg or "-2022" in msg or "position" in msg.lower() or "insufficient balance" in msg.lower()):
                self._error(sym, f"close ({m}): {msg}")
                if now - pos.opened < (pos.hold_sec or self.settings.max_hold_sec) * 3:
                    return None  # try again next second
        except Exception as e:
            self._error(sym, f"close ({m}): {e}")
            return None
        del self.open[k]
        d = 1 if pos.side == "LONG" else -1
        move = (px / pos.entry - 1) * 1e4 * d if pos.entry else 0.0
        fees = (self.cfg.bot_maker_fee_bps if pos.maker else self.cfg.bot_fee_bps) + self.cfg.bot_fee_bps
        pnl = pos.usd * (move - fees) / 1e4
        win = pnl > 0
        lesson = self.bot.brain.learn_from_trade(pos, px) if len(pos.x) == NF else "Learned by the bot you copy."
        if move > 0 and not win:
            lesson = "Direction was right, but the move was too small to beat the fees - it needs bigger moves."
        self.loss_streak = 0 if win else self.loss_streak + 1
        self.cooldown[k] = now + (60 if win else 180)
        if self.loss_streak >= self.cfg.bot_pause_after_losses:
            self.paused_until = now + 1800
            self.pause_reason = f"{self.loss_streak} losses in a row - pausing trades for 30 minutes and learning"
            self.loss_streak = 0
        t = {
            "symbol": sym, "market": m, "side": pos.side, "entry": pos.entry, "exit": px, "usd": pos.usd, "qty": pos.qty,
            "opened": int(pos.opened * 1000), "closed": int(now * 1000), "p": round(pos.p, 3), "reason": reason,
            "strategy": pos.strategy, "tier": pos.tier,
            "move_bps": round(move, 1), "pnl": round(pnl, 2), "win": win, "why": pos.reasons, "lesson": lesson,
        }
        self.trades.append(t)
        log.info("bot[%s] CLOSE %s %s %s %s pnl=%.2f", self.rid[:6], pos.side, sym, m, reason, pnl)
        self.save()
        return t

    def _error(self, sym: str, msg: str) -> None:
        log.warning("bot[%s] %s: %s", self.rid[:6], sym, msg)
        self.errors.append({"time": int(time.time() * 1000), "symbol": sym, "error": msg})

    def view(self) -> dict:
        brain = self.bot.brain
        ok, why = brain.ready()
        now = time.time()
        closed = list(self.trades)
        today = [t for t in closed if t["closed"] / 1000 >= now - 86400]
        open_list = []
        for key, p in self.open.items():
            f = self._flows(p.market or self._split(key)[1]).get(p.symbol)
            px = f.last_price if f else p.entry
            d = 1 if p.side == "LONG" else -1
            mv = (px / p.entry - 1) * 1e4 * d if p.entry else 0.0
            open_list.append({**{k: v for k, v in dataclasses.asdict(p).items() if k != "x"}, "price": px,
                              "move_bps": round(mv, 1), "pnl": round(p.usd * (mv - (self.cfg.bot_maker_fee_bps if p.maker else self.cfg.bot_fee_bps) - self.cfg.bot_fee_bps) / 1e4, 2),
                              "opened": int(p.opened * 1000), "key": key, "market": p.market or self._split(key)[1]})
        state = ("no_keys" if not self.has_keys else "stopped" if not self.running
                 else "paused" if now < self.paused_until else "learning" if not ok else "trading")
        return {
            "market": self.market, "markets": self._markets(), "available_markets": self.bot.available_markets(),
            "mode": "demo", "state": state, "running": self.running,
            "has_keys": self.has_keys, "ready": ok, "why_not_ready": why,
            "pause_reason": self.pause_reason if now < self.paused_until else "",
            "settings": dataclasses.asdict(self.settings),
            "following": self.follows(),
            "limits": {"max_order_usd": self.cfg.bot_max_order_usd, "max_leverage": self.cfg.bot_max_leverage,
                       "horizon_sec": self.cfg.bot_horizon_sec, "min_samples": self.cfg.bot_min_samples},
            "model": brain.view(),
            "signals": {s: brain.signals[s] for s in self.settings.symbols if s in brain.signals},
            "open": open_list,
            "pending": [{"symbol": self._split(k)[0], "market": self._split(k)[1], "side": v["side"], "limit": v["limit"], "usd": v["usd"],
                         "placed": int(v["placed"] * 1000)} for k, v in self.pending.items()],
            "entry": self.cfg.bot_entry,
            "diag": {k: v for k, v in self.diag.items()
                     if self._split(k)[0] in self.settings.symbols and self._split(k)[1] in self._markets()},
            "trades": closed[-100:][::-1],
            "stats": {
                "trades": len(closed), "wins": sum(1 for t in closed if t["win"]),
                "pnl": round(sum(t["pnl"] for t in closed), 2),
                "today_trades": len(today), "today_pnl": round(sum(t["pnl"] for t in today), 2),
            },
            "errors": list(self.errors)[-10:][::-1],
        }


class Bot:
    """Shared brain + one Runner per account ('owner' = keys from the server's .env)."""

    def __init__(
        self,
        cfg: Settings,
        session: Any,
        market: str,
        flows: Callable[[], dict[str, SymbolFlow]],
        book: Callable[[str], tuple[list, list] | None],
        ensure_book: Callable[[str], None],
        positions: Callable[[str], dict | None],
        symbols_fn: Callable[[str], dict],
        price_fn: Callable[[str, str], float],
        walls: Callable[[str], dict | None] | None = None,
        whale_thr: Callable[[SymbolFlow], float] | None = None,
        wall_thr: Callable[[SymbolFlow], float] | None = None,
        market_flows: Callable[[str], dict[str, SymbolFlow]] | None = None,
        markets: Callable[[], list[str]] | None = None,
    ) -> None:
        self.cfg, self.session, self.market = cfg, session, market
        # prices for each market the accounts trade on (signals always come from the main market's data)
        self.market_flows = market_flows or (lambda m: flows() if m == market else {})
        self.available_markets = markets or (lambda: [market])
        self.flows, self.book, self.ensure_book, self.positions = flows, book, ensure_book, positions
        self.symbols_fn, self.price_fn = symbols_fn, price_fn
        self.dir = Path(cfg.bot_data_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        from .tradedb import TradeDB
        self.db = TradeDB(getattr(cfg, "database_url", ""), self.dir.parent / "flowradar.db")
        if self.db.remote:  # outside database: bring back the learned state when the local disk was wiped
            for name in ("brain.json", "arena.json"):
                if not (self.dir / name).exists():
                    v = self.db.get(name)
                    if v:
                        (self.dir / name).write_text(v)
        self.brain = Brain(cfg, self.dir / "brain.json")
        from .arena import Arena  # local import: arena builds on this module
        self.arena = Arena(self.dir / "arena.json", self.brain, flows, walls or (lambda s: None),
                           whale_thr or (lambda f: 100_000.0), wall_thr or (lambda f: 500_000.0), fee_bps=cfg.bot_fee_bps,
                           maker=cfg.bot_entry == "maker", maker_fee_bps=cfg.bot_maker_fee_bps, maker_wait=cfg.bot_maker_wait_sec,
                           master_confirm=cfg.master_min_confirm, db=self.db)
        self.runners: dict[str, Runner] = {}
        key, secret = cfg.bot_api_key, cfg.bot_api_secret
        if not key and cfg.trading_mode != "live":  # in demo mode the normal (demo) keys can be reused
            key = (cfg.binance_futures_api_key or cfg.binance_api_key) if market == "futures" else cfg.binance_api_key
            secret = (cfg.binance_futures_api_secret or cfg.binance_api_secret) if market == "futures" else cfg.binance_api_secret
        self.runners["owner"] = Runner(self, "owner", key, secret)
        self._lock = asyncio.Lock()

    @property
    def owner(self) -> Runner:
        return self.runners["owner"]

    def add_runner(self, rid: str, key: str, secret: str) -> Runner:
        r = self.runners.get(rid)
        if r is None:
            r = self.runners[rid] = Runner(self, rid, key, secret)
        return r

    async def remove_runner(self, rid: str) -> None:
        r = self.runners.pop(rid, None)
        if r is None:
            return
        async with self._lock:
            for sym in list(r.open):
                await r.close(sym, "Account disconnected")
        try:
            r.path.unlink(missing_ok=True)
        except OSError:
            pass

    def all_symbols(self) -> list[str]:
        flows = self.flows()
        syms = list(dict.fromkeys(list(self.cfg.bot_symbols) + [s for r in self.runners.values() for s in r.settings.symbols]))
        return [s for s in syms if s in flows]

    def save(self) -> None:
        self.brain.save()
        self.arena.save()
        self.arena.flush_db()
        if self.db.remote:
            for name in ("brain.json", "arena.json"):
                p = self.dir / name
                if p.exists():
                    try:
                        self.db.put(name, p.read_text())
                    except Exception as e:
                        log.warning("could not back up %s to the database (%s)", name, e)
        for r in self.runners.values():
            r.save()

    async def run(self) -> None:
        last_save = last_flush = time.time()
        while True:
            await asyncio.sleep(1.0)
            try:
                await self.step()
                if time.time() - last_flush > 10 and self.arena.db_queue:  # closed trades reach the database within ~10 s
                    await asyncio.get_running_loop().run_in_executor(None, self.arena.flush_db)
                    last_flush = time.time()
                if time.time() - last_save > 60:
                    await asyncio.get_running_loop().run_in_executor(None, self.save)
                    last_save = time.time()
            except asyncio.CancelledError:
                self.save()
                raise
            except Exception:
                log.exception("bot step failed")

    async def step(self, now: float | None = None) -> None:
        now = now or time.time()
        syms = self.all_symbols()
        for s in syms:
            self.ensure_book(s)
        self.brain.step(now, syms, self.flows(), self.book, self.positions)
        taken = self.arena.step(now, syms)
        async with self._lock:
            for r in list(self.runners.values()):
                await r.step(now)
                follow = r.follows()
                for p in taken:
                    if follow and p.strategy == follow:
                        await r.copy(p, now)
