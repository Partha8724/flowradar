"""The one interface every strategy bot implements.

A strategy only ever sees CLOSED candles (the caller drops the candle still forming), and returns a Signal
with a stop or a defined maximum loss. Same candles in, same signal out: no clocks, no randomness, no future data.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# a candle: [open_time_ms, open, high, low, close, quote_volume, taker_buy_quote]
Candle = list[float]

MARKETS = ("crypto_spot", "crypto_perp", "forex")


@dataclass(frozen=True)
class Param:
    default: float
    lo: float
    hi: float

    def clamp(self, v: float) -> float:
        return max(self.lo, min(self.hi, v))


@dataclass
class Signal:
    side: str  # "LONG" | "SHORT" | "FLAT" (FLAT = close what is open)
    entry: float
    stop: float | None
    take_profit: float | None = None
    exit_rule: str = ""  # e.g. "trailing 3 ATR", "rebalance"
    size_fraction: float = 1.0  # of the risk budget, 0..1
    reason: str = ""
    max_loss_frac: float | None = None  # alternative to a stop: max loss as a fraction of the position
    leg: str = ""  # strategies that hold several orders at once (grid, DCA) name each leg

    def validate(self) -> None:
        if self.side not in ("LONG", "SHORT", "FLAT"):
            raise ValueError(f"bad side {self.side}")
        if self.side == "FLAT":
            return
        if self.stop is None and not self.max_loss_frac:
            raise ValueError("every signal needs a stop or a maximum loss")
        if self.stop is not None:
            if self.side == "LONG" and not self.stop < self.entry:
                raise ValueError("a long stop must be below the entry")
            if self.side == "SHORT" and not self.stop > self.entry:
                raise ValueError("a short stop must be above the entry")
        if not 0 < self.size_fraction <= 1:
            raise ValueError("size_fraction must be in (0, 1]")


@dataclass
class Strategy:
    name: str = "base"
    key: str = "base"
    family: str = "base"
    markets: tuple[str, ...] = ("crypto_spot",)
    timeframe: str = "1h"
    params_spec: dict[str, Param] = field(default_factory=dict)
    params: dict[str, float] = field(default_factory=dict)
    regimes: tuple[str, ...] = ()  # regimes it may trade in; empty = any
    experimental: bool = False
    max_legs: int = 1  # how many legs one coin may hold at once (grid / DCA cap)
    about: str = ""

    def __post_init__(self) -> None:
        self.params = {k: p.clamp(self.params.get(k, p.default)) for k, p in self.params_spec.items()}

    def p(self, k: str) -> float:
        return self.params[k]

    def warmup(self) -> int:
        """Closed candles needed before the first signal."""
        return 50

    def allowed(self, regime: str | None) -> bool:
        return not self.regimes or regime in self.regimes

    def on_candle(self, candles: list[Candle], ctx: dict[str, Any]) -> Signal | None:  # pragma: no cover - overridden
        raise NotImplementedError

    def view(self) -> dict:
        return {"key": self.key, "name": self.name, "family": self.family, "markets": list(self.markets), "timeframe": self.timeframe,
                "params": self.params, "ranges": {k: [p.lo, p.hi] for k, p in self.params_spec.items()},
                "regimes": list(self.regimes), "experimental": self.experimental, "about": self.about}


def cols(candles: list[Candle]) -> tuple[list[float], list[float], list[float], list[float], list[float]]:
    """(open, high, low, close, quote_volume) columns."""
    return ([c[1] for c in candles], [c[2] for c in candles], [c[3] for c in candles], [c[4] for c in candles], [c[5] for c in candles])
