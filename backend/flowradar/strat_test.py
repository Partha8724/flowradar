"""Test your own strategy: one buy rule, a stop-loss and optional exits, on a coin's real closed candles.

Made to be hard to flatter:
- The signal is read when a candle has closed; the buy happens at the OPEN of the next candle.
- Stop-loss and profit target are checked inside each candle. If a candle touches both, the loss is counted.
- If the price opens beyond the stop (a gap), the trade closes at that worse open price, not at the stop.
- 0.1% fee and 0.05% slippage on every buy and every sell. One position at a time, all the money, no leverage.
- Just holding starts on the same candle as the strategy, with the same costs.
"""
from __future__ import annotations

import math
from typing import Any

from .btc_strats import COST, Result, downsample, stats

ENTRIES = ("cross", "high", "dip")
MAX_TRADES_SHOWN = 200
RSI_LEN = 14


def _number(b: dict, key: str, name: str, lo: float, hi: float, whole: bool = False, optional: bool = False) -> Any:
    raw = b.get(key)
    if raw in (None, "") and optional:
        return None
    try:
        v = float(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raise ValueError(f"{name}: type a number.") from None
    if not math.isfinite(v) or not lo <= v <= hi:
        raise ValueError(f"{name} must be between {lo:g} and {hi:g}.")
    return int(v) if whole else v


def clean(b: dict) -> dict:
    """The visitor's rule, checked. Percentages come in as 4 for 4%."""
    entry = b.get("entry")
    if entry not in ENTRIES:
        raise ValueError("Choose when to buy.")
    s: dict[str, Any] = {"entry": entry, "tf": "4h" if b.get("tf") == "4h" else "1d", "above": bool(b.get("above")),
                         "tp": _number(b, "tp", "Profit target", 0.5, 500, optional=True), "sl": _number(b, "sl", "Stop-loss", 0.5, 90),
                         "hold": _number(b, "hold", "Longest time in a trade", 1, 1000, whole=True, optional=True), "flip": False}
    if entry == "cross":
        s["fast"] = _number(b, "fast", "Fast average", 2, 200, whole=True)
        s["slow"] = _number(b, "slow", "Slow average", 3, 400, whole=True)
        s["flip"] = bool(b.get("flip"))
        if s["fast"] >= s["slow"]:
            raise ValueError("The fast average must be smaller than the slow one.")
    elif entry == "high":
        s["look"] = _number(b, "look", "Candles to look back", 2, 400, whole=True)
    else:
        s["level"] = _number(b, "level", "RSI level", 5, 60)
    return s


def _rsi(c: list[float], n: int = RSI_LEN) -> list[float | None]:
    out: list[float | None] = [None] * len(c)
    if len(c) <= n:
        return out
    up = sum(max(0.0, c[i] - c[i - 1]) for i in range(1, n + 1)) / n
    dn = sum(max(0.0, c[i - 1] - c[i]) for i in range(1, n + 1)) / n
    for i in range(n, len(c)):
        if i > n:
            d = c[i] - c[i - 1]
            up, dn = (up * (n - 1) + max(0.0, d)) / n, (dn * (n - 1) + max(0.0, -d)) / n
        out[i] = 100.0 if dn == 0 and up > 0 else 50.0 if dn == 0 else 100 - 100 / (1 + up / dn)
    return out


def simulate(candles: list[list[float]], s: dict) -> tuple[Result, dict | None]:
    """Returns the finished trades with both money curves, and the trade still open at the end (or None)."""
    T, O, H, L, C = ([x[k] for x in candles] for k in range(5))
    n = len(C)
    pref = [0.0]
    for x in C:
        pref.append(pref[-1] + x)

    def sma(i: int, k: int) -> float:
        return (pref[i + 1] - pref[i + 1 - k]) / k

    warm = max(200 if s["above"] else 0, {"cross": s.get("slow", 0), "high": s.get("look", 0), "dip": RSI_LEN + 1}[s["entry"]]) + 1
    if n < warm + 30:
        raise ValueError("This coin does not have enough price history for these settings.")
    rsi = _rsi(C) if s["entry"] == "dip" else []

    def signal(i: int) -> bool:
        """True when the buy rule becomes true on closed candle i. Uses nothing after candle i."""
        if s["above"] and C[i] <= sma(i, 200):
            return False
        if s["entry"] == "cross":
            return sma(i, s["fast"]) > sma(i, s["slow"]) and sma(i - 1, s["fast"]) <= sma(i - 1, s["slow"])
        if s["entry"] == "high":
            return C[i] > max(H[i - s["look"]:i]) and not C[i - 1] > max(H[i - 1 - s["look"]:i - 1] or [math.inf])
        a, b = rsi[i - 1], rsi[i]
        return a is not None and b is not None and a < s["level"] <= b

    res = Result()
    eq, pos = 1.0, None
    keep = (1 - COST) / (1 + COST)  # what the two costs of a round trip leave
    first = C[warm]
    res.equity.append((int(T[warm]), 1.0))
    res.hold.append((int(T[warm]), keep))
    buy_next, sell_next = signal(warm), ""
    for i in range(warm + 1, n):
        if pos is None and buy_next:
            pos = {"i": i, "price": O[i], "eq": eq}
        if pos is not None:
            stop, target = pos["price"] * (1 - s["sl"] / 100), pos["price"] * (1 + s["tp"] / 100) if s["tp"] else math.inf
            out: tuple[float, str] | None = None
            if sell_next and pos["i"] < i:
                out = (O[i], sell_next)
            elif O[i] <= stop:
                out = (O[i], "Stop-loss")
            elif O[i] >= target:
                out = (O[i], "Profit target")
            elif L[i] <= stop:
                out = (stop, "Stop-loss")
            elif H[i] >= target:
                out = (target, "Profit target")
            if out:
                net = out[0] / pos["price"] * keep
                eq = pos["eq"] * net
                res.trades.append({"entry_time": int(T[pos["i"]]), "entry_price": pos["price"], "exit_time": int(T[i]), "exit_price": out[0],
                                   "profit": round(net - 1, 6), "reason": out[1], "bars": i - pos["i"]})
                pos = None
        sell_next = ""
        if pos is not None:
            if s["flip"] and sma(i, s["fast"]) < sma(i, s["slow"]):
                sell_next = "Trend turned down"
            elif s["hold"] and i - pos["i"] + 1 >= s["hold"]:
                sell_next = "Time limit"
        buy_next = pos is None and signal(i)
        res.equity.append((int(T[i]), pos["eq"] * C[i] / pos["price"] * keep if pos else eq))
        res.hold.append((int(T[i]), C[i] / first * keep))
    still = {"entry_time": int(T[pos["i"]]), "entry_price": pos["price"], "profit": round(C[-1] / pos["price"] * keep - 1, 6)} if pos else None
    return res, still


def report(candles: list[list[float]], s: dict) -> dict:
    r, still = simulate(candles, s)
    return {"rule": s, "stats": stats(r), "equity": downsample(r.equity), "hold": downsample(r.hold), "open": still,
            "trades": r.trades[-MAX_TRADES_SHOWN:][::-1]}
