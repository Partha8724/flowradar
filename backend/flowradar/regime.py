"""Market regime: TREND_UP, TREND_DOWN, RANGE or HIGH_VOL, from simple rules anyone can check.

On closed candles (1h by default):
- ATR(14) percentile over the last 30 days >= HIGH_VOL_PCT       -> HIGH_VOL
- else ADX(14) >= TREND_ADX and EMA(100) slope >= +SLOPE % / day  -> TREND_UP
- else ADX(14) >= TREND_ADX and EMA(100) slope <= -SLOPE % / day  -> TREND_DOWN
- else                                                            -> RANGE
The label comes with the numbers behind it. Bots and the Leader read it; nobody else sets it.
"""
from __future__ import annotations

from .strategies.indicators import adx, atr_series, ema_series, percentile_rank

HIGH_VOL_PCT = 90.0
TREND_ADX = 25.0
SLOPE = 0.3  # % per day
LABELS = ("TREND_UP", "TREND_DOWN", "RANGE", "HIGH_VOL")


def detect(candles: list[list[float]], bars_per_day: int = 24) -> dict:
    """Returns {"label", "adx", "slope_pct_day", "atr_pct_rank", "bars"} or a label of None while warming up."""
    if len(candles) < 130:
        return {"label": None, "adx": None, "slope_pct_day": None, "atr_pct_rank": None, "bars": len(candles)}
    h, l, c = [x[2] for x in candles], [x[3] for x in candles], [x[4] for x in candles]
    a = adx(h, l, c, 14)
    ema = ema_series(c, 100)
    look = min(bars_per_day, len(ema) - 1)
    slope = (ema[-1] / ema[-1 - look] - 1) * 100 * (bars_per_day / look) if ema[-1 - look] else 0.0
    atr = atr_series(h, l, c, 14)
    atr_pct = [x / p * 100 for x, p in zip(atr, c) if p]
    hist = atr_pct[-30 * bars_per_day:]
    rank = percentile_rank(hist, atr_pct[-1])
    if rank >= HIGH_VOL_PCT:
        label = "HIGH_VOL"
    elif a is not None and a >= TREND_ADX and slope >= SLOPE:
        label = "TREND_UP"
    elif a is not None and a >= TREND_ADX and slope <= -SLOPE:
        label = "TREND_DOWN"
    else:
        label = "RANGE"
    return {"label": label, "adx": round(a, 1) if a is not None else None, "slope_pct_day": round(slope, 3),
            "atr_pct_rank": round(rank, 1), "bars": len(candles)}
