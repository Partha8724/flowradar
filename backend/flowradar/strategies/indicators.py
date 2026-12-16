"""Plain indicator functions on lists of closed candles. No look-ahead: value i only uses data up to i."""
from __future__ import annotations

import math


def sma(xs: list[float], n: int) -> float | None:
    return sum(xs[-n:]) / n if len(xs) >= n else None


def ema_series(xs: list[float], n: int) -> list[float]:
    if not xs:
        return []
    k, out = 2 / (n + 1), [xs[0]]
    for x in xs[1:]:
        out.append(out[-1] + k * (x - out[-1]))
    return out


def true_ranges(h: list[float], l: list[float], c: list[float]) -> list[float]:
    return [h[0] - l[0]] + [max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])) for i in range(1, len(c))]


def atr_series(h: list[float], l: list[float], c: list[float], n: int = 14) -> list[float]:
    """Wilder ATR for every bar (early bars use the average so far)."""
    tr, out = true_ranges(h, l, c), []
    for i, t in enumerate(tr):
        out.append(t if i == 0 else (out[-1] * (min(i, n) - 1) + t) / min(i, n) if i < n else (out[-1] * (n - 1) + t) / n)
    return out


def adx(h: list[float], l: list[float], c: list[float], n: int = 14) -> float | None:
    if len(c) < 2 * n + 1:
        return None
    pdm, ndm = [0.0], [0.0]
    for i in range(1, len(c)):
        up, dn = h[i] - h[i - 1], l[i - 1] - l[i]
        pdm.append(up if up > dn and up > 0 else 0.0)
        ndm.append(dn if dn > up and dn > 0 else 0.0)
    tr = true_ranges(h, l, c)

    def wilder(xs: list[float]) -> list[float]:
        s = [sum(xs[1:n + 1])]
        for x in xs[n + 1:]:
            s.append(s[-1] - s[-1] / n + x)
        return s

    atr_s, p_s, n_s = wilder(tr), wilder(pdm), wilder(ndm)
    dx = []
    for a, p, m in zip(atr_s, p_s, n_s):
        pdi, ndi = (100 * p / a if a else 0.0), (100 * m / a if a else 0.0)
        dx.append(100 * abs(pdi - ndi) / (pdi + ndi) if pdi + ndi else 0.0)
    if len(dx) < n:
        return None
    a = sum(dx[:n]) / n
    for x in dx[n:]:
        a = (a * (n - 1) + x) / n
    return a


def rsi(c: list[float], n: int = 14) -> float | None:
    if len(c) < n + 1:
        return None
    gains = losses = 0.0
    for i in range(1, n + 1):
        d = c[i] - c[i - 1]
        gains, losses = gains + max(d, 0), losses + max(-d, 0)
    ag, al = gains / n, losses / n
    for i in range(n + 1, len(c)):
        d = c[i] - c[i - 1]
        ag, al = (ag * (n - 1) + max(d, 0)) / n, (al * (n - 1) + max(-d, 0)) / n
    return 100.0 if al == 0 else 100 - 100 / (1 + ag / al)


def bollinger(c: list[float], n: int = 20, k: float = 2.0) -> tuple[float, float, float] | None:
    if len(c) < n:
        return None
    w = c[-n:]
    m = sum(w) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in w) / n)
    return m - k * sd, m, m + k * sd


def donchian(h: list[float], l: list[float], n: int) -> tuple[float, float] | None:
    """Highest high and lowest low of the n bars BEFORE the last one (so a breakout of the last bar is measurable)."""
    if len(h) < n + 1:
        return None
    return max(h[-n - 1:-1]), min(l[-n - 1:-1])


def percentile_rank(xs: list[float], x: float) -> float:
    return 100.0 * sum(1 for v in xs if v <= x) / len(xs) if xs else 50.0
