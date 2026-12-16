"""1. Trend following: EMA crossover, filtered by a Donchian breakout, exits by an ATR trailing stop.
Expect a low win rate with bigger winners."""
from __future__ import annotations

from .base import Param, Signal, Strategy, cols
from .indicators import atr_series, donchian, ema_series


def make() -> Strategy:
    return Trend()


class Trend(Strategy):
    def __init__(self, params: dict | None = None) -> None:
        super().__init__(name="Trend Follower", key="s_trend", family="trend", markets=("crypto_spot", "crypto_perp", "forex"), timeframe="1h",
                         params_spec={"fast": Param(20, 5, 50), "slow": Param(100, 30, 200), "donchian": Param(55, 20, 120), "atr_mult": Param(3.0, 1.5, 5.0)},
                         params=params or {}, about="Rides long moves: buys when the fast average crosses above the slow one at a new high. Exits on a trailing stop.")

    def warmup(self) -> int:
        return int(max(self.p("slow"), self.p("donchian"))) + 5

    def on_candle(self, candles, ctx):
        if len(candles) < self.warmup():
            return None
        _, h, l, c, _ = cols(candles)
        f, s = ema_series(c, int(self.p("fast"))), ema_series(c, int(self.p("slow")))
        dc = donchian(h, l, int(self.p("donchian")))
        atr = atr_series(h, l, c, 14)[-1]
        if dc is None or atr <= 0:
            return None
        hi, lo = dc
        k = self.p("atr_mult")
        if f[-1] > s[-1] and c[-1] > hi:
            return Signal("LONG", c[-1], c[-1] - k * atr, None, f"trailing {k:g} ATR", 1.0, "Fast average above slow, close at a new high")
        if ctx.get("can_short") and f[-1] < s[-1] and c[-1] < lo:
            return Signal("SHORT", c[-1], c[-1] + k * atr, None, f"trailing {k:g} ATR", 1.0, "Fast average below slow, close at a new low")
        return None
