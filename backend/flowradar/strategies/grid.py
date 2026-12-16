"""5. Grid: only inside a defined range and only in a RANGE regime. Buys at grid levels under the middle,
sells one level higher. Hard stop under the range, cap on legs (coins held). The arena reports unrealised PnL
next to the grid's realised profit."""
from __future__ import annotations

from .base import Param, Signal, Strategy, cols


def make() -> Strategy:
    return Grid()


class Grid(Strategy):
    def __init__(self, params: dict | None = None) -> None:
        super().__init__(name="Range Grid", key="s_grid", family="grid", markets=("crypto_spot",), timeframe="1h",
                         params_spec={"lookback": Param(72, 24, 240), "levels": Param(6, 3, 12), "stop_pct": Param(1.5, 0.5, 5.0), "max_range_pct": Param(8.0, 2.0, 20.0)},
                         params=params or {}, regimes=("RANGE",), about="In a sideways market, buys small at steps under the middle and sells one step higher. Stops below the range.")
        self.max_legs = int(self.p("levels")) // 2

    def warmup(self) -> int:
        return int(self.p("lookback")) + 2

    def on_candle(self, candles, ctx):
        n = int(self.p("lookback"))
        if len(candles) < n + 2 or not self.allowed(ctx.get("regime")):
            return None
        _, h, l, c, _ = cols(candles)
        hi, lo = max(h[-n - 1:-1]), min(l[-n - 1:-1])
        if lo <= 0 or (hi - lo) / lo * 100 > self.p("max_range_pct"):
            return None
        k = int(self.p("levels"))
        step = (hi - lo) / k
        stop = lo * (1 - self.p("stop_pct") / 100)
        held = set(ctx.get("legs_open") or [])
        for i in range(1, k // 2 + 1):  # levels under the middle, nearest first
            level = (hi + lo) / 2 - i * step
            leg = f"g{i}"
            if leg not in held and l[-1] < level:  # the resting buy at this level was traded through (levels use bars before this one)
                return Signal("LONG", level, stop, level + step, "sell one level up", 1.0 / max(1, k // 2), f"Grid level {i} under the middle", leg=leg)
        return None
