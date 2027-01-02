"""Live trade signals from price structure + order flow, with an honest, measured win rate.

On CLOSED 1-hour candles of the top coins:
- Support / resistance: confirmed swing highs and lows (3 candles each side), merged when close together.
- Demand / supply zones: the last quiet candle before a strong move (>= 2 ATR within 3 candles), until broken.
- Fair value gaps: 3-candle gaps (low of candle i above the high of candle i-2, and the reverse), until filled.
- Fair value today: VWAP since 00:00 UTC.
- Order flow: share of the candle's volume bought by takers (Binance taker-buy volume), plus live whales.

Setups (checked on the candle that just closed):
  LONG  - Resistance breakout: closes above a resistance on >= 1.5x volume with >= 55% taker buying
  LONG  - Demand / support bounce: dips into a demand zone (or onto support) and closes back above it, buyers lead
  LONG  - Bullish gap retest: dips into a recent unfilled bullish fair value gap (>= 0.5 ATR) and closes above its
          middle with buyers in control
  Buys only above the 50-hour average, sells only below it; at most one signal per side every 6 hours per coin.
  SHORT - the mirror images (futures only)
Stop-loss beyond the level, TP1 at the next level (at least 1.5x the risk), TP2 at 3x the risk.

Win rate: the SAME rules are replayed over the coin's past candles (walk-forward, closed candles only). A signal
wins when TP1 is reached before the stop within 48 hours (stop first if both happen in one candle). Shown as
"won X of N" for the coin, and for all top coins together. Nothing is promised; it is what happened before.

Since 22 Dec 2026 the setups are PAUSED as live signals (see AUDIT below): none made money after costs in an
18-month test. Stock tokens, pegged coins and stops under 1.2% are skipped for every setup.
"""
from __future__ import annotations

import asyncio
import logging
import math
import os
import time
from dataclasses import dataclass, field

from .candles import OKX, CandleFeed
from .universe import is_stock_token
from .util import dumps, fmt_price

log = logging.getLogger("signals")
H = 3_600_000
D = 86_400_000
LOOKAHEAD = 48  # hours a signal has to reach TP1
TOP_COINS = 30
MOVER_COINS = 50
MIN_RISK = 0.012  # stop at least 1.2% away: then the 0.3% round-trip costs are at most a quarter of the risk
PEG_RANGE = 0.02  # a coin whose last 500 hours stayed inside a 2% band is pegged (a stablecoin): no setups on it


def is_pegged(cs: list[list[float]], t: int, window: int = 500) -> bool:
    """True when candles up to t stayed inside a PEG_RANGE band: stablecoins the stablecoin list does not know yet."""
    lo_i = max(0, t - window)
    if t - lo_i < 48:
        return False
    hi = max(x[2] for x in cs[lo_i:t + 1])
    lo = min(x[3] for x in cs[lo_i:t + 1])
    return lo > 0 and hi / lo - 1 < PEG_RANGE


# ---------------------------------------------------------------- structure
def atr_list(h, l, c, n=14):
    out, prev = [], None
    for i in range(len(c)):
        tr = h[i] - l[i] if i == 0 else max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
        prev = tr if prev is None else (prev * (n - 1) + tr) / n
        out.append(prev)
    return out


@dataclass
class Struct:
    kind: str  # "R" resistance, "S" support, "DZ" demand zone, "SZ" supply zone, "BFVG", "SFVG"
    lo: float
    hi: float
    born: int  # index of the candle where it becomes known (no look-ahead)
    dead: int  # first index where it is broken / filled (len = still alive)
    touches: int = 1


def structures(h, l, o, c, a) -> list[Struct]:
    n = len(c)
    out: list[Struct] = []
    k = 3
    # swing highs / lows, known 3 candles later
    for i in range(k, n - k):
        if h[i] == max(h[i - k:i + k + 1]):
            out.append(Struct("R", h[i], h[i], i + k, n))
        if l[i] == min(l[i - k:i + k + 1]):
            out.append(Struct("S", l[i], l[i], i + k, n))
    # demand / supply zones: quiet base candle, then >= 2 ATR move within 3 candles
    for j in range(1, n - 3):
        up = max(c[j + 1:j + 4]) - h[j]
        dn = l[j] - min(c[j + 1:j + 4])
        if up >= 2 * a[j] and abs(c[j] - o[j]) <= 0.6 * (h[j] - l[j] + 1e-12):
            z = Struct("DZ", l[j], max(o[j], c[j]), j + 3, n)
            for t in range(j + 4, n):
                if c[t] < z.lo:
                    z.dead = t
                    break
            out.append(z)
        if dn >= 2 * a[j] and abs(c[j] - o[j]) <= 0.6 * (h[j] - l[j] + 1e-12):
            z = Struct("SZ", min(o[j], c[j]), h[j], j + 3, n)
            for t in range(j + 4, n):
                if c[t] > z.hi:
                    z.dead = t
                    break
            out.append(z)
    # fair value gaps
    for i in range(2, n):
        if l[i] > h[i - 2] and l[i] - h[i - 2] >= 0.3 * a[i]:
            g = Struct("BFVG", h[i - 2], l[i], i, n)
            for t in range(i + 1, n):
                if l[t] <= g.lo:
                    g.dead = t
                    break
            out.append(g)
        if h[i] < l[i - 2] and l[i - 2] - h[i] >= 0.3 * a[i]:
            g = Struct("SFVG", h[i], l[i - 2], i, n)
            for t in range(i + 1, n):
                if h[t] >= g.hi:
                    g.dead = t
                    break
            out.append(g)
    return out


def levels_at(st: list[Struct], t: int, atr: float, window: int = 240) -> tuple[list[float], list[float]]:
    """Resistance and support prices known at candle t (swings from the last `window` candles), merged."""
    def merge(xs: list[float]) -> list[tuple[float, int]]:
        xs = sorted(xs)
        out: list[list[float]] = []
        for x in xs:
            if out and x - out[-1][0] <= 0.35 * atr:
                out[-1][0] = (out[-1][0] * out[-1][1] + x) / (out[-1][1] + 1)
                out[-1][1] += 1
            else:
                out.append([x, 1])
        return [(v, int(k)) for v, k in out]
    rs = [s.lo for s in st if s.kind == "R" and t - window <= s.born <= t]
    ss = [s.lo for s in st if s.kind == "S" and t - window <= s.born <= t]
    return [v for v, _ in merge(rs)], [v for v, _ in merge(ss)]


# ---------------------------------------------------------------- setups
@dataclass
class Setup:
    t: int
    side: str
    kind: str
    entry: float
    sl: float
    tp1: float
    tp2: float
    reasons: list[str] = field(default_factory=list)


SETUP_NAMES = {"breakout": "Resistance breakout", "bounce": "Demand zone bounce", "fvg": "Bullish gap retest",
               "breakdown": "Support breakdown", "reject": "Supply zone rejection", "sfvg": "Bearish gap retest"}


# ---------------------------------------------------------------- paused setups
# On 22 Dec 2026 every setup was replayed on 18 months of 1-hour candles of the 30 busiest Binance coins (about 14,000
# signals, tools/signal_audit.py). After 0.15% costs each side, every setup lost money in the 12 months used for tuning
# AND in the 6 held-out months, also after removing stablecoins, stock tokens and tight stops. Before costs they were
# about break-even. So no setup is published as a live signal any more; the past record stays public.
# The owner can switch setups back on with SIGNAL_SETUPS_LIVE=breakout,breakdown (they still show this test result).
PAUSED_SINCE = "2026-12-22"
AUDIT = {  # average % per signal after costs: (development months, held-out months, signals in both)
    "breakout": (-0.309, -0.265, 4169), "bounce": (-0.281, -0.593, 632), "fvg": (-0.400, -0.369, 1597),
    "breakdown": (-0.300, -0.436, 4901), "reject": (-0.313, -0.275, 551), "sfvg": (-0.309, -0.529, 2112),
}
AUDIT_ALL = {"signals": 13962, "dev_pct": -0.315, "held_pct": -0.391, "dev_gross": -0.015, "held_gross": -0.091,
             "coins": 30, "months": 18, "dev_until": "2026-06-25"}


def live_setups(env: str | None = None) -> set[str]:
    raw = os.environ.get("SIGNAL_SETUPS_LIVE", "") if env is None else env
    return {k.strip() for k in raw.split(",") if k.strip() in SETUP_NAMES}


def tradable(sym: str, cs: list[list[float]], s: "Setup") -> bool:
    """Coins and signals the setups were never meant for: stock tokens, coins pegged to a price, and stops so close
    that the 0.3% round-trip costs are more than a quarter of the risk."""
    if sym and is_stock_token(sym[:-4] if sym.endswith("USDT") else sym):
        return False
    if abs(s.entry - s.sl) / s.entry < MIN_RISK:
        return False
    return not is_pegged(cs, s.t)


def ema_list(xs: list[float], n: int) -> list[float]:
    k, out = 2 / (n + 1), []
    for x in xs:
        out.append(x if not out else out[-1] + k * (x - out[-1]))
    return out


def detect(cs: list[list[float]], st: list[Struct], a: list[float], t: int, ema: list[float] | None = None) -> list[Setup]:
    """Setups on candle t, using only candles 0..t. Buys only above the 50-hour average, sells only below it."""
    if t < 60:
        return []
    trend = ema[t] if ema else None
    o, h, l, c = cs[t][1], cs[t][2], cs[t][3], cs[t][4]
    qv = cs[t][5] if len(cs[t]) > 5 else 0.0
    tb = cs[t][6] if len(cs[t]) > 6 else qv / 2
    # share bought by takers; None = unknown (backup data source without the split): that check is then skipped
    buy: float | None = (tb / qv if qv else 0.5) if tb >= 0 else None

    def b_at_least(x: float) -> bool:
        return buy is None or buy >= x

    def b_at_most(x: float) -> bool:
        return buy is None or buy <= x

    def b_text(who: str, part: float | None) -> str:
        return f"{who} {part * 100:.0f}% of the candle" if part is not None else "Buy/sell split of this candle unknown (backup data)"
    avg_qv = sum(x[5] for x in cs[t - 20:t]) / 20 if len(cs[t - 20]) > 5 else 0.0
    vol_x = qv / avg_qv if avg_qv else 1.0
    at = a[t]
    if at <= 0:
        return []
    res, sup = levels_at(st, t - 1, at)
    out: list[Setup] = []

    def targets(side: str, entry: float, sl: float) -> tuple[float, float] | None:
        r = abs(entry - sl)
        if r <= 0 or r > 4 * at:
            return None
        if side == "LONG":
            nxt = [x for x in res if x >= entry + 1.5 * r]
            tp1 = min(nxt) if nxt else entry + 1.5 * r
            return tp1, max(entry + 3 * r, tp1 + r)  # TP2 always beyond TP1
        nxt = [x for x in sup if x <= entry - 1.5 * r]
        tp1 = max(nxt) if nxt else entry - 1.5 * r
        return tp1, min(entry - 3 * r, tp1 - r)

    pc = cs[t - 1][4]
    # breakout / breakdown
    up_ok = trend is None or c > trend
    dn_ok = trend is None or c < trend
    broke = [x for x in res if pc <= x < c]
    if broke and vol_x >= 1.5 and b_at_least(0.55) and up_ok:
        lvl = max(broke)
        sl = min(lvl - 0.5 * at, l)
        tp = targets("LONG", c, sl)
        if tp:
            out.append(Setup(t, "LONG", "breakout", c, sl, *tp, [f"Closed above resistance {fmt_price(lvl)}", f"Volume {vol_x:.1f}x normal",
                                                                    b_text("Takers bought", buy)]))
    lost = [x for x in sup if c < x <= pc]
    if lost and vol_x >= 1.5 and b_at_most(0.45) and dn_ok:
        lvl = min(lost)
        sl = max(lvl + 0.5 * at, h)
        tp = targets("SHORT", c, sl)
        if tp:
            out.append(Setup(t, "SHORT", "breakdown", c, sl, *tp, [f"Closed below support {fmt_price(lvl)}", f"Volume {vol_x:.1f}x normal",
                                                                     b_text("Takers sold", None if buy is None else 1 - buy)]))
    live = [s for s in st if s.born <= t - 1 and s.dead >= t and t - s.born <= 240]
    # demand zone / support bounce
    for z in [s for s in live if s.kind == "DZ"]:
        if up_ok and l <= z.hi and l >= z.lo - 0.5 * at and c > z.hi and b_at_least(0.52):
            sl = z.lo - 0.3 * at
            tp = targets("LONG", c, sl)
            if tp:
                out.append(Setup(t, "LONG", "bounce", c, sl, *tp, [f"Touched demand zone {fmt_price(z.lo)}-{fmt_price(z.hi)} and closed above it",
                                                                     b_text("Buyers took", buy)]))
                break
    for z in [s for s in live if s.kind == "SZ"]:
        if dn_ok and h >= z.lo and h <= z.hi + 0.5 * at and c < z.lo and b_at_most(0.48):
            sl = z.hi + 0.3 * at
            tp = targets("SHORT", c, sl)
            if tp:
                out.append(Setup(t, "SHORT", "reject", c, sl, *tp, [f"Touched supply zone {fmt_price(z.lo)}-{fmt_price(z.hi)} and closed below it",
                                                                      b_text("Sellers took", None if buy is None else 1 - buy)]))
                break
    # fair value gap retests
    gaps = [s for s in live if t - s.born <= 48 and s.hi - s.lo >= 0.5 * at]  # recent gaps left by a real move
    for g in [s for s in gaps if s.kind == "BFVG"]:
        mid = (g.lo + g.hi) / 2
        if up_ok and g.lo - 0.1 * at < l <= g.hi and c > mid and c > o and b_at_least(0.55):
            sl = g.lo - 0.3 * at
            tp = targets("LONG", c, sl)
            if tp:
                out.append(Setup(t, "LONG", "fvg", c, sl, *tp, [f"Retested the fair value gap {fmt_price(g.lo)}-{fmt_price(g.hi)}", "Closed above its middle"]))
                break
    for g in [s for s in gaps if s.kind == "SFVG"]:
        mid = (g.lo + g.hi) / 2
        if dn_ok and g.lo <= h < g.hi + 0.1 * at and c < mid and c < o and b_at_most(0.45):
            sl = g.hi + 0.3 * at
            tp = targets("SHORT", c, sl)
            if tp:
                out.append(Setup(t, "SHORT", "sfvg", c, sl, *tp, [f"Retested the bearish gap {fmt_price(g.lo)}-{fmt_price(g.hi)}", "Closed below its middle"]))
                break
    return out


def resolve(cs: list[list[float]], s: Setup, horizon: int = LOOKAHEAD) -> str:
    """'win' (TP1 before SL), 'loss' (SL first; both in one candle = loss), 'open' (not decided yet) or 'expired'."""
    end = min(len(cs), s.t + 1 + horizon)
    for k in range(s.t + 1, end):
        hi, lo = cs[k][2], cs[k][3]
        hit_sl = lo <= s.sl if s.side == "LONG" else hi >= s.sl
        hit_tp = hi >= s.tp1 if s.side == "LONG" else lo <= s.tp1
        if hit_sl:
            return "loss"
        if hit_tp:
            return "win"
    return "open" if end == len(cs) and end < s.t + 1 + horizon else "expired"


COST = 0.001 + 0.0005  # fee + slippage, each side (the same costs as the strategy backtests)


def r_multiple(s: Setup, result: str) -> float:
    """Result of one decided signal in R (1R = entry to stop), after costs: win = +reward/risk, loss = -1."""
    risk = abs(s.entry - s.sl)
    if risk <= 0:
        return 0.0
    gross = abs(s.tp1 - s.entry) / risk if result == "win" else -1.0
    return gross - 2 * COST * s.entry / risk


def confirmed(cs, s):
    """Fixed research rule, evaluated at the decision close without later bars."""
    if s.t < 20 or s.t >= len(cs):
        return False
    window = cs[s.t-20:s.t+1]
    if any(len(r) < 6 or not all(map(math.isfinite, r[:6])) or r[5] < 0 for r in window):
        return False
    if any(b[0]-a[0] != H for a,b in zip(window, window[1:])):
        return False
    bar = window[-1]
    if len(bar) < 7 or not 0 <= bar[6] <= bar[5] or bar[5] <= 0:
        return False
    direction = 1 if s.side == "LONG" else -1
    avg = sum(r[5] for r in window[:-1])/20
    share = bar[6]/bar[5]
    return (avg > 0 and bar[5] >= 1.25 * avg
            and (share >= .55 if direction == 1 else share <= .45)
            and direction * (bar[4] - window[-7][4]) > 0
            and direction * (bar[4] - bar[1]) > 0
            and abs(s.tp1-s.entry) - 2*COST*s.entry >= abs(s.entry-s.sl) + 2*COST*s.entry)


def replay_net(cs, s):
    """Require the full horizon even for early hits to avoid early-result bias."""
    bars = cs[s.t+1:s.t+1+LOOKAHEAD]
    if len(bars) != LOOKAHEAD:
        return None
    for i, bar in enumerate(bars, 1):
        if (len(bar)<5 or bar[0] != cs[s.t][0]+i*H or
                not all(0 < v < math.inf for v in bar[1:5]) or
                not bar[3] <= min(bar[1],bar[4]) <= max(bar[1],bar[4]) <= bar[2]):
            return None
    entry = bars[0][1]
    direction = 1 if s.side == "LONG" else -1
    if direction*(entry-s.sl) <= 0 or direction*(s.tp1-entry) <= 0:
        return None
    exit_px = bars[-1][4]
    for _, op, high, low, *_ in bars:
        if (low <= s.sl if direction == 1 else high >= s.sl):
            exit_px = min(op,s.sl) if direction == 1 else max(op,s.sl)
            break
        if (high >= s.tp1 if direction == 1 else low <= s.tp1):
            exit_px = s.tp1
            break
    return (direction*(exit_px-entry)-COST*(entry+exit_px))/entry


def comparison(cs, done):
    pairs = []
    for s, _ in done:
        keep = confirmed(cs, s)
        net = replay_net(cs, s)
        if net is not None:
            pairs.append((keep, net))
    return pairs


def scorecard(groups):
    rows = [item for group in groups for item in group]
    def report(values):
        n = len(values)
        return dict(trades=n, wins=sum(x > 0 for x in values),
                    avg=sum(values)/n if n else None)
    return {"all": report([x for _, x in rows]), "filtered": report([x for ok, x in rows if ok])}


def history(cs: list[list[float]], sym: str = "") -> tuple[list[Struct], list[float], list[tuple[Setup, str]]]:
    h, l, o, c = [x[2] for x in cs], [x[3] for x in cs], [x[1] for x in cs], [x[4] for x in cs]
    a = atr_list(h, l, c)
    st = structures(h, l, o, c, a)
    ema = ema_list(c, 50)
    done: list[tuple[Setup, str]] = []
    last_side: dict[str, int] = {}
    for t in range(60, len(cs)):
        for s in detect(cs, st, a, t, ema):
            if not tradable(sym, cs, s):
                continue
            if t - last_side.get(s.side, -99) < 6:  # one signal per side every 6 hours per coin
                continue
            last_side[s.side] = t
            done.append((s, resolve(cs, s)))
    return st, a, done


def vwap_today(cs: list[list[float]]) -> float | None:
    day0 = int(time.time() * 1000) // D * D
    num = den = 0.0
    for x in cs:
        if x[0] >= day0 and len(x) > 5:
            tp = (x[2] + x[3] + x[4]) / 3
            num += tp * x[5]
            den += x[5]
    return num / den if den else None


# ---------------------------------------------------------------- spot movers (daily)
def mover_stats(ds: list[list[float]]) -> dict:
    """Past 30-day breakouts on >= 2x volume: how often did price reach +20% (and +50%) within 30 days?"""
    out = {"n": 0, "hit20": 0, "hit50": 0, "gains": []}
    for t in range(31, len(ds) - 30):
        hh = max(x[2] for x in ds[t - 30:t])
        avg = sum(x[5] for x in ds[t - 20:t]) / 20
        if ds[t][4] > hh and avg and ds[t][5] >= 2 * avg:
            entry = ds[t][4]
            best = max(x[2] for x in ds[t + 1:t + 31]) / entry - 1
            out["n"] += 1
            out["hit20"] += best >= 0.20
            out["hit50"] += best >= 0.50
            out["gains"].append(best)
    return out


SOURCE_NAMES = {"binance": "Binance", "okx": "OKX (backup)", "gate": "Gate.io (backup)", "coinbase": "Coinbase (backup, USD prices)"}


# ---------------------------------------------------------------- service
class SignalEngine:
    def __init__(self, rest, symbols_fn, flow_fn=None, whales_fn=None, feed=None) -> None:  # type: ignore[no-untyped-def]
        self.rest = rest
        self.feed = feed or CandleFeed(rest)
        self.source = ""  # where the candles came from: binance / okx / gate
        self.live_split: dict[str, dict[int, float]] = {}  # our own buy share per closed hour, from the live trades
        self.symbols_fn = symbols_fn
        self.flow_fn = flow_fn or (lambda sym: None)
        self.whales_fn = whales_fn or (lambda: [])
        self.h1: dict[str, list[list[float]]] = {}
        self.d1: dict[str, list[list[float]]] = {}
        self.replays: dict[str, list[tuple[bool, float]]] = {}
        self.hist: dict[str, list[tuple[Setup, str]]] = {}
        self.struct: dict[str, tuple[list[Struct], list[float]]] = {}
        self.d1_day: dict[str, int] = {}
        self.d1_tried: dict[str, float] = {}
        # live prices for coins the live trade streams don't cover: sym -> (last, open 24h ago, unix time)
        self.tickers: dict[str, tuple[float, float, float]] = {}
        self.error = ""
        self.updated = 0

    def top(self, n: int) -> list[str]:
        syms = self.symbols_fn() or {}
        ranked = sorted((s for s in syms if s.endswith("USDT") and not is_stock_token(s[:-4])), key=lambda s: -float(getattr(syms[s], "quote_volume_24h", 0) or 0))
        return ranked[:n]

    async def _klines(self, sym: str, interval: str, limit: int) -> list[list[float]]:
        """Closed candles [t, o, h, l, c, quote vol, taker buy quote (-1 = unknown)], from Binance or a backup."""
        rows = await self.feed.klines(sym, interval, limit=limit)
        self.source = self.feed.last_source
        split = self.live_split.get(sym, {}) if interval == "1h" else {}
        out = []
        for r in rows:
            tb = r[7]
            if tb < 0 and r[0] in split:  # a backup source: use the split we measured ourselves from the live trades
                tb = split[r[0]] * r[6]
            out.append([int(r[0]), r[1], r[2], r[3], r[4], r[6], tb])
        return out

    def record_split(self, now: float | None = None) -> None:
        """Just after each full hour, keep the buy share of the last 60 minutes of live trades for that hour.
        It fills in what backup sources do not give. Uses the live trade feed, not price history downloads."""
        now = time.time() if now is None else now
        ms = int(now * 1000)
        if ms % H > 3 * 60_000:  # only in the first 3 minutes after the hour
            return
        hour = ms // H * H - H
        for sym in self.top(TOP_COINS):
            have = self.live_split.setdefault(sym, {})
            if hour in have:
                continue
            f = self.flow_fn(sym)
            try:
                tot = f.windows["1h"].tot if f is not None else None
            except (AttributeError, KeyError, TypeError):
                tot = None
            if not tot:
                continue
            b, s_ = max(tot.get("buy_q", 0.0), 0.0), max(tot.get("sell_q", 0.0), 0.0)
            if b + s_ > 0 and now - getattr(f, "data_since", now) >= 3600:  # a full hour of live data
                have[hour] = b / (b + s_)
                for old in [k for k in have if k < hour - 30 * 24 * H]:
                    del have[old]

    async def refresh_coin(self, sym: str) -> None:
        cs = self.h1.get(sym)
        last_closed = int(time.time() * 1000) // H * H - H
        if cs and cs[-1][0] >= last_closed:
            return
        new = await self._klines(sym, "1h", 3 if cs else 500)
        if cs:
            have = {x[0] for x in cs}
            cs.extend(x for x in new if x[0] not in have)
            cs.sort(key=lambda x: x[0])
            del cs[:-500]
        else:
            self.h1[sym] = cs = new
        st, a, done = history(cs, sym)
        self.struct[sym] = (st, a)
        self.hist[sym] = done
        self.replays[sym] = comparison(cs, done)
        rec = getattr(self, "record", None)  # the public signal record (record.py), set by the server
        if rec is not None:
            live = live_setups()
            rec.observe(sym, cs, [(x, r) for x, r in done if x.kind in live])  # paused setups are not written down
            rec.update(sym, cs)
            if rec.pending:
                await asyncio.to_thread(rec.flush)

    async def refresh_daily(self, sym: str) -> None:
        """Daily candles, fetched again each new UTC day. A source can lag right after midnight and still miss
        yesterday's candle: then it asks again every 10 minutes until yesterday is there, so the table never
        sits a day or two behind."""
        now = time.time()
        today = int(now * 1000) // D
        ds = self.d1.get(sym)
        complete = bool(ds) and ds[-1][0] >= (today - 1) * D
        if self.d1_day.get(sym) == today and complete:
            return
        if ds and now - self.d1_tried.get(sym, 0) < 600:
            return
        self.d1_tried[sym] = now
        self.d1[sym] = await self._klines(sym, "1d", 400)
        self.d1_day[sym] = today

    async def refresh_tickers(self, syms: list[str]) -> None:
        """Live last price and 24h-ago price for coins without a live trade stream here (Binance, else OKX)."""
        need = [s for s in syms if self._stream_price(s) is None]
        if not need:
            return
        now = time.time()
        got: dict[str, tuple[float, float, float]] = {}
        try:
            if self.rest is None:
                raise RuntimeError("no Binance")
            rows = await self.rest.get("/api/v3/ticker/24hr", {"symbols": dumps(need[:100]), "type": "MINI"}, retries=1)
            for r in rows or []:
                last, op = float(r.get("lastPrice") or 0), float(r.get("openPrice") or 0)
                if last > 0:
                    got[r["symbol"]] = (last, op, now)
        except Exception:
            try:
                d = await self.feed._json(OKX + "/api/v5/market/tickers", {"instType": "SPOT"})
                want = set(need)
                for r in d.get("data") or []:
                    inst = str(r.get("instId", ""))
                    if not inst.endswith("-USDT"):
                        continue
                    sym = inst.replace("-", "")
                    if sym in want and float(r.get("last") or 0) > 0:
                        got[sym] = (float(r["last"]), float(r.get("open24h") or 0), now)
            except Exception as e:  # no live price: the table says the price is from the last daily close
                log.info("signals: live prices not reachable: %s", str(e)[:120])
        self.tickers.update(got)

    def _stream_price(self, sym: str) -> tuple[float, float] | None:
        f = self.flow_fn(sym)
        last = getattr(f, "last_price", 0.0) if f is not None else 0.0
        if last and last > 0 and getattr(f, "recent_trades", None):
            return float(last), float(getattr(f, "open_24h", 0.0) or 0.0)
        return None

    def live_price(self, sym: str) -> tuple[float, float] | None:
        """(last price, price 24h ago or 0) from the live trade stream, else a ticker under 5 minutes old."""
        p = self._stream_price(sym)
        if p:
            return p
        t = self.tickers.get(sym)
        if t and time.time() - t[2] < 300:
            return t[0], t[1]
        return None

    async def loop(self) -> None:
        await asyncio.sleep(20)
        while True:
            self.record_split()
            ok = failed = 0
            last_err = ""
            for sym in self.top(TOP_COINS):
                try:
                    await self.refresh_coin(sym)
                    ok += 1
                except Exception as e:  # one coin failing never stops the others
                    failed += 1
                    last_err = str(e)[:200]
                await asyncio.sleep(0.5)
            try:
                await self.refresh_tickers(self.top(MOVER_COINS))
            except Exception as e:
                log.info("signals: ticker refresh failed: %s", str(e)[:120])
            for sym in self.top(MOVER_COINS):
                try:
                    fresh = self.d1_day.get(sym) is None
                    await self.refresh_daily(sym)
                    if fresh:
                        await asyncio.sleep(0.5)
                except Exception as e:
                    last_err = str(e)[:200]
            if ok:
                self.error = ""
                self.updated = int(time.time() * 1000)
            elif failed:
                self.error = ("Price history is not reachable right now from Binance or the backup exchanges "
                              f"({last_err[:160]}). Signals update as soon as one answers.")
                log.warning("signals: no source answered: %s", last_err)
            await asyncio.sleep(60)

    # ---------------------------------------------------------------- views
    def _rate(self, kind: str, sym: str | None) -> dict:
        def count(rows):
            done = [(x, r) for x, r in rows if x.kind == kind and r in ("win", "loss")]
            w = sum(1 for _, r in done if r == "win")
            lo = len(done) - w
            # average result per trade in R (1R = the distance to the stop), after costs on entry and exit
            res = [r_multiple(x, r) for x, r in done]
            return {"wins": w, "losses": lo, "rate": round(w / (w + lo), 3) if w + lo else None,
                    "avg_r": round(sum(res) / len(res), 2) if res else None}
        allrows = [x for v in self.hist.values() for x in v]
        return {"coin": count(self.hist.get(sym, [])) if sym else None, "all": count(allrows)}

    def _flow(self, sym: str) -> dict:
        f = self.flow_fn(sym)
        day0 = int(time.time() * 1000) // D * D
        wh = [w for w in self.whales_fn() if w.get("symbol") == sym and w.get("time", 0) >= day0]
        out = {"whale_buys": sum(1 for w in wh if w.get("side") == "BUY"), "whale_sells": sum(1 for w in wh if w.get("side") == "SELL"),
               "whale_buy_usd": round(sum(w.get("usd", 0) for w in wh if w.get("side") == "BUY")),
               "whale_sell_usd": round(sum(w.get("usd", 0) for w in wh if w.get("side") == "SELL"))}
        try:
            tf = f.flows_compact() if f is not None else {}
            if "1h" in tf:
                out.update(hour_bought=round(tf["1h"]["b"]), hour_sold=round(tf["1h"]["s"]))
        except Exception:
            pass
        return out

    def view(self) -> dict:
        sigs = []
        now_t = int(time.time() * 1000)
        live = live_setups()
        for sym, rows in self.hist.items():
            cs = self.h1.get(sym) or []
            for s, r in rows:
                if s.kind not in live:  # paused setups are not shown as signals
                    continue
                if now_t - cs[s.t][0] > 24 * H:  # signals of the last 24 hours, live or decided
                    continue
                lp = self.live_price(sym)
                last = lp[0] if lp else cs[-1][4]
                st = "Active" if r == "open" else {"win": "TP1 reached", "loss": "Stopped out", "expired": "Expired"}[r]
                rate = self._rate(s.kind, sym)
                vw = vwap_today(cs)
                reasons = list(s.reasons)
                if vw:
                    reasons.append(f"Price {'above' if s.entry >= vw else 'below'} today's fair value (VWAP {fmt_price(vw)})")
                sigs.append({"symbol": sym, "side": s.side, "kind": s.kind, "setup": SETUP_NAMES[s.kind], "time": cs[s.t][0] + H,
                             "entry": s.entry, "sl": s.sl, "tp1": s.tp1, "tp2": s.tp2, "rr1": round(abs(s.tp1 - s.entry) / abs(s.entry - s.sl), 2),
                             "status": st, "price": last, "price_live": bool(lp), "move": round((last / s.entry - 1) * (1 if s.side == "LONG" else -1), 4),
                             "confirmed": confirmed(cs, s), "reasons": reasons, "winrate": rate, "spot_ok": s.side == "LONG", "flow": self._flow(sym)})
        sigs.sort(key=lambda x: (x["status"] != "Active", -x["time"]))
        return {"updated": self.updated, "error": self.error, "lookahead_h": LOOKAHEAD, "coins": len(self.h1), "signals": sigs,
                "source": SOURCE_NAMES.get(self.source, ""),
                "setups": {k: {"name": v, **self._rate(k, None)["all"], "paused": k not in live,
                               "test_dev_pct": AUDIT[k][0], "test_held_pct": AUDIT[k][1], "test_n": AUDIT[k][2]}
                           for k, v in SETUP_NAMES.items()},
                "comparison": scorecard(self.replays[k] for k in self.hist if k in self.replays),
                "paused": not live, "paused_since": PAUSED_SINCE, "test": AUDIT_ALL}

    def coin(self, sym: str) -> dict | None:
        cs = self.h1.get(sym)
        if not cs:
            return None
        st, a = self.struct.get(sym, ([], []))
        t = len(cs) - 1
        res, sup = levels_at(st, t, a[t] if a else 0.0)
        price = cs[-1][4]
        alive = [s for s in st if s.dead >= len(cs) and t - s.born <= 240]
        return {"symbol": sym, "candles": cs[-200:], "price": price, "vwap": vwap_today(cs),
                "resistance": sorted([x for x in res if x > price])[:4], "support": sorted([x for x in sup if x < price], reverse=True)[:4],
                "zones": [{"kind": s.kind, "lo": s.lo, "hi": s.hi} for s in alive if s.kind in ("DZ", "SZ")][-6:],
                "gaps": [{"kind": s.kind, "lo": s.lo, "hi": s.hi} for s in alive if s.kind in ("BFVG", "SFVG")][-6:], "flow": self._flow(sym)}

    def movers(self) -> dict:
        rows = []
        pooled = {"n": 0, "hit20": 0, "hit50": 0}
        per = {}
        for sym, ds in self.d1.items():
            m = mover_stats(ds)
            per[sym] = m
            for k in pooled:
                pooled[k] += m[k]
        for sym, ds in self.d1.items():
            if len(ds) < 40:
                continue
            c = ds[-1][4]  # last CLOSED daily candle: the breakout rule is checked on closes
            hh = max(x[2] for x in ds[-31:-1])
            avg = sum(x[5] for x in ds[-21:-1]) / 20
            vol_x = ds[-1][5] / avg if avg else 0.0
            breakout = c > hh and vol_x >= 2
            lp = self.live_price(sym)
            if lp:  # price and changes from the live price, like the rest of the site
                px, open24 = lp
                ch1 = px / open24 - 1 if open24 else px / c - 1
                ch7 = px / ds[-7][4] - 1
            else:
                px = c
                ch1 = c / ds[-2][4] - 1
                ch7 = c / ds[-8][4] - 1
            m = per[sym]
            rows.append({"symbol": sym, "price": px, "price_live": bool(lp), "chg_1d": round(ch1, 4), "chg_7d": round(ch7, 4),
                         "vol_x": round(vol_x, 2), "breakout": breakout, "near_high": round(px / hh - 1, 4),
                         "daily_close": int(ds[-1][0]) + D,
                         "history": {"n": m["n"], "hit20": m["hit20"], "hit50": m["hit50"]}})
        rows.sort(key=lambda r: (not r["breakout"], -(r["chg_7d"] + r["vol_x"] * 0.02)))
        return {"updated": self.updated, "error": self.error, "rows": rows[:40], "pooled": pooled, "source": SOURCE_NAMES.get(self.source, ""),
                "rule": "A close above the highest high of the last 30 days on at least 2x the normal daily volume."}
