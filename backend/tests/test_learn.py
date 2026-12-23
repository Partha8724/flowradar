"""Chart school: patterns are found on clear examples, records are honest, liquidity sits beyond untouched highs/lows."""
from __future__ import annotations

from flowradar.learn import PATTERNS, analyze, detect_patterns, liquidity, pattern_record
from flowradar.signals import atr_list, structures


def _fall(n=12, start=100.0):
    rows, p = [], start
    for i in range(n):  # a steady fall: red candles, range 1.0
        rows.append([i * 3600_000, p, p + 0.2, p - 1.0, p - 0.8, 10.0, 1000.0, 0])
        p -= 0.8
    return rows, p


def test_hammer_after_a_fall():
    rows, p = _fall()
    rows.append([len(rows) * 3600_000, p, p + 0.05, p - 1.6, p + 0.1, 10.0, 1000.0, 0])  # long lower wick, small body
    found = detect_patterns(rows)
    assert found[-1]["key"] == "hammer" and found[-1]["side"] == "bull" and found[-1]["t"] == rows[-1][0]


def test_bullish_engulfing_after_a_fall():
    rows, p = _fall()
    last = rows[-1]
    rows.append([len(rows) * 3600_000, last[4] - 0.1, last[1] + 0.6, last[4] - 0.2, last[1] + 0.5, 10.0, 1000.0, 0])
    assert detect_patterns(rows)[-1]["key"] == "bull_engulfing"


def test_every_pattern_has_a_name_side_and_meaning():
    for k, (name, side, meaning) in PATTERNS.items():
        assert name and side in ("bull", "bear", "neutral") and len(meaning) > 30


def test_record_counts_what_happened_after():
    rows = [[i, 100.0, 101.0, 99.0, 100.0 + i, 1, 1, 0] for i in range(20)]  # rising after every candle
    rec = pattern_record(rows, [{"i": 2, "key": "hammer", "side": "bull"}, {"i": 3, "key": "shooting_star", "side": "bear"},
                                {"i": 18, "key": "hammer", "side": "bull"}])  # the last one has no 5 candles after it yet
    assert rec["hammer"]["cases"] == 1 and rec["hammer"]["right"] == 1
    assert rec["shooting_star"]["right"] == 0  # the price went up, the bear pattern was wrong


def test_liquidity_sits_beyond_an_untouched_high():
    rows = []
    for i in range(120):  # a range 95..105 with a clear swing high at 110 that the price never revisits
        hi = 110.0 if i == 40 else 105.0
        rows.append([i * 3600_000, 100.0, hi, 95.0, 100.0 + (1 if i % 2 else -1), 1.0, 1000.0, 0])
    h = [r[2] for r in rows]; l = [r[3] for r in rows]; o = [r[1] for r in rows]; c = [r[4] for r in rows]
    a = atr_list(h, l, c)
    liq = liquidity(rows, structures(h, l, o, c, a), a)
    near_110 = [b for b in liq["bands"] if 110.0 <= b["hi"] and b["lo"] <= 112.0]
    assert near_110 and max(b["stops"] for b in near_110) > 0  # stops wait just above the untouched 110 high
    assert all(b["stops"] == 0 for b in liq["bands"] if 106.5 < b["lo"] and b["hi"] < 109.5)  # nothing in empty space
    assert all(0 <= b["score"] <= 1 for b in liq["bands"])


def test_analyze_short_history_is_safe():
    rows, _ = _fall(10)
    d = analyze(rows)
    assert d["patterns"] == [] and d["liquidity"]["bands"] == []


def test_chart_school_access_by_plan():
    from flowradar.payments import DEFAULT_PLANS, FEATURES, Payments
    from test_payments import cfg_on
    assert FEATURES["learn"]["plan"] == "lite"
    assert "learn" in DEFAULT_PLANS["lite"]["features"] and "learn" in DEFAULT_PLANS["pro"]["features"]
    p = Payments(cfg_on())
    assert not p.access(None).has("learn")  # free: candle patterns and support / resistance only
    trial, _ = p.issue("trial", 3)
    assert p.access(trial).has("learn")
    lite, _ = p.issue("lite", 30)
    assert p.access(lite).has("learn")
    # a Lite license sold before Chart school existed lists only its old features: it still gets Chart school
    old = p.signer.sign("lic", {"id": "abc123", "plan": "lite", "exp": 4_000_000_000, "iat": 1, "f": ["data", "alerts"]})
    assert p.access(old).has("learn")


def test_liquidity_bands_carry_real_traded_dollars():
    rows = [[i * 3600_000, 100.0, 101.0, 99.0, 100.0 + (i % 3 - 1) * 0.2, 1.0, 5000.0, 0] for i in range(150)]
    h = [r[2] for r in rows]; l = [r[3] for r in rows]; o = [r[1] for r in rows]; c = [r[4] for r in rows]
    a = atr_list(h, l, c)
    liq = liquidity(rows, structures(h, l, o, c, a), a)
    total = sum(b["vol_usd"] for b in liq["bands"])
    assert 0 < total <= 300 * 5000  # at most the money of the last 300 candles, counted once each


def test_indicators_match_hand_math():
    from flowradar.learn import ema, rsi, sma
    xs = [1.0, 2.0, 3.0, 4.0, 5.0]
    assert sma(xs, 3) == [None, None, 2.0, 3.0, 4.0]
    e = ema(xs, 3)
    assert e[2] == 2.0 and abs(e[3] - 3.0) < 1e-9 and abs(e[4] - 4.0) < 1e-9  # k = 0.5 on a straight line
    up = [float(i) for i in range(30)]
    assert rsi(up)[-1] == 100.0  # only gains
    down = [float(30 - i) for i in range(30)]
    assert rsi(down)[-1] == 0.0  # only losses


def test_analyze_has_indicators_aligned_with_candles():
    import random
    random.seed(3)
    p, rows = 100.0, []
    for i in range(400):
        o = p
        p *= 1 + random.gauss(0, 0.01)
        rows.append([i * 3600_000, o, max(o, p) * 1.002, min(o, p) * 0.998, p, 1.0, 1000.0, 0])
    d = analyze(rows)
    ind = d["ind"]
    assert len(ind["ema20"]) == len(ind["rsi"]) == len(ind["sma200"]) == len(d["candles"]) == 200
    assert ind["sma200"][-1] is not None and 0 <= ind["now"]["rsi"] <= 100


def test_practice_round_hints_come_only_from_the_past():
    import random
    from flowradar.learn import PRACTICE_HIDE, PRACTICE_SHOW, practice_round
    g = random.Random(5)
    p, rows = 100.0, []
    for i in range(600):
        o = p
        p *= 1 + g.gauss(0, 0.01)
        rows.append([i * 3600_000, o, max(o, p) * 1.003, min(o, p) * 0.997, p])
    for seed in range(20):
        r = practice_round(rows, random.Random(seed))
        assert len(r["seen"]) == PRACTICE_SHOW and len(r["next"]) == PRACTICE_HIDE
        px = r["seen"][-1][3]
        assert r["up"] == (r["next"][-1][3] > px)
        i = r["at"] // 3600_000 + 1
        assert r["next"][0] == rows[i][1:5]  # the answer is what really came next
        # changing the future changes nothing the player sees
        other = [list(x) for x in rows]
        for x in other[i:]:
            x[1:5] = [v * 3 for v in x[1:5]]
        q = practice_round(other[:i] + other[i:], _Fixed(i))
        assert q["seen"] == r["seen"] and q["hints"] == r["hints"] and q["support"] == r["support"] and q["resistance"] == r["resistance"]
    assert practice_round(rows[:100], random.Random(1)) is None


class _Fixed:
    def __init__(self, i):
        self.i = i

    def randrange(self, *_):
        return self.i


def test_order_block_is_the_last_opposite_candle_before_the_break():
    from flowradar.learn import nearest, order_blocks
    # quiet market at 100, one red candle, then a strong rise above everything before it
    rows = [(100, 101, 99, 100.2 if i % 2 else 99.8) for i in range(30)] + [(100, 100.5, 98.5, 99), (99, 104, 99, 103.8), (103.8, 107, 103.5, 106.5)]
    rows += [(106, 107, 105, 106.2)] * 5
    o, h, l, c = ([r[k] for r in rows] for k in range(4))
    a = [2.0] * len(rows)
    b = [s for s in order_blocks(o, h, l, c, a) if s.kind == "BOB"]
    assert len(b) == 1 and b[0].at == 30 and (b[0].lo, b[0].hi) == (98.5, 100.5) and b[0].dead == len(rows)
    rows.append((106, 106, 97, 98))  # a close below the block ends it
    o, h, l, c = ([r[k] for r in rows] for k in range(4))
    b = [s for s in order_blocks(o, h, l, c, [2.0] * len(rows)) if s.kind == "BOB"]
    assert b[0].dead == len(rows) - 1
    # upside down: the same rule for selling
    r2 = [(200 - x[0], 200 - x[2], 200 - x[1], 200 - x[3]) for x in rows[:-1]]
    o, h, l, c = ([r[k] for r in r2] for k in range(4))
    s = [x for x in order_blocks(o, h, l, c, [2.0] * len(r2)) if x.kind == "SOB"]
    assert len(s) == 1 and s[0].at == 30 and (s[0].lo, s[0].hi) == (99.5, 101.5)
    z = [{"lo": p, "hi": p + 1} for p in (90, 95, 97, 101, 105, 120)]
    assert [x["lo"] for x in nearest(z, 100, 2)] == [101, 105, 97, 95]
