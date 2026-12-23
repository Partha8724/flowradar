"""Chart school: everything a beginner needs to read a live chart, found automatically on real candles.

- Candle patterns (hammer, engulfing, morning star ...), on closed candles only, each with how it did after on this
  coin before (the price 5 candles later), so nobody learns a pattern as a sure thing.
- Support and resistance (swing highs and lows), demand and supply zones, fair value gaps: the same rules the
  Signals page uses (signals.structures).
- Liquidity finder: where stop orders and liquidations probably wait, as a heat scale per price band.
  It is an ESTIMATE built from public candles:
    * stop pools: just above swing highs and below swing lows the price has not taken yet (equal highs/lows count more)
    * liquidation levels: long and short positions opened on high-volume candles at 10x, 25x, 50x and 100x would be
      closed by the exchange about 1/leverage away; levels the price already crossed are gone
    * traded volume: prices where a lot changed hands (high-volume areas)
"""
from __future__ import annotations

import math

from .signals import Struct, atr_list, levels_at, structures

AFTER = 5  # candles after a pattern used to check what happened next
# leverage -> share of traders assumed at it (an estimate, used only to weight the liquidation levels)
LEVERAGE = ((10, 0.35), (25, 0.30), (50, 0.20), (100, 0.15))
MAINT = 0.005  # maintenance margin (0.5%): liquidation comes a little before the full 1/leverage move

# key -> (name, side, one-line meaning for beginners)
PATTERNS: dict[str, tuple[str, str, str]] = {
    "hammer": ("Hammer", "bull", "Sellers pushed the price down, but buyers pushed it back up before the close. After a fall, it can mean the fall is tiring."),
    "hanging_man": ("Hanging man", "bear", "Same shape as a hammer, but after a rise: sellers showed up during the candle. A warning that the rise may be tiring."),
    "inverted_hammer": ("Inverted hammer", "bull", "After a fall, buyers tried to push up and were pushed back, but sellers did not go lower. An early hint of a turn up."),
    "shooting_star": ("Shooting star", "bear", "After a rise, buyers pushed up and sellers threw the price back down. A hint that the rise may be ending."),
    "doji": ("Doji", "neutral", "Open and close almost the same: buyers and sellers are even. Indecision; the next candle matters more."),
    "bull_engulfing": ("Bullish engulfing", "bull", "A green candle whose body covers the whole red body before it: buyers took over."),
    "bear_engulfing": ("Bearish engulfing", "bear", "A red candle whose body covers the whole green body before it: sellers took over."),
    "morning_star": ("Morning star", "bull", "Three candles: a big red one, a small pause, then a strong green one. A classic turn up after a fall."),
    "evening_star": ("Evening star", "bear", "Three candles: a big green one, a small pause, then a strong red one. A classic turn down after a rise."),
    "three_soldiers": ("Three white soldiers", "bull", "Three strong green candles in a row, each closing higher: steady buying."),
    "three_crows": ("Three black crows", "bear", "Three strong red candles in a row, each closing lower: steady selling."),
    "bull_marubozu": ("Green marubozu", "bull", "A big green candle with almost no wicks: buyers were in control from open to close."),
    "bear_marubozu": ("Red marubozu", "bear", "A big red candle with almost no wicks: sellers were in control from open to close."),
    "inside_bar": ("Inside bar", "neutral", "The whole candle sits inside the one before: the market is pausing. A breakout of its high or low often follows."),
    "tweezer_bottom": ("Tweezer bottom", "bull", "Two candles with the same low, red then green: the price was refused twice at that level."),
    "tweezer_top": ("Tweezer top", "bear", "Two candles with the same high, green then red: the price was refused twice at that level."),
}

STRUCT_INFO = {
    "R": ("Resistance", "A price where the coin turned down before. Sellers often wait there, so the price may stall or turn again."),
    "S": ("Support", "A price where the coin turned up before. Buyers often wait there, so the price may bounce again."),
    "DZ": ("Demand zone", "A quiet area right before a strong move up. Unfilled buy orders may still wait there."),
    "SZ": ("Supply zone", "A quiet area right before a strong move down. Unfilled sell orders may still wait there."),
    "BFVG": ("Bullish fair value gap", "A fast move up left a price range with almost no trading. Prices often come back to fill such gaps."),
    "SFVG": ("Bearish fair value gap", "A fast move down left a price range with almost no trading. Prices often come back to fill such gaps."),
}


def _trend(c: list[float], a: list[float], i: int) -> str:
    """'up' / 'down' / 'flat': the move over the 6 candles before candle i, measured in ATRs."""
    if i < 6:
        return "flat"
    d = c[i - 1] - c[i - 6]
    if d > a[i] * 1.0:
        return "up"
    if d < -a[i] * 1.0:
        return "down"
    return "flat"


def detect_patterns(cs: list[list[float]], a: list[float] | None = None) -> list[dict]:
    """One pattern (the strongest) per closed candle. cs rows: [t, o, h, l, c, ...]."""
    o = [x[1] for x in cs]
    h = [x[2] for x in cs]
    l = [x[3] for x in cs]
    c = [x[4] for x in cs]
    a = a or atr_list(h, l, c)
    out: list[dict] = []
    for i in range(2, len(cs)):
        rng = h[i] - l[i]
        if rng <= 0 or a[i] <= 0:
            continue
        body = abs(c[i] - o[i])
        up_w = h[i] - max(o[i], c[i])
        lo_w = min(o[i], c[i]) - l[i]
        green, red = c[i] > o[i], c[i] < o[i]
        pb = abs(c[i - 1] - o[i - 1])
        pgreen, pred = c[i - 1] > o[i - 1], c[i - 1] < o[i - 1]
        tr = _trend(c, a, i)
        key = None
        # three-candle patterns first (strongest), then two-candle, then one-candle
        b2 = abs(c[i - 2] - o[i - 2])
        if c[i - 2] < o[i - 2] and b2 >= 0.6 * a[i] and pb <= 0.35 * b2 and green and body >= 0.5 * b2 and c[i] > (o[i - 2] + c[i - 2]) / 2 and tr == "down":
            key = "morning_star"
        elif c[i - 2] > o[i - 2] and b2 >= 0.6 * a[i] and pb <= 0.35 * b2 and red and body >= 0.5 * b2 and c[i] < (o[i - 2] + c[i - 2]) / 2 and tr == "up":
            key = "evening_star"
        elif all(c[j] > o[j] and abs(c[j] - o[j]) >= 0.5 * a[j] for j in (i - 2, i - 1, i)) and c[i] > c[i - 1] > c[i - 2]:
            key = "three_soldiers"
        elif all(c[j] < o[j] and abs(c[j] - o[j]) >= 0.5 * a[j] for j in (i - 2, i - 1, i)) and c[i] < c[i - 1] < c[i - 2]:
            key = "three_crows"
        elif pred and green and o[i] <= c[i - 1] and c[i] >= o[i - 1] and body > 1.2 * pb and pb >= 0.3 * a[i] and body >= 0.7 * a[i] and tr != "up":
            key = "bull_engulfing"
        elif pgreen and red and o[i] >= c[i - 1] and c[i] <= o[i - 1] and body > 1.2 * pb and pb >= 0.3 * a[i] and body >= 0.7 * a[i] and tr != "down":
            key = "bear_engulfing"
        elif pred and green and abs(l[i] - l[i - 1]) <= 0.05 * a[i] and tr == "down" and pb >= 0.4 * a[i] and body >= 0.4 * a[i]:
            key = "tweezer_bottom"
        elif pgreen and red and abs(h[i] - h[i - 1]) <= 0.05 * a[i] and tr == "up" and pb >= 0.4 * a[i] and body >= 0.4 * a[i]:
            key = "tweezer_top"
        elif body >= 0.85 * rng and rng >= 1.2 * a[i]:
            key = "bull_marubozu" if green else "bear_marubozu"
        elif lo_w >= 2 * body and up_w <= max(body, 0.1 * rng) and rng >= 0.6 * a[i] and tr in ("down", "up"):
            key = "hammer" if tr == "down" else "hanging_man"
        elif up_w >= 2 * body and lo_w <= max(body, 0.1 * rng) and rng >= 0.6 * a[i] and tr in ("down", "up"):
            key = "inverted_hammer" if tr == "down" else "shooting_star"
        elif body <= 0.08 * rng and rng >= 0.5 * a[i]:
            key = "doji"
        elif h[i] < h[i - 1] and l[i] > l[i - 1] and (h[i - 1] - l[i - 1]) >= 1.6 * a[i] and rng <= 0.5 * (h[i - 1] - l[i - 1]):
            key = "inside_bar"
        if key:
            name, side, _ = PATTERNS[key]
            out.append({"i": i, "t": int(cs[i][0]), "key": key, "name": name, "side": side,
                        "price": h[i] if side == "bear" else l[i]})
    return out


def pattern_record(cs: list[list[float]], found: list[dict]) -> dict[str, dict]:
    """For each pattern: how often the price moved its way AFTER candles later (bull: higher, bear: lower), and the average move."""
    c = [x[4] for x in cs]
    rec: dict[str, dict] = {}
    for p in found:
        j = p["i"] + AFTER
        if j >= len(c):
            continue
        mv = c[j] / c[p["i"]] - 1
        r = rec.setdefault(p["key"], {"n": 0, "right": 0, "sum": 0.0})
        r["n"] += 1
        if p["side"] == "bull":
            r["right"] += int(mv > 0)
        elif p["side"] == "bear":
            r["right"] += int(mv < 0)
        r["sum"] += mv
    return {k: {"cases": v["n"], "right": v["right"], "avg_move": round(v["sum"] / v["n"], 5) if v["n"] else 0.0} for k, v in rec.items()}


def liquidity(cs: list[list[float]], st: list[Struct], a: list[float], bands: int = 60) -> dict:
    """Estimated liquidity per price band around the current price (0..1 per layer), plus the strongest bands."""
    n = len(cs)
    if n < 20:
        return {"bands": [], "top": []}
    h = [x[2] for x in cs]
    l = [x[3] for x in cs]
    c = [x[4] for x in cs]
    qv = [float(x[6]) if len(x) > 6 else float(x[5]) * x[4] for x in cs]
    px = c[-1]
    lo_p, hi_p = min(l[-200:]), max(h[-200:])
    span = max(hi_p - lo_p, px * 0.02)
    lo_p, hi_p = max(px - span * 0.9, 0.0) , px + span * 0.9
    step = (hi_p - lo_p) / bands
    stops = [0.0] * bands
    liq_l = [0.0] * bands
    liq_s = [0.0] * bands
    vol = [0.0] * bands

    def b(p: float) -> int | None:
        k = int((p - lo_p) / step)
        return k if 0 <= k < bands else None

    # highest high / lowest low AFTER each candle (to know what the price already took)
    suf_hi, suf_lo = [0.0] * n, [0.0] * n
    mh, ml = -math.inf, math.inf
    for i in range(n - 1, -1, -1):
        suf_hi[i], suf_lo[i] = mh, ml
        mh, ml = max(mh, h[i]), min(ml, l[i])
    # 1) stop pools beyond swing highs / lows the price has not run yet
    swings = [s for s in st if s.kind in ("R", "S") and s.born < n]
    for s in swings:
        i = max(0, s.born - 3)  # the swing candle (known 3 candles later)
        # equal highs / lows land in the same band and add up there (a known pool of stops), newer swings count more
        if s.kind == "R" and suf_hi[i] <= s.lo:
            k = b(s.lo + 0.1 * a[-1])
            if k is not None:
                stops[k] += 0.5 + 0.5 * math.exp(-(n - i) / 150)
        if s.kind == "S" and suf_lo[i] >= s.lo:
            k = b(s.lo - 0.1 * a[-1])
            if k is not None:
                stops[k] += 0.5 + 0.5 * math.exp(-(n - i) / 150)
    stops = [math.sqrt(x) for x in stops]  # more equal swings = more stops, but one crowded level must not hide the rest
    # 2) estimated liquidation levels of positions opened on each candle, weighted by its traded money
    for i in range(max(0, n - 300), n):
        e = c[i]
        for lev, w in LEVERAGE:
            ll = e * (1 - 1 / lev + MAINT)
            sl = e * (1 + 1 / lev - MAINT)
            if suf_lo[i] > ll:  # longs not liquidated yet
                k = b(ll)
                if k is not None:
                    liq_l[k] += qv[i] * w
            if suf_hi[i] < sl:  # shorts not liquidated yet
                k = b(sl)
                if k is not None:
                    liq_s[k] += qv[i] * w
    # 3) traded volume by price (high-volume areas)
    for i in range(max(0, n - 300), n):
        k = b((h[i] + l[i] + c[i]) / 3)
        if k is not None:
            vol[k] += qv[i]

    def norm(xs: list[float]) -> list[float]:
        m = max(xs) or 1.0
        return [round(x / m, 3) for x in xs]

    stops_n, ll_n, ls_n, vol_n = norm(stops), norm(liq_l), norm(liq_s), norm(vol)
    total = [0.4 * s + 0.4 * max(x, y) + 0.2 * v for s, x, y, v in zip(stops_n, ll_n, ls_n, vol_n)]
    total_n = norm(total)
    # vol_usd is a real number (money traded at these prices in the last 300 candles); the stop and liquidation
    # layers are estimates, so they stay a 0..1 heat, never a dollar amount
    rows = [{"lo": lo_p + k * step, "hi": lo_p + (k + 1) * step, "score": total_n[k], "stops": stops_n[k],
             "liq_long": ll_n[k], "liq_short": ls_n[k], "volume": vol_n[k], "vol_usd": round(vol[k])} for k in range(bands)]

    def why(r: dict) -> str:
        parts = []
        if r["stops"] >= 0.4:
            parts.append("stop orders beyond an untouched " + ("high" if r["lo"] > px else "low"))
        if max(r["liq_long"], r["liq_short"]) >= 0.4:
            parts.append(("long" if r["liq_long"] >= r["liq_short"] else "short") + " liquidation levels")
        if r["volume"] >= 0.5:
            parts.append("a lot of past trading")
        return ", ".join(parts) or "a mix of smaller sources"

    above = sorted((r for r in rows if r["lo"] > px), key=lambda r: -r["score"])[:2]
    below = sorted((r for r in rows if r["hi"] < px), key=lambda r: -r["score"])[:2]
    top = [{"lo": r["lo"], "hi": r["hi"], "score": r["score"], "where": "above" if r["lo"] > px else "below", "why": why(r),
            "vol_usd": r["vol_usd"]}
           for r in above + below if r["score"] >= 0.3]
    return {"bands": rows, "top": top, "price": px}


def sma(xs: list[float], n: int) -> list[float | None]:
    out: list[float | None] = []
    run = 0.0
    for i, x in enumerate(xs):
        run += x
        if i >= n:
            run -= xs[i - n]
        out.append(run / n if i >= n - 1 else None)
    return out


def ema(xs: list[float], n: int) -> list[float | None]:
    """Exponential moving average, started from the SMA of the first n closes."""
    out: list[float | None] = [None] * len(xs)
    if len(xs) < n:
        return out
    k = 2 / (n + 1)
    v = sum(xs[:n]) / n
    out[n - 1] = v
    for i in range(n, len(xs)):
        v = xs[i] * k + v * (1 - k)
        out[i] = v
    return out


def rsi(xs: list[float], n: int = 14) -> list[float | None]:
    """Wilder's RSI (0..100)."""
    out: list[float | None] = [None] * len(xs)
    if len(xs) <= n:
        return out
    gain = sum(max(xs[i] - xs[i - 1], 0.0) for i in range(1, n + 1)) / n
    loss = sum(max(xs[i - 1] - xs[i], 0.0) for i in range(1, n + 1)) / n
    out[n] = 100.0 if loss == 0 else 100 - 100 / (1 + gain / loss)
    for i in range(n + 1, len(xs)):
        d = xs[i] - xs[i - 1]
        gain = (gain * (n - 1) + max(d, 0.0)) / n
        loss = (loss * (n - 1) + max(-d, 0.0)) / n
        out[i] = 100.0 if loss == 0 else 100 - 100 / (1 + gain / loss)
    return out


def _cross(a: list[float | None], b: list[float | None], within: int) -> tuple[str, int] | None:
    """Last time a crossed b in the final `within` candles: ("up" | "down", candles ago)."""
    n = len(a)
    for i in range(n - 1, max(0, n - within) - 1, -1):
        if i < 1 or None in (a[i], b[i], a[i - 1], b[i - 1]):
            continue
        if a[i - 1] <= b[i - 1] and a[i] > b[i]:  # type: ignore[operator]
            return "up", n - 1 - i
        if a[i - 1] >= b[i - 1] and a[i] < b[i]:  # type: ignore[operator]
            return "down", n - 1 - i
    return None


def indicators(closed: list[list[float]], first: int) -> dict:
    """EMA 20, EMA 50, SMA 200 and RSI 14 on closed candles (series for the shown part), plus a plain reading of them now."""
    c = [x[4] for x in closed]
    e20, e50, s200, r = ema(c, 20), ema(c, 50), sma(c, 200), rsi(c)
    rnd = lambda v: None if v is None else round(v, 8)  # noqa: E731
    now: dict = {"rsi": None if r[-1] is None else round(r[-1], 1), "price": c[-1]}
    for k, v in (("ema20", e20), ("ema50", e50), ("sma200", s200)):
        now[k] = rnd(v[-1])
    x = _cross(e20, e50, 30)
    now["ema_cross"] = {"dir": x[0], "ago": x[1]} if x else None
    x = _cross(sma(c, 50), s200, 60)
    now["big_cross"] = {"dir": x[0], "ago": x[1]} if x else None  # golden cross / death cross (SMA 50 vs SMA 200)
    return {"ema20": [rnd(v) for v in e20[first:]], "ema50": [rnd(v) for v in e50[first:]], "sma200": [rnd(v) for v in s200[first:]],
            "rsi": [None if v is None else round(v, 1) for v in r[first:]], "now": now}


def order_blocks(o: list[float], h: list[float], l: list[float], c: list[float], a: list[float], back: int = 20) -> list[Struct]:
    """Order blocks: the last candle of the other colour before a strong move that closes beyond the high (or low) of the
    `back` candles before it. The block is that whole candle. It is gone once a candle closes through it."""
    n = len(c)
    out: list[Struct] = []
    seen: set[int] = set()
    for i in range(back + 1, n):
        top, bot = max(h[i - back:i]), min(l[i - back:i])
        up, down = c[i] > top, c[i] < bot
        if not up and not down:
            continue
        j = next((k for k in range(i - 1, i - 7, -1) if ((c[k] < o[k]) if up else (c[k] > o[k]))), None)
        if j is None or j in seen or ((c[i] - l[j]) if up else (h[j] - c[i])) < 1.8 * a[j]:
            continue
        seen.add(j)
        s = Struct("BOB" if up else "SOB", l[j], h[j], i, n)
        s.at = j  # type: ignore[attr-defined]
        s.dead = next((t for t in range(i + 1, n) if ((c[t] < s.lo) if up else (c[t] > s.hi))), n)
        out.append(s)
    return out


def nearest(zones: list[dict], px: float, each: int) -> list[dict]:
    """The closest zones above and below the price (a zone the price is inside counts as the closest of its side)."""
    mid = lambda z: (z["lo"] + z["hi"]) / 2  # noqa: E731
    above, below = [z for z in zones if mid(z) >= px], [z for z in zones if mid(z) < px]
    return sorted(above, key=lambda z: mid(z) - px)[:each] + sorted(below, key=lambda z: px - mid(z))[:each]


def analyze(closed: list[list[float]], show: int = 200) -> dict:
    """Everything the chart school page draws, from closed candles (oldest first). The live forming candle is added by the caller."""
    o = [x[1] for x in closed]
    h = [x[2] for x in closed]
    l = [x[3] for x in closed]
    c = [x[4] for x in closed]
    n = len(closed)
    if n < 30:
        return {"candles": closed, "patterns": [], "record": {}, "support": [], "resistance": [], "zones": [], "gaps": [], "blocks": [], "liquidity": {"bands": [], "top": []}, "ind": None}
    a = atr_list(h, l, c)
    st = structures(h, l, o, c, a)
    found = detect_patterns(closed, a)
    record = pattern_record(closed, found)
    first = max(0, n - show)
    res, sup = levels_at(st, n - 1, a[-1], window=show)
    px = c[-1]
    zones = [{"kind": s.kind, "lo": s.lo, "hi": s.hi, "t": int(closed[max(0, s.born - 3)][0])}
             for s in st if s.kind in ("DZ", "SZ") and s.dead >= n and s.born >= first]
    gaps = [{"kind": s.kind, "lo": s.lo, "hi": s.hi, "t": int(closed[max(0, s.born - 2)][0])}
            for s in st if s.kind in ("BFVG", "SFVG") and s.dead >= n and s.born >= first]
    blocks = [{"kind": s.kind, "lo": s.lo, "hi": s.hi, "t": int(closed[s.at][0])} for s in order_blocks(o, h, l, c, a)  # type: ignore[attr-defined]
              if s.dead >= n and s.at >= first]
    blocks = nearest(blocks, px, 2)
    # nearest few of each, so the chart stays readable
    zones = sorted(zones, key=lambda z: abs((z["lo"] + z["hi"]) / 2 - px))[:3]
    gaps = sorted(gaps, key=lambda z: abs((z["lo"] + z["hi"]) / 2 - px))[:2]
    res = sorted((r for r in res if r > px), key=lambda r: r - px)[:2]
    sup = sorted((s for s in sup if s < px), key=lambda s: px - s)[:2]
    return {
        "candles": closed[first:],
        "patterns": [p for p in found if p["i"] >= first],
        "record": record,
        "support": sup, "resistance": res, "zones": zones, "gaps": gaps, "blocks": blocks,
        "atr": a[-1],
        "liquidity": liquidity(closed, st, a),
        "ind": indicators(closed, first),
    }


# ---------- practice: "up or down next?" on real past candles ----------
PRACTICE_SHOW, PRACTICE_HIDE = 60, 10


def practice_round(closed: list[list[float]], rng, tries: int = 40) -> dict | None:  # type: ignore[no-untyped-def]
    """One random spot in real history: 60 candles to look at and the 10 that came next. Levels and patterns are found
    from the candles BEFORE the spot only, so the hints never know the answer. Spots where the price ended almost where
    it was (under half a normal candle) are skipped, because neither answer would be fair."""
    n = len(closed)
    lo, hi = 120, n - PRACTICE_HIDE
    if hi <= lo:
        return None
    for _ in range(tries):
        i = rng.randrange(lo, hi + 1)  # candles [0, i) are known
        past = closed[max(0, i - 300):i]
        o, h, l, c = ([x[k] for x in past] for k in (1, 2, 3, 4))
        a = atr_list(h, l, c)
        nxt = closed[i:i + PRACTICE_HIDE]
        px = c[-1]
        move = nxt[-1][4] - px
        if a[-1] <= 0 or abs(move) < 0.5 * a[-1]:
            continue
        res, sup = levels_at(structures(h, l, o, c, a), len(past) - 1, a[-1], window=200)
        res = sorted((r for r in res if r > px), key=lambda r: r - px)[:1]
        sup = sorted((s for s in sup if s < px), key=lambda s: px - s)[:1]
        hints = []
        tr = _trend(c + [px], a + [a[-1]], len(c))
        if tr != "flat":
            hints.append({"kind": "trend", "side": "bull" if tr == "up" else "bear"})
        if sup and px - sup[0] <= 1.2 * a[-1]:
            hints.append({"kind": "support", "side": "bull"})
        if res and res[0] - px <= 1.2 * a[-1]:
            hints.append({"kind": "resistance", "side": "bear"})
        for p in detect_patterns(past, a)[-2:]:
            if p["i"] >= len(past) - 2 and p["side"] != "neutral":
                hints.append({"kind": "pattern", "key": p["key"], "name": p["name"], "side": p["side"]})
        row = lambda r: [r[1], r[2], r[3], r[4]]  # noqa: E731
        return {"seen": [row(r) for r in past[-PRACTICE_SHOW:]], "next": [row(r) for r in nxt], "support": sup, "resistance": res,
                "up": move > 0, "move": round(move / px, 5), "at": int(past[-1][0]), "hints": hints}
    return None
