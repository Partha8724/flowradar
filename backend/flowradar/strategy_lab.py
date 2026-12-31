"""Isolated long-only spot research. The simulator cannot place exchange orders."""
from __future__ import annotations

import asyncio
import logging
import math
import sqlite3
import time
from contextlib import closing
from statistics import fmean, pstdev

from .btc_strats import COST, TF_MS, Result, defaults, run, stats

SYMBOLS = ("BTCUSDT", "ETHUSDT")
EXTRA = {
    "momentum": ("Multi-horizon momentum", "1d", "Positive returns over at least two of 30, 90 and 365 days, above EMA 50."),
    "confluence": ("Sweep + confirmation", "4h", "Reclaim a 10-bar low with a bullish close, rising EMA 50 and above-average volume."),
    "squeeze": ("Volatility squeeze", "4h", "20-bar Bollinger compression inside 1.5 ATR, then a breakout above the previous upper band."),
    "rebound": ("EMA + RSI recovery", "4h", "EMA 20 above EMA 50 and 14-bar RSI recovers above 45."),
    "body": ("Full body breakout", "4h", "Bullish body over 75% of range, above 10 prior highs on elevated volume."),
}
log = logging.getLogger(__name__)


def variants(rows, keys):
    """Original research variants. All indicators use only closed bars up to i."""
    results = {k: Result() for k in keys}
    positions = {}
    prev = {}
    closes, highs, lows, vols, ranges, moves = [], [], [], [], [], []
    fast = slow = rows[0][4]
    for i, (ts, o, h, low, c, vol, *_) in enumerate(rows):
        lag = closes[-1] if i else c
        ranges.append(max(h, lag) - min(low, lag))
        moves.append(c - lag)
        fast += (c - fast) * 2 / 21
        slow_before = slow
        slow += (c - slow) * 2 / 51
        closes.append(c)
        if i >= 50:
            atr = fmean(ranges[-14:])
            avg = fmean(closes[-20:])
            width = 2 * pstdev(closes[-20:])
            total = sum(abs(x) for x in moves[-14:])
            rsi = 50 + 50 * sum(moves[-14:]) / total if total else 50
            volume = vol > fmean(vols[-20:])
            conditions = {
                "momentum": i >= 365 and sum(c > closes[i-n] for n in (30, 90, 365)) >= 2 and c > slow,
                "confluence": low < min(lows[-10:]) < c and c > o and slow > slow_before and volume,
                "squeeze": prev.get("tight", False) and c > prev["upper"] and c > slow,
                "rebound": fast > slow and prev.get("rsi", 100) <= 45 < rsi,
                "body": c-o > .75*(h-low) and c > max(highs[-10:]) and volume,
            }
            for key, r in results.items():
                eq = r.equity[-1][1] if r.equity else 1.0
                if key in positions:
                    start, entry, capital, stop, target = positions[key]
                    eq = capital * (c / entry) * (1-COST) / (1+COST)
                    why = "Stop" if c <= stop else "Target" if c >= target else "Trend exit" if c < slow else ""
                    if why:
                        r.events.append(dict(time=ts, kind="SELL", reason=why, price=c))
                        r.trades.append(dict(entry_time=start, exit_time=ts, profit=eq/capital-1))
                        del positions[key]
                elif conditions[key] and not prev.get(key) and 0 < atr < c / 2 and c > slow:
                    positions[key] = (ts, c, eq, c-2*atr, c+3*atr)
                    r.events.append(dict(time=ts, kind="BUY", reason=EXTRA[key][0], price=c))
                    eq *= (1-COST)/(1+COST)
                r.equity.append((ts, eq))
                r.hold.append((ts, c / rows[50][4] * (1-COST)/(1+COST)))
            prev = dict(conditions, tight=width < 1.5*atr, upper=avg+width, rsi=rsi)
        highs.append(h)
        lows.append(low)
        vols.append(vol)
    for key, r in results.items():
        r.status = {"in_trade": key in positions}
        if key in positions:
            start, entry, _, stop, target = positions[key]
            r.status.update(entry_time=start, entry_price=entry, stop_loss=stop, take_profit=target)
    return results


def screen(m):
    recent = (m.get("split") or {}).get("recent")
    if m["trades"] < 30 or not recent or recent["trades"] < 10:
        return "Too few trades"
    if m["dollar_became"] <= 1 or m["avg_trade"] <= 0 or recent["change"] <= 0 or recent["avg_trade"] <= 0:
        return "Loss or flat after costs"
    if min(m["win_rate"], recent["win_rate"]) < .60:
        return "Below 60% wins"
    if (m["profit_factor"] or 0) < 1.5 or m["max_drawdown"] < -.15:
        return "Risk filter"
    return ""


def evaluate(symbol, tf, rows):
    out = {}
    models = {k: (s["name"], "FlowRadar preset · default settings", run(rows, s))
              for k, s in defaults().items() if s["tf"] == tf}
    for k, r in variants(rows, [k for k, v in EXTRA.items() if v[1] == tf]).items():
        models[k] = (EXTRA[k][0], EXTRA[k][2] + " Close above EMA 50 required. Exit on a close below it, −2 ATR or +3 ATR.", r)
    for k, (name, rule, r) in models.items():
        m = stats(r)
        last = r.events[-1] if r.events else None
        ident = symbol + ":" + k
        out[ident] = dict(id=ident, name=name, rule=rule, symbol=symbol, tf=tf, metrics=m,
                          excluded=screen(m), state=r.status, last=last, events=r.events[-100:],
                          closed=int(rows[-1][0])+TF_MS[tf])
    return out


def history(rows, tf, now):
    step = TF_MS[tf]
    # Use a contiguous suffix only. Never bridge an exchange outage or use an open bar.
    end = now // step * step
    result = []
    for row in reversed(rows):
        t = int(row[0])
        if t >= end:
            continue
        if t != end - step*(len(result)+1):
            break
        o, h, low, c, vol = map(float, row[1:6])
        if not all(math.isfinite(x) for x in (o, h, low, c, vol)) or not (0 < low <= min(o,c) <= max(o,c) <= h and vol >= 0):
            break
        result.append([t, o, h, low, c, vol])
    return result[::-1] if len(result) >= 400 else []


def signal(row, now):
    if not 0 <= now - row["closed"] < TF_MS[row["tf"]]:
        return "STALE"
    last = row["last"]
    if last and last["time"] + TF_MS[row["tf"]] == row["closed"] and now-row["closed"] < 900_000:
        return last["kind"]
    return "HOLD" if row["state"]["in_trade"] else "WAIT"
