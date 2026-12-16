"""The standard bot report: the same fields for every bot, after all costs. Win rate is shown, never used alone."""
from __future__ import annotations

import math


def report(trades: list[dict], capital: float = 10_000.0, bars_seen: int = 0, bars_exposed: int = 0) -> dict:
    n = len(trades)
    nets = [t["net"] for t in trades]
    wins = [x for x in nets if x > 0]
    losses = [x for x in nets if x <= 0]
    gw, gl = sum(wins), -sum(losses)
    eq, peak, mdd = capital, capital, 0.0
    for x in nets:
        eq += x
        peak = max(peak, eq)
        mdd = max(mdd, (peak - eq) / peak if peak else 0.0)
    rets = [t.get("ret", 0.0) for t in trades]
    sharpe = None
    if n >= 10:
        m = sum(rets) / n
        sd = math.sqrt(sum((r - m) ** 2 for r in rets) / (n - 1))
        span_days = max(1.0, (trades[-1]["closed"] - trades[0]["opened"]) / 86_400_000)
        per_year = n / span_days * 365
        sharpe = round(m / sd * math.sqrt(per_year), 2) if sd > 0 else None
    return {
        "trades": n,
        "win_rate": round(len(wins) / n, 4) if n else None,
        "avg_win": round(gw / len(wins), 4) if wins else None,
        "avg_loss": round(-gl / len(losses), 4) if losses else None,
        "expectancy": round(sum(nets) / n, 4) if n else None,  # money per trade after every cost
        "expectancy_bps": round(sum(rets) / n * 1e4, 2) if n else None,
        "profit_factor": round(gw / gl, 3) if gl > 0 else None,
        "net": round(sum(nets), 4),
        "return_pct": round(sum(nets) / capital * 100, 3) if capital else None,
        "max_dd": round(mdd, 4),
        "sharpe": sharpe,
        "exposure": round(bars_exposed / bars_seen, 4) if bars_seen else None,
        "fees": round(sum(t.get("fees", 0.0) for t in trades), 4),
        "funding": round(sum(t.get("funding", 0.0) for t in trades), 4),
        "period_start": trades[0]["opened"] if n else None,
        "period_end": trades[-1]["closed"] if n else None,
    }


def windows(trades: list[dict], days: float = 15.0) -> list[list[dict]]:
    """Split trades into consecutive time windows (by close time) for walk-forward checks."""
    if not trades:
        return []
    span = days * 86_400_000
    start = trades[0]["closed"]
    out: list[list[dict]] = []
    for t in trades:
        i = int((t["closed"] - start) // span)
        while len(out) <= i:
            out.append([])
        out[i].append(t)
    return [w for w in out if w]
