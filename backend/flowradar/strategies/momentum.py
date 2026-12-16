"""2. Momentum rotation: rank the liquid coins by recent return, hold the strongest few, rebalance on a fixed schedule.
The ranking is computed by the arena from closed candles of every coin and passed in ctx["ranks"]."""
from __future__ import annotations

from .base import Param, Signal, Strategy, cols
from .indicators import atr_series


def make() -> Strategy:
    return Momentum()


class Momentum(Strategy):
    def __init__(self, params: dict | None = None) -> None:
        super().__init__(name="Momentum Rotation", key="s_momentum", family="momentum", markets=("crypto_spot",), timeframe="4h",
                         params_spec={"lookback": Param(42, 12, 180), "top_k": Param(3, 1, 6), "rebalance": Param(6, 1, 42), "atr_stop": Param(4.0, 2.0, 8.0)},
                         params=params or {}, about="Holds the few strongest coins of the recent past and swaps them on a fixed schedule.")

    def warmup(self) -> int:
        return int(self.p("lookback")) + 15

    def is_rebalance_bar(self, open_ms: float, bar_ms: int) -> bool:
        return int(open_ms // bar_ms) % int(self.p("rebalance")) == 0

    def score(self, candles) -> float | None:
        n = int(self.p("lookback"))
        if len(candles) < n + 1 or candles[-n - 1][4] <= 0:
            return None
        return candles[-1][4] / candles[-n - 1][4] - 1

    def on_candle(self, candles, ctx):
        if len(candles) < self.warmup() or not self.is_rebalance_bar(candles[-1][0], int(ctx.get("bar_ms", 4 * 3_600_000))):
            return None
        rank = (ctx.get("ranks") or {}).get(ctx.get("symbol"))
        _, h, l, c, _ = cols(candles)
        if rank is not None and rank <= self.p("top_k") and (self.score(candles) or 0) > 0:
            atr = atr_series(h, l, c, 14)[-1]
            return Signal("LONG", c[-1], c[-1] - self.p("atr_stop") * atr, None, "rebalance", 1.0, f"Rank {rank} by {int(self.p('lookback'))}-bar return")
        return Signal("FLAT", c[-1], None, None, "rebalance", 1.0, "Not in the top coins at this rebalance")
