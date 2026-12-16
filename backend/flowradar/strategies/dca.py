"""6. DCA: a first buy on a dip, then at most N safety buys further down, a cap on the total position,
one take-profit for all legs and one hard stop for all legs."""
from __future__ import annotations

from .base import Param, Signal, Strategy, cols
from .indicators import rsi


def make() -> Strategy:
    return DCA()


class DCA(Strategy):
    def __init__(self, params: dict | None = None) -> None:
        super().__init__(name="Capped DCA", key="s_dca", family="dca", markets=("crypto_spot",), timeframe="1h",
                         params_spec={"rsi_entry": Param(35, 20, 45), "step_pct": Param(2.0, 0.5, 5.0), "safety": Param(3, 1, 5), "tp_pct": Param(2.0, 0.5, 6.0), "stop_pct": Param(8.0, 3.0, 20.0)},
                         params=params or {}, about="Buys a dip, then a few more times if it keeps falling (capped), and sells everything on one target or one hard stop.")
        self.max_legs = 1 + int(self.p("safety"))

    def warmup(self) -> int:
        return 30

    def on_candle(self, candles, ctx):
        if len(candles) < self.warmup():
            return None
        _, _, l, c, _ = cols(candles)
        legs = ctx.get("legs_open") or {}
        n_safe = int(self.p("safety"))
        size = 1.0 / (1 + n_safe)
        if not legs:
            r = rsi(c, 14)
            if r is not None and r < self.p("rsi_entry"):
                first = c[-1]
                return Signal("LONG", first, first * (1 - self.p("stop_pct") / 100), first * (1 + self.p("tp_pct") / 100), "one target, one stop", size, f"Dip: RSI {r:.0f}", leg="d0")
            return None
        first = legs.get("d0", {}).get("entry") or min(v["entry"] for v in legs.values())
        stop, tp = first * (1 - self.p("stop_pct") / 100), first * (1 + self.p("tp_pct") / 100)
        for i in range(1, n_safe + 1):
            level = first * (1 - i * self.p("step_pct") / 100)
            if f"d{i}" not in legs and l[-1] < level and level > stop:
                return Signal("LONG", level, stop, tp, "one target, one stop", size, f"Safety buy {i} of {n_safe}", leg=f"d{i}")
        return None
