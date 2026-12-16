"""Costs and fill rules for every simulated trade.

- fees: maker / taker rates (Binance defaults, configurable)
- slippage on market fills (bps)
- funding on perpetuals, charged or earned every 8 hours
- a limit order fills only if price trades THROUGH the limit, not on a touch
- if a candle contains both the stop and the target, the stop is assumed to be hit first
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Costs:
    maker: float = 0.0002  # 0.02% (Binance USD-M futures maker); spot is 0.001
    taker: float = 0.0005  # 0.05%
    slippage_bps: float = 2.0

    def market_fill(self, price: float, side: str) -> float:
        s = self.slippage_bps / 1e4
        return price * (1 + s) if side == "LONG" else price * (1 - s)

    def fee(self, notional: float, maker: bool) -> float:
        return abs(notional) * (self.maker if maker else self.taker)


SPOT = Costs(maker=0.001, taker=0.001, slippage_bps=2.0)
PERP = Costs(maker=0.0002, taker=0.0005, slippage_bps=2.0)


def limit_filled(side: str, limit: float, low: float, high: float) -> bool:
    """Buy limit fills only if the low traded BELOW it; sell limit only if the high traded ABOVE it."""
    return low < limit if side == "LONG" else high > limit


def exit_in_candle(side: str, stop: float | None, target: float | None, high: float, low: float) -> tuple[str, float] | None:
    """Which exit a candle triggers. Both inside one candle -> the stop (the worse case)."""
    hit_stop = stop is not None and (low <= stop if side == "LONG" else high >= stop)
    hit_tp = target is not None and (high >= target if side == "LONG" else low <= target)
    if hit_stop:
        return "stop", stop  # type: ignore[return-value]
    if hit_tp:
        return "target", target  # type: ignore[return-value]
    return None


def funding_cost(notional: float, side: str, rate: float) -> float:
    """Funding paid (positive) or earned (negative) for one funding period. Longs pay when the rate is positive."""
    return notional * rate if side == "LONG" else -notional * rate
