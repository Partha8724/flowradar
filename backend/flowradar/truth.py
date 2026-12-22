"""Truth Check: read a pasted trading tip and say what its numbers really mean.

- parse_tip: coin, side, entry, targets, stop and leverage from messy chat text. The visitor sees and can correct them.
- luck: every start in the coin's recent history traded with the same target and stop, as if picked at random. A small
  target with a far stop wins often by luck alone, so its win rate proves nothing.
- past: for a tip that was posted earlier, what the price really did next.
It judges the numbers of a tip, never a person or a channel, and never says "buy" or "sell".
"""
from __future__ import annotations

import math
import re
from typing import Any, Iterable

COST = 0.0015  # fee + slippage per side, as everywhere on FlowRadar
MAINT = 0.005  # exchanges close a position a little before all of its margin is gone (about 0.5% on big coins)
NAMES = {"bitcoin": "BTC", "ethereum": "ETH", "solana": "SOL", "ripple": "XRP", "dogecoin": "DOGE", "cardano": "ADA", "litecoin": "LTC"}
WORDS = {"BUY", "SELL", "LONG", "SHORT", "NOW", "ONE", "NOT", "AND", "THE", "FOR", "ALL", "TARGET", "TARGETS", "STOP", "LOSS", "ENTRY", "TAKE", "PROFIT",
         "FREE", "VIP", "GAS", "HOT", "WIN", "MOVE", "SAFE", "FUN", "BANK", "SPOT", "FUTURES", "CROSS", "SIGNAL", "ZONE", "USDT", "USD", "PERP", "CMP",
         "RISK", "HIGH", "LOW", "NEW", "TRADE", "CALL", "HOLD", "LEVERAGE", "MARKET", "LIMIT", "PRICE", "SURE", "JOIN", "OPEN"}
HYPE = re.compile(r"guarant|100\s*%|sure\s*-?\s*shot|no\s+loss\b|risk\s*-?\s*free|double\s+your|can'?t\s+lose|insider|confirmed\s+profit|fixed\s+profit", re.I)
NUM = r"\d[\d,]*(?:\.\d+)?"
KEYS = [("stop", r"stop\s*-?\s*loss(?:es)?|stoploss|\bstop\b|\bs\s?/?l\b"),
        ("target", r"take\s*-?\s*profits?|\btargets?\b|\btgts?\b|\bt/?ps?(?=\s?\d?\b)|\btps?\d(?=\W)"),
        ("lev", r"\bleverage\b|\blev\b"),
        ("entry", r"\bentry\b|\bentries\b|\benter\b|\bbuy(?:ing)?\b|\bsell\b|\blong\b|\bshort\b|\bcmp\b|\bprice\b|@|\bat\b|\baround\b|\bnear\b")]
KEY_RE = re.compile("|".join(f"(?P<{k}>{p})" for k, p in KEYS), re.I)


def _val(s: str, k: str = "") -> float:
    return float(s.replace(",", "")) * (1000 if k else 1)


def _numbers(s: str) -> list[tuple[float, bool]]:
    """(value, is_percent) for every price in a piece of text; list numbers like "1)" are skipped."""
    out = []
    for m in re.finditer(rf"({NUM})\s*(k\b)?\s*(%)?", s, re.I):
        rest = s[m.end():m.end() + 1]
        if rest == ")" and len(m[1]) <= 2:
            continue
        v = _val(m[1].rstrip(","), m[2] or "")
        if v > 0:
            out.append((v, bool(m[3])))
    return out


def parse_tip(text: str, bases: Iterable[str] = ()) -> dict:
    """What the text says; missing parts are None or empty. Never guesses a price that is not there."""
    known = set(bases)
    t = (text or "")[:2000]
    t = re.sub(r"\[?\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4},?\s*(?:\d{1,2}:\d{2}(?::\d{2})?\s*(?:[ap]\.?m\.?)?)?\]?", " ", t, flags=re.I)  # chat dates
    t = re.sub(r"\b\d{1,2}:\d{2}(?::\d{2})?\s*(?:[ap]\.?m\.?)?\b", " ", t, flags=re.I)
    lev = re.search(r"(?<![\w.])(\d{1,3})\s*x\b|\bx\s*(\d{1,3})\b|\blev(?:erage)?\s*[:=-]?\s*(?:cross|isolated)?\s*(\d{1,3})\b", t, re.I)
    leverage = int(next(g for g in lev.groups() if g)) if lev else None
    if lev:
        t = t[:lev.start()] + " " + t[lev.end():]

    symbol = None
    m = re.search(r"\b(\d{0,7}[A-Z][A-Z0-9]{0,11})\s*[/\-_ ]?\s*(?:USDT|USDC|BUSD|USD)\b(?:\.P)?", t, re.I)
    if m and m[1].upper() not in WORDS:
        symbol = m[1].upper()
    if not symbol:
        tags = [x.upper().removesuffix("USDT") for x in re.findall(r"[#$]([A-Za-z][A-Za-z0-9]{1,11})", t)]
        symbol = next((x for x in tags if x in known), None) or next((x for x in tags if x not in WORDS and not known), None)
    if not symbol:
        symbol = next((v for k, v in NAMES.items() if re.search(rf"\b{k}\b", t, re.I)), None)
    if not symbol:
        symbol = next((x for x in re.findall(r"\b[A-Z][A-Z0-9]{1,11}\b", t) if x in known and x not in WORDS), None)
    if not symbol:
        symbol = next((x.upper() for x in re.findall(r"\b(?:btc|eth|sol|xrp|bnb|doge|ada|ltc|link|avax|trx|sui|pepe|shib|dot|ton)\b", t, re.I)), None)
    body = re.sub(r"[#$]?\b\d{0,7}[A-Za-z][A-Za-z0-9]{0,11}\s*[/\-_]?\s*(?:USDT|USDC|BUSD|USD)\b", " ", t, count=1, flags=re.I) if symbol else t
    body = re.sub(r"\b\d{1,3}\s?(?:m|min|h|hr|d)\b", " ", body, flags=re.I)  # timeframes

    s = re.search(r"\b(long|short)\b", body, re.I) or re.search(r"\b(buy|sell)\b", body, re.I)
    side = None if not s else "long" if s[1].lower() in ("long", "buy") else "short"

    parts: dict[str, list[tuple[float, bool]]] = {"entry": [], "target": [], "stop": [], "lev": []}
    zone = False
    marks = list(KEY_RE.finditer(body))
    for i, k in enumerate(marks):
        kind = str(k.lastgroup)
        seg = body[k.end():marks[i + 1].start() if i + 1 < len(marks) else len(body)]
        if kind == "target":  # "TP1: 155", "Target 2 - 160": the index is not a price
            seg = re.sub(r"^\s*#?\d{1,2}\s*(?:[:=)\-]|(?=\s+[$]?\d))", " ", seg)
        nums = _numbers(seg)
        if kind == "entry" and not parts["entry"]:
            zone = len(nums) > 1 and bool(re.search(rf"{NUM}\s*k?\s*(?:-|–|—|to|~)\s*[$]?{NUM}", seg, re.I))
        if kind == "entry" and parts["entry"]:
            continue
        parts[kind] += nums
    prices = [v for v, p in parts["entry"] if not p]
    entry = (prices[0] + prices[1]) / 2 if zone and len(prices) > 1 else prices[0] if prices else None

    def real(x: tuple[float, bool], up: bool) -> float | None:
        if not x[1]:
            return x[0]
        return entry * (1 + (x[0] if up else -x[0]) / 100) if entry and side else None

    stop = next((v for v in (real(x, side == "short") for x in parts["stop"][:1]) if v), None)
    targets = [v for v in (real(x, side != "short") for x in parts["target"]) if v]
    if side is None and targets and (entry or stop):
        side = "long" if targets[0] > (entry or stop or 0) else "short"
    return {"symbol": f"{symbol}USDT" if symbol else None, "side": side, "entry": entry, "targets": targets[:6], "stop": stop,
            "leverage": leverage if leverage and leverage <= 200 else None, "hype": bool(HYPE.search(text or ""))}


def clean_tip(b: dict) -> dict:
    """The fields after the visitor checked them."""
    def num(v: Any) -> float | None:
        if v in (None, ""):
            return None
        try:
            x = float(str(v).replace(",", ""))
        except ValueError:
            raise ValueError("Use numbers only for the prices.") from None
        if not math.isfinite(x) or not 0 < x < 1e9:
            raise ValueError("Use prices above zero.")
        return x
    sym = re.sub(r"[^A-Z0-9]", "", str(b.get("symbol") or "").upper())
    if sym and not sym.endswith("USDT"):
        sym += "USDT"
    ts = b.get("targets") if isinstance(b.get("targets"), list) else [b.get("targets")]
    lev = num(b.get("leverage"))
    if lev and not 1 <= lev <= 200:
        raise ValueError("Leverage must be between 1 and 200.")
    return {"symbol": sym or None, "side": b.get("side") if b.get("side") in ("long", "short") else None, "entry": num(b.get("entry")),
            "targets": [x for x in (num(v) for v in (ts or [])[:6]) if x], "stop": num(b.get("stop")), "leverage": lev, "hype": bool(b.get("hype"))}


def missing(tip: dict) -> list[str]:
    return [k for k in ("symbol", "side", "targets", "stop") if not tip[k]]


def fits(tip: dict, entry: float) -> None:
    up = tip["side"] == "long"
    tip["targets"].sort(reverse=not up)
    if (tip["stop"] >= entry) == up:
        raise ValueError(f"For a {'buy' if up else 'sell'}, the stop-loss must be {'below' if up else 'above'} the entry price ({entry:,.8g}). Check the numbers.")
    if (tip["targets"][0] <= entry) == up:
        raise ValueError(f"For a {'buy' if up else 'sell'}, the target must be {'above' if up else 'below'} the entry price ({entry:,.8g}). Check the numbers.")
    if abs(tip["targets"][0] / entry - 1) > 5 or tip["stop"] / entry > 6:
        raise ValueError("The prices are too far apart. Check the numbers.")


def median_range(rows: list[list[float]]) -> float:
    r = sorted((x[2] - x[3]) / x[4] for x in rows if x[4] > 0)
    return r[len(r) // 2] if r else 0.0


def pick_tf(hour_range: float, tp: float, sl: float) -> str:
    """The biggest candle that is still clearly smaller than the closer of target and stop."""
    d = min(tp, sl)
    return "4h" if d >= 2.6 * hour_range else "1h" if d >= 1.3 * hour_range else "15m"


def _trend_at(pref: list[float], c: list[float], i: int, n: int = 50) -> bool | None:
    """Was the last close before candle i above its n-candle average?"""
    return None if i < n else c[i - 1] > (pref[i] - pref[i - n]) / n


def luck(rows: list[list[float]], up: bool, tp: float, sl: float) -> dict:
    """Trade every start in history with this target and stop (fractions of the entry). A candle that touches both = a loss."""
    O, H, L, C = ([x[k] for x in rows] for k in (1, 2, 3, 4))
    n = len(rows)
    wait = min(600, n // 3)
    pref = [0.0]
    for x in C:
        pref.append(pref[-1] + x)
    now = _trend_at(pref, C, n)
    wins = losses = neither = sw = sl_ = 0
    total = 0.0
    for i in range(0, n - wait):
        e = O[i]
        good, bad = (e * (1 + tp), e * (1 - sl)) if up else (e * (1 - tp), e * (1 + sl))
        res = 0
        for j in range(i, i + wait):
            if (L[j] <= bad) if up else (H[j] >= bad):
                res = -1
                break
            if (H[j] >= good) if up else (L[j] <= good):
                res = 1
                break
        same = _trend_at(pref, C, i) == now
        if res > 0:
            wins += 1
            sw += same
            total += tp
        elif res < 0:
            losses += 1
            sl_ += same
            total -= sl
        else:
            neither += 1
            total += (C[i + wait - 1] / e - 1) * (1 if up else -1)
    k, done = wins + losses + neither, wins + losses
    out = {"win": round(wins / done, 4) if done else None, "moments": k, "neither": neither,
           "avg": round(total / k - 2 * COST, 5) if k else None,
           "need": round((sl + 2 * COST) / (tp + sl), 4), "coin": round(sl / (tp + sl), 4),
           "from": int(rows[0][0]) if rows else None, "to": int(rows[-1][0]) if rows else None, "similar": None}
    if sw + sl_ >= 50 and now is not None:
        out["similar"] = {"win": round(sw / (sw + sl_), 4), "moments": sw + sl_, "above": now}
    return out


def past(rows: list[list[float]], tip: dict, liq: float | None) -> dict:
    """What happened after a tip was posted. rows = closed candles from that moment on."""
    up, entry, stop, ts = tip["side"] == "long", tip["entry"], tip["stop"], tip["targets"]
    fill = next((i for i, r in enumerate(rows) if r[3] <= entry <= r[2]), None)
    if fill is None:
        return {"result": "never", "last": rows[-1][4]}
    out: dict[str, Any] = {"result": "open", "filled": int(rows[fill][0]), "hit": 0, "last": rows[-1][4]}
    end = stop if liq is None else max(stop, liq) if up else min(stop, liq)  # whichever comes first
    for i in range(fill, len(rows)):
        t, _, h, lo, _ = rows[i][:5]
        if (lo <= end) if up else (h >= end):
            if not out["hit"]:
                out.update(result="liquidated" if liq is not None and end == liq and end != stop else "stop", time=int(t))
            out["ended"] = True
            break
        if i == fill:
            continue  # inside the entry candle nobody can tell if the target came after the entry
        while out["hit"] < len(ts) and ((h >= ts[out["hit"]]) if up else (lo <= ts[out["hit"]])):
            out["hit"] += 1
            if out["hit"] == 1:
                out.update(result="target", time=int(t))
        if out["hit"] == len(ts):
            break
    sign = 1 if up else -1
    px = {"target": ts[0], "stop": stop, "open": rows[-1][4], "liquidated": liq}[out["result"]]
    out["move"] = round((px / entry - 1) * sign, 5)
    return out


def liquidation(entry: float, up: bool, leverage: float | None) -> float | None:
    """About where the exchange closes the trade (isolated margin). None without leverage."""
    if not leverage or leverage <= 1:
        return None
    room = max(0.0005, 1 / leverage - MAINT)
    return entry * (1 - room if up else 1 + room)


def headline(tip: dict, lk: dict, liq_first: bool) -> dict:
    if tip["hype"]:
        return {"tone": "down", "text": "Nobody can promise a profit. A tip that does is a warning sign."}
    if liq_first:
        return {"tone": "down", "text": f"At {tip['leverage']:g}x the exchange closes this trade before its own stop-loss."}
    if lk["coin"] >= 0.65:
        return {"tone": "warn", "text": f"Easy to win, easy to lose it all back. Luck alone wins about {round(100 * (lk['win'] if lk['win'] is not None else lk['coin']))}%."}
    if lk["coin"] <= 0.25 and lk["win"] is not None and lk["win"] < 0.4:
        return {"tone": "warn", "text": f"A far target. In the past only {round(100 * lk['win'])}% of tries reached it before the stop."}
    return {"tone": "plain", "text": "The numbers look normal. That does not mean it will win."}
