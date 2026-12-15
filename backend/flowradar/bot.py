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
]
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
    return [imb20, near, far, wall, _ratio(b10, s10), _ratio(b60, s60), _ratio(b300, s300),
            ret(10), ret(60), ret(300), activity, _ratio(wb, ws), spread, oi5, top_long]


# ---------------------------------------------------------------- model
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
    confidence: float = 0.62
    tp_bps: float = 40.0
    sl_bps: float = 25.0
    max_hold_sec: int = 600
    max_open: int = 3
    leverage: int = 2
    strategy: str = "ai"  # ai | a Bot Arena strategy key | best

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


@dataclass
class Sample:
    t: float
    price: float
    x: list[float]
    p: float


class Brain:
    """The shared learning part: one model that learns from the market and from every account's trades."""

    def __init__(self, cfg: Settings, path: Path) -> None:
        self.cfg = cfg
        self.path = path
        self.model = OnlineModel()
        self.samples: dict[str, deque[Sample]] = {}
        self.recent: deque[int] = deque(maxlen=1000)  # 1 = prediction was right
        self.recent_conf: deque[int] = deque(maxlen=300)  # only confident predictions
        self.acc_history: deque[list] = deque(maxlen=500)  # [time, accuracy, confident accuracy, samples]
        self.signals: dict[str, dict] = {}
        self.features: dict[str, list[float]] = {}
        self.learned_trades = 0
        self.confidence = cfg.bot_confidence
        if path.exists():
            try:
                d = json.loads(path.read_text())
                self.model = OnlineModel.from_dict(d.get("model", {}))
                self.recent.extend(d.get("recent", []))
                self.recent_conf.extend(d.get("recent_conf", []))
                self.acc_history.extend(d.get("acc_history", []))
                self.learned_trades = int(d.get("learned_trades", 0))
            except Exception as e:
                log.warning("bot: could not load brain (%s) - starting fresh", e)

    def save(self) -> None:
        d = {"model": self.model.to_dict(), "recent": list(self.recent), "recent_conf": list(self.recent_conf),
             "acc_history": list(self.acc_history), "learned_trades": self.learned_trades}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(d))
        tmp.replace(self.path)

    def reset(self) -> None:
        self.model = OnlineModel()
        self.recent.clear()
        self.recent_conf.clear()
        self.acc_history.clear()
        self.samples.clear()
        self.learned_trades = 0
        self.save()

    def accuracy(self, confident: bool = False) -> float | None:
        d = self.recent_conf if confident else self.recent
        return round(sum(d) / len(d), 4) if d else None

    def reasons(self, x: list[float], p: float, k: int = 3) -> list[str]:
        c = self.model.contributions(x)
        up = p >= 0.5
        idx = sorted(range(NF), key=lambda i: -c[i] if up else c[i])[:k]
        return [f"{FEATURES[i][1]} {'↑' if c[i] > 0 else '↓'}" for i in idx if abs(c[i]) > 0.02]

    def ready(self) -> tuple[bool, str]:
        if self.model.count < self.cfg.bot_min_samples:
            return False, f"Learning first: {self.model.count}/{self.cfg.bot_min_samples} market samples"
        acc = self.accuracy(True)
        if acc is not None and len(self.recent_conf) >= 50 and acc < 0.5:
            return False, f"Confident predictions are only {acc * 100:.0f}% right - learning more before trading"
        return True, ""

    def step(self, now: float, syms: list[str], flows: dict[str, SymbolFlow],
             book: Callable[[str], Any], positions: Callable[[str], Any]) -> None:
        horizon = self.cfg.bot_horizon_sec
        for sym in syms:
            f = flows.get(sym)
            if f is None:
                continue
            x = build_features(f, book(sym), positions(sym), int(now))
            q = self.samples.setdefault(sym, deque(maxlen=2000))
            while q and now - q[0].t >= horizon:  # learn from samples whose future is now known
                s = q.popleft()
                if f.last_price <= 0 or s.price <= 0:
                    continue
                move = (f.last_price / s.price - 1) * 1e4
                if abs(move) < self.cfg.bot_min_move_bps:
                    continue
                y = 1 if move > 0 else 0
                right = int((s.p >= 0.5) == bool(y))
                self.recent.append(right)
                if abs(s.p - 0.5) >= self.confidence - 0.5:
                    self.recent_conf.append(right)
                self.model.learn(s.x, y)
            if x is None:
                continue
            self.model.observe(x)
            p = self.model.predict(x)
            if not q or now - q[-1].t >= self.cfg.bot_sample_sec:
                q.append(Sample(now, f.last_price, x, p))
            self.features[sym] = x
            self.signals[sym] = {"p": round(p, 4), "price": f.last_price, "reasons": self.reasons(x, p), "time": int(now * 1000)}
        if int(now) % 300 == 0 and self.recent and (not self.acc_history or now * 1000 - self.acc_history[-1][0] > 200_000):
            self.acc_history.append([int(now * 1000), self.accuracy(), self.accuracy(True), self.model.count])

    def learn_from_trade(self, pos: Position, exit_px: float) -> str:
        """Learn the trade again; a wrong-direction trade counts extra (learn from mistakes)."""
        went_up = exit_px > pos.entry
        right = (pos.side == "LONG") == went_up
        before = list(self.model.w)
        contrib = self.model.contributions(pos.x)
        self.model.learn(pos.x, int(went_up), weight=1.0 if right else self.cfg.bot_mistake_weight)
        self.learned_trades += 1
        if right:
            return "Worked - the signals that led here were reinforced."
        d = 1 if pos.side == "LONG" else -1
        worst = sorted(range(NF), key=lambda i: -contrib[i] * d)[:2]
        parts = [f"{FEATURES[i][1]} ({before[i]:+.2f} → {self.model.w[i]:+.2f})" for i in worst if contrib[i] * d > 0]
        return "Mistake - now trusting less: " + "; ".join(parts) if parts else "Mistake - learned from it."

    def view(self) -> dict:
        return {
            "samples": self.model.count, "learned_trades": self.learned_trades,
            "accuracy": self.accuracy(), "accuracy_n": len(self.recent),
            "confident_accuracy": self.accuracy(True), "confident_n": len(self.recent_conf),
            "weights": [{"key": k, "label": lbl, "w": round(w, 4)} for (k, lbl), w in zip(FEATURES, self.model.w)],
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
        except Exception as e:
            log.warning("bot runner %s: could not load (%s)", self.rid[:6], e)

    def save(self) -> None:
        d = {"settings": dataclasses.asdict(self.settings), "running": self.running, "trades": list(self.trades),
             "open": {k: dataclasses.asdict(v) for k, v in self.open.items()}}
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
        if isinstance(d.get("symbols"), list):
            tracked = set(self.bot.flows())
            self.settings.symbols = [s for s in (x.upper() for x in d["symbols"]) if s in tracked]
        self.settings.clean(self.cfg.bot_max_order_usd, self.cfg.bot_max_leverage)
        self.lev_set.clear()
        self.save()

    # ---------- trading ----------
    async def step(self, now: float) -> None:
        for sym in list(self.open):
            await self._manage(sym, now)
        if self.running and now >= self.paused_until and self.settings.strategy == "ai":
            for sym in self.settings.symbols:
                await self._maybe_open(sym, now)

    def follows(self) -> str:
        """The arena strategy this runner copies ("" = its own AI logic)."""
        s = self.settings.strategy
        if s == "best":
            return self.bot.arena.best() or ""
        return "" if s == "ai" else s

    async def copy(self, p: Any, now: float) -> None:
        """Copy a trade that an arena bot just took (same side, same exits), on this account's demo key."""
        if not self.running or now < self.paused_until or p.symbol not in self.settings.symbols:
            return
        if p.symbol in self.open or len(self.open) >= self.settings.max_open or now < self.cooldown.get(p.symbol, 0):
            return
        if p.side == "SHORT" and self.market == "spot":
            return
        await self._open(p.symbol, p.side, now, 0.5 + p.strength / 2, list(p.x), [f"{self.bot.arena.by_key[p.strategy].name}: {p.reason}"],
                         p.tp_bps, p.sl_bps, p.hold_sec, p.strategy)

    async def _maybe_open(self, sym: str, now: float) -> None:
        brain = self.bot.brain
        if sym in self.open or len(self.open) >= self.settings.max_open or now < self.cooldown.get(sym, 0):
            return
        ok, _ = brain.ready()
        sig = brain.signals.get(sym)
        x = brain.features.get(sym)
        if not ok or not sig or x is None or now * 1000 - sig["time"] > 5000:
            return
        p, conf = sig["p"], self.settings.confidence
        side = "LONG" if p >= conf else "SHORT" if p <= 1 - conf else None
        if side is None or (side == "SHORT" and self.market == "spot"):
            return
        await self._open(sym, side, now, p, list(x), sig["reasons"])

    async def _open(self, sym: str, side: str, now: float, p: float, x: list[float], reasons: list[str],
                    tp: float = 0.0, sl: float = 0.0, hold: int = 0, strategy: str = "ai") -> None:
        f = self.bot.flows().get(sym)
        if f is None:
            return
        try:
            if self.market == "futures" and sym not in self.lev_set:
                await self.trader.set_leverage(sym, self.settings.leverage)
                self.lev_set.add(sym)
            res = await self.trader.place({"market": self.market, "symbol": sym, "type": "MARKET",
                                           "side": "BUY" if side == "LONG" else "SELL", "usd": self.settings.order_usd})
        except Exception as e:
            self._error(sym, f"open {side}: {e}")
            self.cooldown[sym] = now + 300
            return
        order = res.get("order") or {}
        sent = res.get("sent") or {}
        qty = float(order.get("executedQty") or 0) or float(sent.get("quantity") or 0)
        if self.market == "spot":  # fee is taken from the coin we bought
            base = sym.removesuffix("USDT")
            fee = sum(float(fl.get("commission") or 0) for fl in order.get("fills", []) if fl.get("commissionAsset") == base)
            qty = max(qty - fee, 0.0)
        avg = float(order.get("avgPrice") or 0) or (float(order.get("cummulativeQuoteQty") or 0) / qty if qty else 0) or f.last_price
        self.open[sym] = Position(sym, side, qty, avg, self.settings.order_usd, now, p, x, reasons,
                                  tp_bps=tp, sl_bps=sl, hold_sec=hold, strategy=strategy)
        log.info("bot[%s] OPEN %s %s qty=%s @ %s (%s)", self.rid[:6], side, sym, qty, avg, strategy)
        self.save()

    async def _manage(self, sym: str, now: float) -> None:
        pos = self.open[sym]
        f = self.bot.flows().get(sym)
        px = f.last_price if f else 0.0
        if px <= 0:
            return
        d = 1 if pos.side == "LONG" else -1
        move = (px / pos.entry - 1) * 1e4 * d if pos.entry else 0.0
        reason = None
        tp = pos.tp_bps or self.settings.tp_bps
        sl = pos.sl_bps or self.settings.sl_bps
        hold = pos.hold_sec or self.settings.max_hold_sec
        if move >= tp:
            reason = "Take profit"
        elif move <= -sl:
            reason = "Stop loss"
        elif now - pos.opened >= hold:
            reason = "Time limit"
        elif not self.running and self.cfg.bot_close_on_stop:
            reason = "Bot stopped"
        if reason:
            await self.close(sym, reason, px, now)

    async def close(self, sym: str, reason: str, px: float | None = None, now: float | None = None) -> dict | None:
        pos = self.open.get(sym)
        if not pos:
            return None
        now = now or time.time()
        f = self.bot.flows().get(sym)
        px = px or (f.last_price if f else pos.entry)
        info = self.trader.symbols_fn(self.market).get(sym)
        step = (info.market_step or info.step_size) if info else 0
        qty = float(floor_step(pos.qty, step)) if step else pos.qty
        try:
            if qty > 0:
                await self.trader.place({"market": self.market, "symbol": sym, "type": "MARKET",
                                         "side": "SELL" if pos.side == "LONG" else "BUY", "qty": qty,
                                         "reduce_only": self.market == "futures"})
        except TradeError as e:
            msg = str(e)
            if not ("ReduceOnly" in msg or "-2022" in msg or "position" in msg.lower()):
                self._error(sym, f"close: {msg}")
                if now - pos.opened < self.settings.max_hold_sec * 3:
                    return None  # try again next second
        except Exception as e:
            self._error(sym, f"close: {e}")
            return None
        del self.open[sym]
        d = 1 if pos.side == "LONG" else -1
        move = (px / pos.entry - 1) * 1e4 * d if pos.entry else 0.0
        pnl = pos.usd * (move - 2 * self.cfg.bot_fee_bps) / 1e4
        win = pnl > 0
        lesson = self.bot.brain.learn_from_trade(pos, px) if len(pos.x) == NF else "Learned by the bot you copy."
        if move > 0 and not win:
            lesson = "Direction was right, but the move was too small to beat the fees - it needs bigger moves."
        self.loss_streak = 0 if win else self.loss_streak + 1
        self.cooldown[sym] = now + (60 if win else 180)
        if self.loss_streak >= self.cfg.bot_pause_after_losses:
            self.paused_until = now + 1800
            self.pause_reason = f"{self.loss_streak} losses in a row - pausing trades for 30 minutes and learning"
            self.loss_streak = 0
        t = {
            "symbol": sym, "side": pos.side, "entry": pos.entry, "exit": px, "usd": pos.usd, "qty": pos.qty,
            "opened": int(pos.opened * 1000), "closed": int(now * 1000), "p": round(pos.p, 3), "reason": reason,
            "strategy": pos.strategy,
            "move_bps": round(move, 1), "pnl": round(pnl, 2), "win": win, "why": pos.reasons, "lesson": lesson,
        }
        self.trades.append(t)
        log.info("bot[%s] CLOSE %s %s %s pnl=%.2f", self.rid[:6], pos.side, sym, reason, pnl)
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
        for p in self.open.values():
            f = self.bot.flows().get(p.symbol)
            px = f.last_price if f else p.entry
            d = 1 if p.side == "LONG" else -1
            mv = (px / p.entry - 1) * 1e4 * d if p.entry else 0.0
            open_list.append({**{k: v for k, v in dataclasses.asdict(p).items() if k != "x"}, "price": px,
                              "move_bps": round(mv, 1), "pnl": round(p.usd * (mv - 2 * self.cfg.bot_fee_bps) / 1e4, 2),
                              "opened": int(p.opened * 1000)})
        state = ("no_keys" if not self.has_keys else "stopped" if not self.running
                 else "paused" if now < self.paused_until else "learning" if not ok else "trading")
        return {
            "market": self.market, "mode": "demo", "state": state, "running": self.running,
            "has_keys": self.has_keys, "ready": ok, "why_not_ready": why,
            "pause_reason": self.pause_reason if now < self.paused_until else "",
            "settings": dataclasses.asdict(self.settings),
            "following": self.follows(),
            "limits": {"max_order_usd": self.cfg.bot_max_order_usd, "max_leverage": self.cfg.bot_max_leverage,
                       "horizon_sec": self.cfg.bot_horizon_sec, "min_samples": self.cfg.bot_min_samples},
            "model": brain.view(),
            "signals": {s: brain.signals[s] for s in self.settings.symbols if s in brain.signals},
            "open": open_list,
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
    ) -> None:
        self.cfg, self.session, self.market = cfg, session, market
        self.flows, self.book, self.ensure_book, self.positions = flows, book, ensure_book, positions
        self.symbols_fn, self.price_fn = symbols_fn, price_fn
        self.dir = Path(cfg.bot_data_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.brain = Brain(cfg, self.dir / "brain.json")
        from .arena import Arena  # local import: arena builds on this module
        self.arena = Arena(self.dir / "arena.json", self.brain, flows, walls or (lambda s: None),
                           whale_thr or (lambda f: 100_000.0), wall_thr or (lambda f: 500_000.0), fee_bps=cfg.bot_fee_bps)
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
        for r in self.runners.values():
            r.save()

    async def run(self) -> None:
        last_save = time.time()
        while True:
            await asyncio.sleep(1.0)
            try:
                await self.step()
                if time.time() - last_save > 60:
                    self.save()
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
