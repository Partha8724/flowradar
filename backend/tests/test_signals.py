"""Live signals: structure, setups, honest win rates, no future data."""
from __future__ import annotations

import random
import time

from flowradar.signals import SETUP_NAMES, Setup, SignalEngine, atr_list, detect, history, mover_stats, resolve, structures

H = 3_600_000


def walk(n=500, seed=1, t0=None):
    rnd = random.Random(seed)
    t0 = t0 or (int(time.time() * 1000) // H - n) * H
    p, out = 100.0, []
    for i in range(n):
        o = p
        p *= 1 + rnd.gauss(0, 0.012)
        hi, lo = max(o, p) * (1 + abs(rnd.gauss(0, 0.004))), min(o, p) * (1 - abs(rnd.gauss(0, 0.004)))
        qv = rnd.uniform(1e6, 3e6) * (3 if rnd.random() < 0.08 else 1)
        out.append([t0 + i * H, o, hi, lo, p, qv, qv * rnd.uniform(0.3, 0.7)])
    return out


def cols(cs):
    return [x[2] for x in cs], [x[3] for x in cs], [x[1] for x in cs], [x[4] for x in cs]


def test_breakout_with_volume_and_buyers_gives_a_long_with_stop_and_targets():
    cs = walk(120, seed=3)
    # a clear swing high at 110 a few days back, price below it, then a breakout candle on 4x volume, 70% buying
    for i in range(60, 70):
        cs[i][2] = max(cs[i][2], 100.0)
    cs[80][2] = 110.0
    for i in range(81, 119):
        for j in (1, 2, 3, 4):
            cs[i][j] = min(cs[i][j], 108.0)
    last = cs[118][4]
    cs[118] = [cs[118][0], 107.5, 108.0, 107.0, 107.8, 2e6, 1e6]
    cs[119] = [cs[119][0], 107.8, 112.0, 107.6, 111.5, 12e6, 8.4e6]
    h, l, o, c = cols(cs)
    a = atr_list(h, l, c)
    st = structures(h, l, o, c, a)
    got = [s for s in detect(cs, st, a, 119, [100.0] * 120) if s.kind == "breakout"]  # price above its 50-hour average
    assert got, "expected a breakout"
    s = got[0]
    assert s.side == "LONG" and s.sl < 110 < s.entry and s.tp1 >= s.entry + 1.5 * (s.entry - s.sl) - 1e-9 and s.tp2 > s.tp1
    assert any("resistance" in r for r in s.reasons) and any("Volume" in r for r in s.reasons)


def test_stop_first_when_both_hit_in_one_candle():
    cs = walk(70)
    s = Setup(60, "LONG", "breakout", 100.0, 95.0, 105.0, 110.0)
    cs[61] = [cs[61][0], 100, 106, 94, 100, 1, 0.5]
    assert resolve(cs, s) == "loss"
    cs[61] = [cs[61][0], 100, 106, 99, 105, 1, 0.5]
    assert resolve(cs, s) == "win"


def test_no_future_data_in_signals():
    full = walk(500, seed=7)
    _, _, done_full = history(full)
    for cut in (250, 380, 470):
        part = full[:cut]
        _, _, done_part = history(part)
        a = sorted((s.t, s.kind, s.side, round(s.entry, 9), round(s.sl, 9)) for s, _ in done_part)
        b = sorted((s.t, s.kind, s.side, round(s.entry, 9), round(s.sl, 9)) for s, _ in done_full if s.t < cut)
        assert a == b


def test_every_signal_has_a_stop_on_the_right_side():
    _, _, done = history(walk(500, seed=11))
    assert done
    for s, r in done:
        assert (s.sl < s.entry < s.tp1 < s.tp2) if s.side == "LONG" else (s.sl > s.entry > s.tp1 > s.tp2)
        assert r in ("win", "loss", "open", "expired") and s.kind in SETUP_NAMES


def test_mover_stats_count_real_past_breakouts():
    D = 86_400_000
    ds = [[i * D, 1, 1.0, 0.95, 1.0, 1e6, 5e5] for i in range(80)]
    ds[40] = [40 * D, 1, 1.12, 1.0, 1.1, 3e6, 2e6]  # breakout on 3x volume
    ds[50][2] = 1.4  # +27% within 30 days
    m = mover_stats(ds)
    assert m["n"] == 1 and m["hit20"] == 1 and m["hit50"] == 0


class Info:
    def __init__(self, v):
        self.quote_volume_24h = v


class Rest:
    def __init__(self):
        self.data = {s: walk(500, seed=i) for i, s in enumerate(["BTCUSDT", "ETHUSDT"])}

    async def get(self, path, params, retries=0):
        cs = self.data[params["symbol"]][-params["limit"]:]
        # Binance layout: [t, o, h, l, c, vol, close_t, quote_vol, trades, taker_base, taker_quote, x]
        return [[x[0], x[1], x[2], x[3], x[4], 1, x[0] + H - 1, x[5], 1, 1, x[6], 0] for x in cs]


async def test_engine_view_has_measured_win_rates():
    eng = SignalEngine(Rest(), lambda: {"BTCUSDT": Info(2), "ETHUSDT": Info(1)})
    for s in ("BTCUSDT", "ETHUSDT"):
        await eng.refresh_coin(s)
    v = eng.view()
    assert v["coins"] == 2 and set(v["setups"]) == set(SETUP_NAMES)
    for s in v["signals"]:
        assert s["winrate"]["all"]["wins"] + s["winrate"]["all"]["losses"] >= 0 and s["reasons"] and s["sl"] and s["tp1"]
    c = eng.coin("BTCUSDT")
    assert c and len(c["candles"]) == 200 and "support" in c and "zones" in c


def test_r_multiple_counts_costs():
    from flowradar.signals import COST, Setup, r_multiple
    s = Setup.__new__(Setup)
    s.entry, s.sl, s.tp1 = 100.0, 98.0, 103.0  # risk 2, reward 3
    cost = 2 * COST * 100 / 2
    assert abs(r_multiple(s, "win") - (1.5 - cost)) < 1e-9
    assert abs(r_multiple(s, "loss") - (-1 - cost)) < 1e-9
