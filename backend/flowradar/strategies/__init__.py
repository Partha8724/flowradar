"""Strategy bots for the candle arena. Each one implements strategies.base.Strategy."""
from __future__ import annotations

from . import breakout, carry, dca, grid, meanrev, momentum, trend
from .base import Signal, Strategy

FACTORIES = {
    "s_trend": trend.make, "s_momentum": momentum.make, "s_breakout": breakout.make, "s_meanrev": meanrev.make,
    "s_grid": grid.make, "s_dca": dca.make, "s_carry": carry.make,
}


def all_strategies() -> list[Strategy]:
    return [f() for f in FACTORIES.values()]


__all__ = ["FACTORIES", "Signal", "Strategy", "all_strategies"]
