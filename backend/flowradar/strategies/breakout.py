"""3. Breakout: enter when price closes outside a recent range on above-normal volume; stop back inside the range."""
from __future__ import annotations

from .base import Param, Signal, Strategy, cols
from .indicators import donchian


def make() -> Strategy:
    return Breakout()


class Breakout(Strategy):
    def __init__(self, params: dict | None = None) -> None:
        super().__init__(name="Range Breakout", key="s_breakout", family="breakout", markets=("crypto_spot", "crypto_perp", "forex"), timeframe="1h",
                         params_spec={"lookback": Param(24, 10, 96), "vol_mult": Param(1.5, 1.0, 4.0), "rr": Param(2.0, 1.0, 4.0), "max_range_pct": Param(6.0, 1.0, 15.0)},
                         params=params or {}, about="Buys when price leaves a tight recent range with strong volume. The stop sits inside the range.")

    def warmup(self) -> int:
        return int(self.p("lookback")) + 2

    def on_candle(self, candles, ctx):
        n = int(self.p("lookback"))
        if len(candles) < n + 2:
            return None
        _, h, l, c, v = cols(candles)
        dc = donchian(h, l, n)
        if dc is None:
            return None
        hi, lo = dc
        if lo <= 0 or (hi - lo) / lo * 100 > self.p("max_range_pct"):
            return None  # not a range
        avg_v = sum(v[-n - 1:-1]) / n
        if avg_v <= 0 or v[-1] < self.p("vol_mult") * avg_v:
            return None
        mid = (hi + lo) / 2
        rr = self.p("rr")
        if c[-1] > hi:
            return Signal("LONG", c[-1], mid, c[-1] + rr * (c[-1] - mid), "target or stop", 1.0, f"Close above the {n}-bar range on {v[-1] / avg_v:.1f}x volume")
        if ctx.get("can_short") and c[-1] < lo:
            return Signal("SHORT", c[-1], mid, c[-1] - rr * (mid - c[-1]), "target or stop", 1.0, f"Close below the {n}-bar range on {v[-1] / avg_v:.1f}x volume")
        return None
