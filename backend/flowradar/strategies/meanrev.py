"""4. Mean reversion: Bollinger Band + RSI extremes, ONLY in a RANGE regime, on 1h or slower candles
(short-horizon reversal edges are usually smaller than fees)."""
from __future__ import annotations

from .base import Param, Signal, Strategy, cols
from .indicators import atr_series, bollinger, rsi


def make() -> Strategy:
    return MeanRev()


class MeanRev(Strategy):
    def __init__(self, params: dict | None = None) -> None:
        super().__init__(name="Range Reversion", key="s_meanrev", family="mean_reversion", markets=("crypto_spot", "crypto_perp", "forex"), timeframe="1h",
                         params_spec={"bb_n": Param(20, 10, 50), "bb_k": Param(2.0, 1.5, 3.0), "rsi_lo": Param(30, 15, 40), "rsi_hi": Param(70, 60, 85), "atr_stop": Param(1.5, 0.8, 3.0)},
                         params=params or {}, regimes=("RANGE",), about="In a sideways market, buys stretched dips and sells stretched rallies back to the middle. Off in trends.")

    def warmup(self) -> int:
        return int(self.p("bb_n")) + 20

    def on_candle(self, candles, ctx):
        if len(candles) < self.warmup() or not self.allowed(ctx.get("regime")):
            return None
        _, h, l, c, _ = cols(candles)
        bb = bollinger(c, int(self.p("bb_n")), self.p("bb_k"))
        r = rsi(c, 14)
        atr = atr_series(h, l, c, 14)[-1]
        if bb is None or r is None or atr <= 0:
            return None
        lo, mid, hi = bb
        k = self.p("atr_stop")
        if c[-1] < lo and r < self.p("rsi_lo"):
            return Signal("LONG", c[-1], c[-1] - k * atr, mid, "target = middle band", 1.0, f"Below the lower band, RSI {r:.0f}")
        if ctx.get("can_short") and c[-1] > hi and r > self.p("rsi_hi"):
            return Signal("SHORT", c[-1], c[-1] + k * atr, mid, "target = middle band", 1.0, f"Above the upper band, RSI {r:.0f}")
        return None
