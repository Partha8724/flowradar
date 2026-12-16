"""7. Funding-rate carry (PAPER ONLY): long spot + short perpetual of the same size when funding is positive and above
a threshold. Price moves cancel out; the position earns funding and pays fees. The arena tracks funding earned,
fees, the margin buffer and the distance to liquidation of the short leg. Needs Binance futures data."""
from __future__ import annotations

from .base import Param, Signal, Strategy


def make() -> Strategy:
    return Carry()


class Carry(Strategy):
    def __init__(self, params: dict | None = None) -> None:
        super().__init__(name="Funding Carry", key="s_carry", family="carry", markets=("crypto_spot", "crypto_perp"), timeframe="1h",
                         params_spec={"enter_rate": Param(0.0001, 0.00002, 0.001), "exit_rate": Param(0.00002, 0.0, 0.0005), "leverage": Param(2.0, 1.0, 3.0)},
                         params=params or {}, about="Holds spot and an equal short perpetual when funding pays longs to shorts. Earns funding, pays fees. Paper only.")

    def warmup(self) -> int:
        return 2

    def liq_distance(self) -> float:
        """Rough distance to liquidation of the short leg as a fraction of price (isolated margin, 0.5% maintenance)."""
        return 1 / self.p("leverage") - 0.005

    def on_candle(self, candles, ctx):
        rate = ctx.get("funding_rate")
        if rate is None or not candles:
            return None  # no futures data here: never trade blind
        px = candles[-1][4]
        if ctx.get("in_position"):
            if rate < self.p("exit_rate"):
                return Signal("FLAT", px, None, None, "carry", 1.0, f"Funding fell to {rate * 100:.4f}%")
            return None
        if rate >= self.p("enter_rate"):
            # hedged: the defined maximum loss is the margin buffer of the short leg
            return Signal("LONG", px, None, None, "carry", 1.0, f"Funding {rate * 100:.4f}% per 8h", max_loss_frac=self.liq_distance())
        return None
