"""One bot's paper account, bar by bar. Used the same way by the live candle arena, the backtest and the tests.

Rules (see strategies/costs.py): fees on every fill, slippage on market fills, funding on carry, limit orders fill
only when price trades through, stop first when stop and target are both inside one candle, position size from the
risk per trade and the stop distance. A risk guard (risk.RiskGate) also stops new trades for the rest of the UTC day
after a 3% daily loss and pauses new trades for 6 hours after 4 losses in a row."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from .risk import GateLimits, RiskGate
from .strategies.base import Strategy
from .strategies.costs import Costs, exit_in_candle, funding_cost
from .strategies.indicators import atr_series

BAR_MS = {"15m": 900_000, "1h": 3_600_000, "4h": 14_400_000, "1d": 86_400_000}


@dataclass
class Position:
    bot: str
    symbol: str
    leg: str
    side: str
    entry: float
    qty: float
    stop: float | None
    target: float | None
    opened: int
    trail_k: float = 0.0
    fees: float = 0.0
    funding: float = 0.0
    reason: str = ""
    regime: str = ""
    maker_entry: bool = False
    max_loss: float = 0.0  # money, for signals without a stop


@dataclass
class BotBook:
    strategy: Strategy
    costs: Costs
    capital: float = 10_000.0
    risk_per_trade: float = 0.01
    max_notional_frac: float = 1.0  # spot: no leverage
    max_dd: float = 0.15
    equity: float = 0.0
    peak: float = 0.0
    paused: str = ""  # reason when paused
    weight_mult: float = 1.0  # from the Leader: >1 more capital, <1 less
    positions: dict[str, Position] = field(default_factory=dict)
    trades: list[dict] = field(default_factory=list)
    bars_seen: int = 0
    bars_exposed: int = 0
    params_id: str = ""
    # daily loss limit and losing-streak pause; drawdown, open trades and sizing are handled above
    gate: RiskGate = field(default_factory=lambda: RiskGate(GateLimits(daily_loss=0.03, loss_streak=4, streak_pause_sec=6 * 3600,
                                                                      max_dd=0.0, max_open=0, max_per_coin=0)))
    risk_note: str = ""  # why the guard is holding new trades right now ("" = free to trade)

    def __post_init__(self) -> None:
        if not self.equity:
            self.equity = self.peak = self.capital

    # ---------- helpers ----------
    def _key(self, symbol: str, leg: str) -> str:
        return f"{symbol}|{leg}"

    def legs(self, symbol: str) -> dict[str, dict]:
        return {p.leg: {"entry": p.entry, "qty": p.qty} for p in self.positions.values() if p.symbol == symbol}

    def drawdown(self) -> float:
        return (self.peak - self.equity) / self.peak if self.peak else 0.0

    def unrealised(self, prices: dict[str, float]) -> float:
        out = 0.0
        for p in self.positions.values():
            px = prices.get(p.symbol)
            if px and self.strategy.family != "carry":
                out += (px - p.entry) * p.qty * (1 if p.side == "LONG" else -1)
            if self.strategy.family == "carry":
                out -= p.funding  # funding earned shows as negative cost
        return out

    # ---------- the bar ----------
    def on_bar(self, symbol: str, candles: list[list[float]], ctx: dict[str, Any], allow_new: bool = True) -> list[dict]:
        """candles = closed candles up to and including this bar. Returns trades closed on this bar."""
        if not candles:
            return []
        bar = candles[-1]
        t, o, h, l, c = int(bar[0]), bar[1], bar[2], bar[3], bar[4]
        closed: list[dict] = []
        bar_ms = BAR_MS.get(self.strategy.timeframe, 3_600_000)
        mine = [k for k, p in self.positions.items() if p.symbol == symbol]
        # 1) exits for positions opened on earlier bars
        for k in mine:
            p = self.positions[k]
            if p.opened >= t:
                continue
            if self.strategy.family == "carry":
                rate = ctx.get("funding_rate") or 0.0
                notional = p.entry * p.qty
                p.funding += funding_cost(notional, "SHORT", rate) * (bar_ms / 28_800_000)  # short perp leg receives when positive
                continue
            hit = exit_in_candle(p.side, p.stop, p.target, h, l)
            if hit and hit[0] == "target" and not (h > p.target if p.side == "LONG" else l < p.target):  # type: ignore[operator]
                hit = None  # a limit target needs price to trade through it, not just touch
            if hit:
                closed.append(self._close(k, hit[1], t + bar_ms, "Stop" if hit[0] == "stop" else "Target", maker=hit[0] == "target"))
                continue
            if p.trail_k and p.stop is not None:
                atr = atr_series([x[2] for x in candles], [x[3] for x in candles], [x[4] for x in candles], 14)[-1]
                p.stop = max(p.stop, c - p.trail_k * atr) if p.side == "LONG" else min(p.stop, c + p.trail_k * atr)
        # 2) a new signal from this closed bar
        self.bars_seen += 1
        legs = self.legs(symbol)
        sctx = {**ctx, "symbol": symbol, "legs_open": legs, "in_position": bool(legs), "bar_ms": bar_ms}
        sig = self.strategy.on_candle(candles, sctx)
        if sig is not None:
            sig.validate()
            if sig.side == "FLAT":
                for k in [k for k, p in self.positions.items() if p.symbol == symbol]:
                    closed.append(self._close(k, self.costs.market_fill(c, "SHORT" if self.positions[k].side == "LONG" else "LONG"), t + bar_ms, "Signal exit"))
            elif allow_new and not self.paused and not self._held(t + bar_ms):
                self._open(symbol, sig, t + bar_ms, legs, ctx.get("regime") or "")
        if any(p.symbol == symbol for p in self.positions.values()):
            self.bars_exposed += 1
        return closed

    def _held(self, now_ms: int) -> bool:
        """True when the risk guard blocks new trades at this time (daily loss limit or losing streak)."""
        self.risk_note = self.gate.reason(now_ms / 1000, self.equity)
        if self.risk_note:
            self.gate.blocked += 1
        return bool(self.risk_note)

    def _open(self, symbol: str, sig, now_ms: int, legs: dict, regime: str) -> None:
        leg = sig.leg or "main"
        if self._key(symbol, leg) in self.positions or len(legs) >= max(1, self.strategy.max_legs):
            return
        maker = bool(sig.leg)  # grid / DCA legs are resting limit orders, filled at their level
        price = sig.entry if maker else self.costs.market_fill(sig.entry, sig.side)
        risk_money = self.equity * self.risk_per_trade * sig.size_fraction * max(0.0, min(3.0, self.weight_mult))
        dist = abs(price - sig.stop) if sig.stop is not None else price * (sig.max_loss_frac or 0)
        if dist <= 0 or risk_money <= 0:
            return
        qty = min(risk_money / dist, self.equity * self.max_notional_frac * sig.size_fraction / price)
        if qty <= 0:
            return
        fee = self.costs.fee(price * qty, maker) * (2 if self.strategy.family == "carry" else 1)  # carry opens two legs
        trail = 0.0
        if sig.exit_rule.startswith("trailing"):
            try:
                trail = float(sig.exit_rule.split()[1])
            except (IndexError, ValueError):
                trail = 0.0
        self.positions[self._key(symbol, leg)] = Position(self.strategy.key, symbol, leg, sig.side, price, qty, sig.stop, sig.take_profit,
                                                          now_ms, trail, fee, 0.0, sig.reason, regime, maker, risk_money if sig.stop is None else 0.0)

    def _close(self, key: str, price: float, now_ms: int, reason: str, maker: bool = False) -> dict:
        p = self.positions.pop(key)
        d = 1 if p.side == "LONG" else -1
        carry = self.strategy.family == "carry"
        gross = 0.0 if carry else (price - p.entry) * p.qty * d  # carry is hedged: price moves cancel
        exit_fee = self.costs.fee(price * p.qty, maker) * (2 if carry else 1)
        fees = p.fees + exit_fee
        net = gross - fees - p.funding
        self.equity += net
        self.peak = max(self.peak, self.equity)
        self.gate.on_close(net, now_ms / 1000, self.equity)
        if self.drawdown() >= self.max_dd and not self.paused:
            self.paused = f"Drawdown {self.drawdown() * 100:.1f}% reached the {self.max_dd * 100:.0f}% limit"
        rec = {"bot": p.bot, "family": self.strategy.family, "symbol": p.symbol, "timeframe": self.strategy.timeframe, "side": p.side,
               "leg": p.leg, "entry": p.entry, "exit": price, "qty": p.qty, "opened": p.opened, "closed": now_ms,
               "gross": round(gross, 6), "fees": round(fees, 6), "funding": round(-p.funding, 6), "net": round(net, 6),
               "notional": round(p.entry * p.qty, 6), "ret": net / (p.entry * p.qty) if p.entry * p.qty else 0.0,
               "reason": reason, "why": p.reason, "regime": p.regime, "params_id": self.params_id}
        self.trades.append(rec)
        return rec

    def cancel_all(self, prices: dict[str, float], now_ms: int, reason: str = "Kill switch") -> list[dict]:
        """Close every open paper position at the given prices (market, with costs)."""
        out = []
        for k in list(self.positions):
            p = self.positions[k]
            px = prices.get(p.symbol, p.entry)
            out.append(self._close(k, self.costs.market_fill(px, "SHORT" if p.side == "LONG" else "LONG"), now_ms, reason))
        return out

    def state(self) -> dict:
        return {"equity": self.equity, "peak": self.peak, "paused": self.paused, "weight_mult": self.weight_mult,
                "bars_seen": self.bars_seen, "bars_exposed": self.bars_exposed, "positions": [asdict(p) for p in self.positions.values()],
                "params": self.strategy.params, "params_id": self.params_id, "gate": self.gate.to_dict()}

    def load_state(self, d: dict) -> None:
        for k in ("equity", "peak", "weight_mult", "bars_seen", "bars_exposed"):
            if k in d:
                setattr(self, k, d[k])
        self.paused = d.get("paused", "")
        self.params_id = d.get("params_id", "")
        if isinstance(d.get("gate"), dict):
            self.gate.load(d["gate"])
        for raw in d.get("positions", []):
            try:
                p = Position(**raw)
                self.positions[self._key(p.symbol, p.leg)] = p
            except TypeError:
                continue


def regime_for(candles: list[list[float]], bar_ms: int) -> str | None:
    from .regime import detect
    per_day = max(1, 86_400_000 // bar_ms)
    return detect(candles[-max(130, 30 * per_day):], per_day)["label"]


def simulate(strategy: Strategy, data: dict[str, list[list[float]]], costs: Costs, capital: float = 10_000.0,
             risk_per_trade: float = 0.01, funding: dict[str, float] | None = None, start_bar: int = 0, regime_every: int = 6) -> BotBook:
    """Run one strategy bar by bar over every symbol's candles (all on the strategy's timeframe), oldest first.
    Only candles up to the current bar are ever passed to the strategy."""
    book = BotBook(strategy, costs, capital, risk_per_trade)
    bar_ms = BAR_MS.get(strategy.timeframe, 3_600_000)
    times = sorted({c[0] for cs in data.values() for c in cs})
    idx = {s: {c[0]: i for i, c in enumerate(cs)} for s, cs in data.items()}
    regimes: dict[str, str | None] = {}
    for n, t in enumerate(times):
        if n < start_bar:
            continue
        upto = {s: cs[: idx[s][t] + 1] for s, cs in data.items() if t in idx[s]}
        ranks = {}
        if strategy.family == "momentum":
            scores = {s: strategy.score(cs) for s, cs in upto.items()}  # type: ignore[attr-defined]
            ranked = sorted((s for s, v in scores.items() if v is not None), key=lambda s: scores[s], reverse=True)
            ranks = {s: i + 1 for i, s in enumerate(ranked)}
        for s, cs in upto.items():
            if len(cs) < 2:
                continue
            if n % regime_every == 0 or s not in regimes:
                regimes[s] = regime_for(cs, bar_ms)
            ctx = {"regime": regimes[s], "ranks": ranks, "can_short": False,
                   "funding_rate": (funding or {}).get(s) if strategy.family == "carry" else None}
            book.on_bar(s, cs, ctx)
    return book
