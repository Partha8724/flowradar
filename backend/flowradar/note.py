"""The daily note: a few plain sentences on what big money did over the last day, built only from data this
server collected or fetched (big trades from the Binance streams, Binance's top-trader long/short board, and
funding / open interest / liquidations for BTC and ETH). A number that isn't there is left out, never guessed.
"""
from __future__ import annotations

import time
from collections import defaultdict

DAY_MS = 86_400_000


def usd(x: float) -> str:
    a = abs(x)
    if a >= 1e9:
        return f"${a / 1e9:.2f}B"
    if a >= 1e6:
        return f"${a / 1e6:.1f}M"
    if a >= 1e3:
        return f"${a / 1e3:.0f}K"
    return f"${a:.0f}"


def fmt_price(p: float) -> str:
    """Same decimals as the web app's price()."""
    a = abs(p)
    d = 2 if a >= 1000 else 3 if a >= 10 else 4 if a >= 1 else 5 if a >= 0.01 else 8
    return f"{p:,.{d}f}"


def _base(sym: str) -> str:
    return sym.removesuffix("USDT")


def _hhmm(ms: int) -> str:
    return time.strftime("%H:%M UTC", time.gmtime(ms / 1000))


def whale_lines(whales: list[dict], now: int, since: int) -> tuple[list[str], dict]:
    rows = [w for w in whales if since <= int(w.get("time") or 0) <= now and float(w.get("usd") or 0) > 0]
    if not rows:
        return [], {"trades": 0}
    buy = sum(float(w["usd"]) for w in rows if w.get("side") == "BUY")
    sell = sum(float(w["usd"]) for w in rows if w.get("side") == "SELL")
    lines = [f"Big trades on Binance: {len(rows)} of them, {usd(buy)} bought and {usd(sell)} sold, so big money was a net "
             f"{'buyer' if buy >= sell else 'seller'} by {usd(buy - sell)}."]
    net: dict[str, float] = defaultdict(float)
    for w in rows:
        net[str(w.get("symbol"))] += float(w["usd"]) * (1 if w.get("side") == "BUY" else -1)
    top = sorted(net.items(), key=lambda kv: -abs(kv[1]))[:3]
    parts = [f"{_base(s)} (net {'bought' if v > 0 else 'sold'} {usd(v)})" for s, v in top if abs(v) >= 1]
    if parts:
        lines.append("Coins with the most one-sided big money: " + ", ".join(parts) + ".")
    big = max(rows, key=lambda w: float(w["usd"]))
    where = "futures" if big.get("market") == "futures" else "spot"
    lines.append(f"Largest single trade: a {usd(float(big['usd']))} {_base(str(big.get('symbol')))} "
                 f"{'buy' if big.get('side') == 'BUY' else 'sell'} on Binance {where} at {fmt_price(float(big.get('price') or 0))}, "
                 f"{_hhmm(int(big['time']))}.")
    return lines, {"trades": len(rows), "buy_usd": round(buy), "sell_usd": round(sell)}


def board_lines(rows: list[dict]) -> list[str]:
    moved = [r for r in rows if isinstance(r.get("chg_24h"), (int, float)) and isinstance(r.get("top_pos_long"), (int, float))]
    moved.sort(key=lambda r: -abs(r["chg_24h"]))
    out = []
    for r in moved[:2]:
        if abs(r["chg_24h"]) < 1:
            continue
        s = (f"Binance's top traders on {r.get('base') or _base(r['symbol'])} are {r['top_pos_long']:.1f}% long, "
             f"{'up' if r['chg_24h'] > 0 else 'down'} {abs(r['chg_24h']):.1f} points in 24 hours")
        if isinstance(r.get("all_long"), (int, float)):
            s += f", while all traders are {r['all_long']:.1f}% long"
        out.append(s + ".")
    return out


def derivs_lines(derivs: dict[str, dict]) -> list[str]:
    out = []
    for sym in ("BTCUSDT", "ETHUSDT"):
        d = derivs.get(sym) or {}
        if "funding" not in d:
            continue
        f = float(d["funding"])
        s = (f"{_base(sym)} funding on {d.get('source', 'the exchange')} is {f * 100:.4f}% per 8 hours "
             f"({'longs pay shorts' if f > 0 else 'shorts pay longs' if f < 0 else 'nobody pays'})")
        if d.get("oi_usd"):
            s += f"; open interest is {usd(float(d['oi_usd']))}"
            if isinstance(d.get("oi_chg_24h"), (int, float)):
                c = d["oi_chg_24h"] * 100
                s += f", {'up' if c >= 0 else 'down'} {abs(c):.1f}% in 24 hours"
        out.append(s + ".")
        lq = d.get("liquidations") or {}
        if lq.get("count"):
            lo, sh = float(lq.get("long_24h") or 0), float(lq.get("short_24h") or 0)
            if lo or sh:
                start = lq.get("from") or lq.get("oldest")
                since = f" since {_hhmm(int(start))}" if start else ""
                out.append(f"On OKX, at least {usd(lo)} of {_base(sym)} longs and {usd(sh)} of shorts were liquidated{since}.")
    return out


def build_note(whales: list[dict], board: list[dict], derivs: dict[str, dict], now: int, started: int) -> dict:
    since = max(now - DAY_MS, started)
    w, counts = whale_lines(whales, now, since)
    lines = w + board_lines(board) + derivs_lines(derivs)
    hours = max(0, round((now - since) / 3_600_000, 1))
    return {
        "date": time.strftime("%Y-%m-%d", time.gmtime(now / 1000)),
        "time": now, "since": since, "hours": hours, "lines": lines, "counts": counts,
        "partial": since > now - DAY_MS,
        "empty": not lines,
        "note": "Data, not advice. Built only from what this server saw and fetched; anything missing is left out.",
    }
