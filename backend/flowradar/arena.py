"""Bot Arena: a team of different strategy bots, paper-traded on live data, ranked on a public leaderboard.

Every strategy looks at the same live order book / order flow and suggests LONG or SHORT trades.
All suggestions are paper-traded (no money, no keys) with realistic fees, so each bot gets a real
track record: win rate, direction accuracy, profit after fees, profit factor, drawdown.

Self-learning, per bot: a small "gate" model learns from that bot's own past paper trades which
situations its signals win in (inputs: the 15 market features + the signal strength). Once it has
seen enough trades, the bot only TAKES signals the gate expects to win; the rest are still tested in
the background ("shadow trades") so the gate keeps learning. The leaderboard counts taken trades only.

The "Team" bot combines the others: it follows a direction when several bots agree, each vote
weighted by that bot's recent results.

All numbers are measured live, after fees. A good record in the past does not guarantee the future.
"""
from __future__ import annotations

import json
import logging
import math
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

from .bot import I_ER, I_FLOW10, I_FLOW60, I_NEAR, I_RET300, I_TREND, I_VOL5, NF, Brain, minute_closes, ema
from .forward import Comparison, screen
from .ml import Head
from .engine import SymbolFlow
from .risk import GateLimits, RiskGate
from .util import fmt_price

log = logging.getLogger("flowradar.arena")


@dataclass
class Signal:
    side: str  # LONG / SHORT
    strength: float  # 0..1
    reason: str
    tp_bps: float
    sl_bps: float
    hold_sec: int
    size: float = 1.0  # fraction of the normal order size
    trail: bool = False  # move the stop to break-even (then lock profit) as the trade runs
    tier: str = ""  # Master Trader: Hold / Quick


@dataclass
class PaperPos:
    strategy: str
    symbol: str
    side: str
    entry: float
    opened: float
    tp_bps: float
    sl_bps: float
    hold_sec: int
    strength: float
    reason: str
    x: list[float]
    taken: bool
    pending: bool = False  # maker entry not filled yet
    deadline: float = 0.0
    size: float = 1.0
    trail: bool = False
    best: float = 0.0  # best move so far (bps)
    tier: str = ""
    decision: str = ""  # legacy positions are outside the prospective test
    maker_entry: bool | None = None


@dataclass
class Stats:
    trades: int = 0
    wins: int = 0
    right: int = 0  # direction was right (before fees)
    pnl_bps: float = 0.0
    gross_win: float = 0.0
    gross_loss: float = 0.0
    peak: float = 0.0
    max_dd: float = 0.0
    shadow: int = 0
    shadow_wins: int = 0
    unfilled: int = 0  # maker entries the price never came back to (no trade, no fee)
    recent: list = field(default_factory=list)  # last 50 taken results: 1 win / 0 loss
    curve: list = field(default_factory=list)  # [time_ms, cumulative bps] every trade (last 300)
    sumsq: float = 0.0  # sum of squared results: how much results swing, to tell an edge from luck
    sumsq_n: int = 0  # trades counted in sumsq (older saved stats have none: their swing is unknown, so never ranked)

    def t_stat(self) -> float | None:
        """Average result divided by its standard error. About 2 or more = unlikely to be luck. None = can't tell."""
        n = self.trades
        if n < 2 or self.sumsq_n != n:
            return None
        mean = self.pnl_bps / n
        var = max(0.0, (self.sumsq - n * mean * mean) / (n - 1))
        if var == 0:
            return math.inf if mean > 0 else (-math.inf if mean < 0 else 0.0)
        return mean / math.sqrt(var / n)

    def add(self, net_bps: float, right: bool, t_ms: int) -> None:
        self.trades += 1
        self.sumsq += net_bps * net_bps
        self.sumsq_n += 1
        self.wins += int(net_bps > 0)
        self.right += int(right)
        self.pnl_bps += net_bps
        if net_bps > 0:
            self.gross_win += net_bps
        else:
            self.gross_loss += -net_bps
        self.peak = max(self.peak, self.pnl_bps)
        self.max_dd = max(self.max_dd, self.peak - self.pnl_bps)
        self.recent = (self.recent + [int(net_bps > 0)])[-50:]
        self.curve = (self.curve + [[t_ms, round(self.pnl_bps, 1)]])[-300:]


def _sum(f: SymbolFlow, now: int, sec: int) -> tuple[float, float, float, float, float, float]:
    """buy, sell, whale buy, whale sell, high, low over the last sec seconds."""
    b = s = wb = ws = 0.0
    hi, lo = 0.0, math.inf
    for k in reversed(f.history):
        if k.sec <= now - sec:
            break
        b += k.buy_q
        s += k.sell_q
        wb += k.whale_buy_q
        ws += k.whale_sell_q
        if k.trades:
            hi = max(hi, k.high)
            lo = min(lo, k.low)
    return b, s, wb, ws, hi, (lo if lo < math.inf else 0.0)


def _range(f: SymbolFlow, start: int, end: int) -> tuple[float, float]:
    """Highest and lowest trade price between start and end (seconds)."""
    hi, lo = 0.0, math.inf
    for k in reversed(f.history):
        if k.sec > end:
            continue
        if k.sec <= start:
            break
        if k.trades:
            hi = max(hi, k.high)
            lo = min(lo, k.low)
    return hi, (lo if lo < math.inf else 0.0)


def trailing_stop(best: float, sl: float, trail: bool, fees: float) -> float:
    """Stop level in bps from entry. With trailing: after +1x stop -> break-even (fees covered); after +2x stop -> keep half."""
    if not trail or best < sl:
        return -sl
    if best < 2 * sl:
        return fees + 1
    return max(fees + 1, best * 0.5)


def _ratio(a: float, b: float) -> float:
    return (a - b) / (a + b) if a + b > 0 else 0.0


# ---------------------------------------------------------------- strategies
class Strategy:
    key = ""
    name = ""
    style = ""
    about = ""

    def signal(self, ctx: dict) -> Signal | None:  # pragma: no cover - overridden
        return None


class AILearner(Strategy):
    key, name, style = "ai", "AI Learner", "Machine learning"
    about = "Neural network + linear model team on 22 order-book, flow & market-mood readings. Learns from every target/stop hit and trades only when the expected profit after fees is positive."

    def signal(self, ctx: dict) -> Signal | None:
        brain: Brain = ctx["brain"]
        ok, _ = brain.ready()
        d = brain.decide(ctx["sym"], 0.5) if ok else None
        if not d:
            return None
        side, p, ev, tp, sl = d
        sig = brain.signals[ctx["sym"]]
        why = f"{p * 100:.0f}% chance to win, expects {ev:+.0f}bps"
        return Signal(side, min(1.0, ev / 20), why + (" · " + sig["reasons"][0] if sig["reasons"] else ""), tp, sl, 600)


class WallBounce(Strategy):
    key, name, style = "wall", "Wall Bounce", "Order book"
    about = "Trades the bounce off a REAL big order (stayed 10s+) sitting just below or above the price."

    def signal(self, ctx: dict) -> Signal | None:
        walls, px = ctx["walls"], ctx["price"]
        if not walls or px <= 0:
            return None
        for w in walls.get("resting", []):
            dist = abs(w["price"] - px) / px * 1e4
            if w["age_sec"] < 20 or dist > 15 or dist < 1:
                continue
            if w["side"] == "BID" and w["price"] < px:
                return Signal("LONG", min(1.0, w["usd"] / (ctx["wall_thr"] * 3)), f"${w['usd'] / 1e6:.2f}M buy wall {dist:.0f}bps below", 20, dist + 8, 300)
            if w["side"] == "ASK" and w["price"] > px:
                return Signal("SHORT", min(1.0, w["usd"] / (ctx["wall_thr"] * 3)), f"${w['usd'] / 1e6:.2f}M sell wall {dist:.0f}bps above", 20, dist + 8, 300)
        return None


class ImbalanceMomentum(Strategy):
    key, name, style = "imbalance", "Book Pressure", "Order book + flow"
    about = "Follows the side that has much more money waiting near the price AND is buying/selling harder right now."

    def signal(self, ctx: dict) -> Signal | None:
        x = ctx["x"]
        if x is None:
            return None
        near, flow60, flow10 = x[I_NEAR], x[I_FLOW60], x[I_FLOW10]
        if near > 0.35 and flow60 > 0.2 and flow10 > 0:
            return Signal("LONG", min(1.0, (near + flow60) / 1.5), f"book {near:+.0%} buy side, flow {flow60:+.0%}", 30, 20, 300)
        if near < -0.35 and flow60 < -0.2 and flow10 < 0:
            return Signal("SHORT", min(1.0, -(near + flow60) / 1.5), f"book {near:+.0%} sell side, flow {flow60:+.0%}", 30, 20, 300)
        return None


class WhaleFollow(Strategy):
    key, name, style = "whale", "Whale Follow", "Big trades"
    about = "Rides along when whales hit the market on one side in the last minute."

    def signal(self, ctx: dict) -> Signal | None:
        f, now = ctx["flow"], ctx["now"]
        _, _, wb, ws, _, _ = _sum(f, now, 60)
        thr = ctx["whale_thr"]
        if wb >= 2 * thr and wb > 3 * ws:
            return Signal("LONG", min(1.0, wb / (6 * thr)), f"whales bought ${wb / 1e6:.2f}M in 60s", 35, 25, 600)
        if ws >= 2 * thr and ws > 3 * wb:
            return Signal("SHORT", min(1.0, ws / (6 * thr)), f"whales sold ${ws / 1e6:.2f}M in 60s", 35, 25, 600)
        return None


class Breakout(Strategy):
    key, name, style = "breakout", "Volume Breakout", "Momentum"
    about = "Buys a break of the 15-minute high (sells a break of the low) on a volume spike - only when the market is trending."

    def signal(self, ctx: dict) -> Signal | None:
        f, now, px, x = ctx["flow"], ctx["now"], ctx["price"], ctx["x"]
        if x is None or px <= 0:
            return None
        hi, lo = _range(f, now - 900, now - 60)  # range of the 15 minutes before the last minute
        if not hi or not lo:
            return None
        spike, flow60, er = x[10], x[I_FLOW60], x[I_ER]
        if er < 0.35:
            return None  # market-mood filter: breakouts only when the market is trending cleanly
        if px > hi and spike > 1.0 and flow60 > 0.25:
            return Signal("LONG", min(1.0, flow60 + 0.3), f"broke 15m high {fmt_price(hi)} on {math.expm1(spike):.1f}x volume", 45, 25, 900)
        if px < lo and spike > 1.0 and flow60 < -0.25:
            return Signal("SHORT", min(1.0, -flow60 + 0.3), f"broke 15m low {fmt_price(lo)} on {math.expm1(spike):.1f}x volume", 45, 25, 900)
        return None


class Exhaustion(Strategy):
    key, name, style = "fade", "Exhaustion Fade", "Mean reversion"
    about = "Fades a sharp 5-minute move once the pushing side runs out of steam - only when the market is choppy, not trending."

    def signal(self, ctx: dict) -> Signal | None:
        x = ctx["x"]
        if x is None:
            return None
        ret300, flow10, near, er = x[I_RET300], x[I_FLOW10], x[I_NEAR], x[I_ER]
        if er > 0.5:
            return None  # market-mood filter: don't fight a clean trend
        if ret300 > 60 and flow10 < -0.2 and near < 0:
            return Signal("SHORT", min(1.0, ret300 / 150), f"up {ret300:.0f}bps in 5m, buyers fading", 35, 30, 600)
        if ret300 < -60 and flow10 > 0.2 and near > 0:
            return Signal("LONG", min(1.0, -ret300 / 150), f"down {-ret300:.0f}bps in 5m, sellers fading", 35, 30, 600)
        return None


class TrendRider(Strategy):
    key, name, style = "trend", "Trend Rider", "Trend following"
    about = "Rides a clean 1-hour trend (fast average above slow, steady moves) and enters when the order book agrees. Wins less often, wins bigger."

    def signal(self, ctx: dict) -> Signal | None:
        f, now, px, x = ctx["flow"], ctx["now"], ctx["price"], ctx["x"]
        if x is None or px <= 0:
            return None
        closes = minute_closes(f, now, 60)
        if len(closes) < 40:
            return None
        fast, slow = ema(closes, 10), ema(closes, 30)
        trend, er, near, vol = x[I_TREND], x[I_ER], x[I_NEAR], max(10.0, x[I_VOL5])
        tp, sl = max(80.0, 4 * vol), max(40.0, 2 * vol)
        if trend > 8 and er > 0.35 and px > fast > slow and near > -0.2:
            return Signal("LONG", min(1.0, trend / 40), f"uptrend {trend:+.0f}bps, clean {er:.0%}", tp, sl, 3600)
        if trend < -8 and er > 0.35 and px < fast < slow and near < 0.2:
            return Signal("SHORT", min(1.0, -trend / 40), f"downtrend {trend:+.0f}bps, clean {er:.0%}", tp, sl, 3600)
        return None


# ---------------------------------------------------------------- master trader (team of analysts)
def rsi(closes: list[float], n: int = 14) -> float | None:
    """Wilder's RSI."""
    if len(closes) < n + 2:
        return None
    gains = losses = 0.0
    for a, b in zip(closes[:n], closes[1:n + 1]):
        d = b - a
        gains += max(d, 0.0)
        losses += max(-d, 0.0)
    ag, al = gains / n, losses / n
    for a, b in zip(closes[n:-1], closes[n + 1:]):
        d = b - a
        ag = (ag * (n - 1) + max(d, 0.0)) / n
        al = (al * (n - 1) + max(-d, 0.0)) / n
    return 100.0 if al == 0 else 100 - 100 / (1 + ag / al)


def levels(candles: list[list[float]], walls: dict | None, px: float) -> tuple[float, float, str, str]:
    """Nearest support below and resistance above: swing lows/highs of 1-min candles + real big orders."""
    sup, res = [], []
    for i in range(2, len(candles) - 2):
        lo, hi = candles[i][3], candles[i][2]
        if lo <= min(c[3] for c in candles[i - 2:i + 3]):
            sup.append((lo, "swing low"))
        if hi >= max(c[2] for c in candles[i - 2:i + 3]):
            res.append((hi, "swing high"))
    for w in (walls or {}).get("resting", []):
        (sup if w["side"] == "BID" else res).append((w["price"], f"${w['usd'] / 1e6:.1f}M wall"))
    below = [x for x in sup if x[0] < px]
    above = [x for x in res if x[0] > px]
    s = max(below, key=lambda x: x[0]) if below else (0.0, "")
    r = min(above, key=lambda x: x[0]) if above else (0.0, "")
    return s[0], r[0], s[1], r[1]


ANALYSTS = [
    ("bigorder", "Order book / big order"),
    ("trend", "Trend follower"),
    ("levels", "Support & resistance"),
    ("candle", "Candle pattern"),
    ("rsi", "RSI"),
    ("flow", "Order flow (buyers vs sellers)"),
    ("volume", "Volume"),
    ("ai", "AI brain"),
]


class MasterTrader(Strategy):
    key, name, style = "master", "Master Trader", "Team of 8 analysts"
    about = ("8 specialist analysts check the same coin at the same moment: big orders, trend, support/resistance, "
             "candle, RSI, order flow, volume and the AI. The master trades only when enough of them confirm the same side.")

    def __init__(self, min_confirm: int = 5) -> None:
        self.min_confirm = min_confirm

    def analyze(self, ctx: dict) -> dict | None:
        f, now, px, x = ctx["flow"], ctx["now"], ctx["price"], ctx["x"]
        if x is None or px <= 0:
            return None
        cs = f.candles(60, 70)
        closed = cs[:-1]  # the last candle is still forming
        votes: dict[str, tuple[str, str]] = {}  # key -> (LONG / SHORT / "", why)

        # 1) order book / big order
        walls = ctx["walls"] or {}
        near = x[I_NEAR]
        bid_w = [w for w in walls.get("resting", []) if w["side"] == "BID" and 0 < (px - w["price"]) / px * 1e4 <= 30]
        ask_w = [w for w in walls.get("resting", []) if w["side"] == "ASK" and 0 < (w["price"] - px) / px * 1e4 <= 30]
        bu, au = sum(w["usd"] for w in bid_w), sum(w["usd"] for w in ask_w)
        if bu > au * 1.5 and bu > 0:
            votes["bigorder"] = ("LONG", f"${bu / 1e6:.2f}M real buy orders just below")
        elif au > bu * 1.5 and au > 0:
            votes["bigorder"] = ("SHORT", f"${au / 1e6:.2f}M real sell orders just above")
        elif near > 0.3:
            votes["bigorder"] = ("LONG", f"book {near:+.0%} buy side near price")
        elif near < -0.3:
            votes["bigorder"] = ("SHORT", f"book {near:+.0%} sell side near price")
        else:
            votes["bigorder"] = ("", "no clear big order side")

        # 2) trend follower
        closes = [c[4] for c in closed]
        if len(closes) >= 30:
            fast, slow = ema(closes, 10), ema(closes, 30)
            tr = (fast / slow - 1) * 1e4 if slow else 0.0
            if tr > 5 and px > fast:
                votes["trend"] = ("LONG", f"uptrend: fast avg {tr:+.0f}bps over slow")
            elif tr < -5 and px < fast:
                votes["trend"] = ("SHORT", f"downtrend: fast avg {tr:+.0f}bps under slow")
            else:
                votes["trend"] = ("", f"no clear trend ({tr:+.0f}bps)")
        else:
            votes["trend"] = ("", "needs 30 minutes of candles")

        # 3) support & resistance
        sup, res, sname, rname = levels(closed[-60:], walls, px)
        ds = (px - sup) / px * 1e4 if sup else 1e9
        dr = (res - px) / px * 1e4 if res else 1e9
        if ds <= 35 and dr >= 2 * ds:
            votes["levels"] = ("LONG", f"near support {fmt_price(sup)} ({sname}), room to {fmt_price(res)}" if res else f"near support {fmt_price(sup)} ({sname})")
        elif dr <= 35 and ds >= 2 * dr:
            votes["levels"] = ("SHORT", f"near resistance {fmt_price(res)} ({rname}), room to {fmt_price(sup)}" if sup else f"near resistance {fmt_price(res)} ({rname})")
        else:
            votes["levels"] = ("", "in the middle of the range")

        # 4) candle pattern (last two closed 1-min candles)
        if len(closed) >= 6:
            (_, o1, h1, l1, c1, _, _), (_, o2, h2, l2, c2, v2, _) = closed[-2], closed[-1]
            body2, rng2 = abs(c2 - o2), max(h2 - l2, 1e-12)
            avg_rng = sum(c[2] - c[3] for c in closed[-6:-1]) / 5 or rng2
            lower_wick, upper_wick = min(o2, c2) - l2, h2 - max(o2, c2)
            if c2 > o2 and c1 < o1 and c2 >= o1 and o2 <= c1:
                votes["candle"] = ("LONG", "bullish engulfing")
            elif c2 < o2 and c1 > o1 and c2 <= o1 and o2 >= c1:
                votes["candle"] = ("SHORT", "bearish engulfing")
            elif lower_wick >= 2 * max(body2, 1e-12) and lower_wick > 0.5 * rng2:
                votes["candle"] = ("LONG", "hammer (buyers pushed back from the low)")
            elif upper_wick >= 2 * max(body2, 1e-12) and upper_wick > 0.5 * rng2:
                votes["candle"] = ("SHORT", "shooting star (sellers pushed back from the high)")
            elif c2 > o2 and rng2 > 1.3 * avg_rng and (c2 - l2) / rng2 > 0.75:
                votes["candle"] = ("LONG", "strong green candle closing near its high")
            elif c2 < o2 and rng2 > 1.3 * avg_rng and (h2 - c2) / rng2 > 0.75:
                votes["candle"] = ("SHORT", "strong red candle closing near its low")
            else:
                votes["candle"] = ("", "no pattern")
        else:
            votes["candle"] = ("", "needs a few candles")

        # 5) RSI (14, 1-min)
        r = rsi(closes)
        if r is None:
            votes["rsi"] = ("", "needs 16 candles")
        elif 52 <= r <= 68:
            votes["rsi"] = ("LONG", f"RSI {r:.0f}: buyers in control, not overbought")
        elif 32 <= r <= 48:
            votes["rsi"] = ("SHORT", f"RSI {r:.0f}: sellers in control, not oversold")
        elif r < 25:
            votes["rsi"] = ("LONG", f"RSI {r:.0f}: oversold, bounce likely")
        elif r > 75:
            votes["rsi"] = ("SHORT", f"RSI {r:.0f}: overbought, pullback likely")
        else:
            votes["rsi"] = ("", f"RSI {r:.0f}: neutral")
        rsi_val = r

        # 6) order flow
        fl = x[I_FLOW60]
        votes["flow"] = (("LONG", f"buyers {fl:+.0%} stronger (60s)") if fl > 0.15
                         else ("SHORT", f"sellers {-fl:.0%} stronger (60s)") if fl < -0.15 else ("", "buyers and sellers even"))

        # 7) volume: confirms the side the money is pushing
        act = math.expm1(x[10])
        side = "LONG" if fl > 0 else "SHORT"
        votes["volume"] = ((side, f"volume {act:.1f}x normal behind the move") if act >= 1.2 and abs(fl) > 0.05
                           else ("", f"volume {act:.1f}x normal"))

        # 8) AI brain
        sig = ctx["brain"].signals.get(ctx["sym"])
        if sig and sig["p_long"] >= 0.55 and sig["ev_long"] > 0:
            votes["ai"] = ("LONG", f"AI: {sig['p_long'] * 100:.0f}% chance a long wins")
        elif sig and sig["p_short"] >= 0.55 and sig["ev_short"] > 0:
            votes["ai"] = ("SHORT", f"AI: {sig['p_short'] * 100:.0f}% chance a short wins")
        else:
            votes["ai"] = ("", "AI not sure")

        n_long = sum(1 for v, _ in votes.values() if v == "LONG")
        n_short = sum(1 for v, _ in votes.values() if v == "SHORT")
        decision, veto = "", ""
        if n_long >= self.min_confirm and n_short <= 1:
            decision = "LONG"
            if rsi_val is not None and rsi_val > 78:
                veto = "RSI far overbought"
            elif dr < 8:
                veto = "resistance right above"
        elif n_short >= self.min_confirm and n_long <= 1:
            decision = "SHORT"
            if rsi_val is not None and rsi_val < 22:
                veto = "RSI far oversold"
            elif ds < 8:
                veto = "support right below"
        # exits from the levels: stop just beyond support/resistance
        vol = max(10.0, x[I_VOL5])
        if decision == "LONG":
            sl = max(15.0, min(150.0, (ds if ds < 1e8 else vol) + 6))
            room = dr - 4 if dr < 1e8 else 4 * sl
        else:
            sl = max(15.0, min(150.0, (dr if dr < 1e8 else vol) + 6))
            room = ds - 4 if ds < 1e8 else 4 * sl
        # two kinds of trade:
        #   HOLD  - strong agreement (min+2 analysts) AND the trend analyst agrees: full size, big target, held up to 2h,
        #           stop moves to break-even and then locks profit as it runs
        #   QUICK - normal agreement or against the trend: half size, small target, out within 10 minutes
        n_side = n_long if decision == "LONG" else n_short
        tier = ""
        if decision:
            tier = "HOLD" if n_side >= self.min_confirm + 2 and votes["trend"][0] == decision else "QUICK"
        if tier == "HOLD":
            tp, hold, size, trail = max(2.5 * sl, min(400.0, room)), 7200, 1.0, True
        else:
            tp, hold, size, trail = max(1.2 * sl, 18.0), 600, 0.5, False
        return {
            "analysts": [{"key": k, "name": n, "vote": votes[k][0], "why": votes[k][1]} for k, n in ANALYSTS],
            "long": n_long, "short": n_short, "need": self.min_confirm,
            "decision": "" if veto else decision, "veto": veto, "tp": round(tp, 1), "sl": round(sl, 1),
            "tier": "" if veto else tier, "hold_sec": hold, "size": size, "trail": trail,
            "support": sup or None, "resistance": res or None, "rsi": round(rsi_val, 1) if rsi_val is not None else None,
            "time": int(now * 1000),
        }

    def signal(self, ctx: dict) -> Signal | None:
        a = self.analyze(ctx)
        if a is not None:
            ctx["arena"].master[ctx["sym"]] = a
        if not a or not a["decision"]:
            return None
        n = a["long"] if a["decision"] == "LONG" else a["short"]
        why = f"{a['tier']} · {n}/8 confirm: " + ", ".join(x["name"] for x in a["analysts"] if x["vote"] == a["decision"])
        return Signal(a["decision"], n / 8, why, a["tp"], a["sl"], a["hold_sec"], size=a["size"], trail=a["trail"], tier=a["tier"])


class Team(Strategy):
    key, name, style = "team", "Team (all bots vote)", "Ensemble"
    about = "Takes a trade when several bots agree, each vote weighted by that bot's recent win rate."

    def signal(self, ctx: dict) -> Signal | None:
        votes = ctx.get("votes") or {}
        arena: "Arena" = ctx["arena"]
        score, agree, why = 0.0, {"LONG": 0, "SHORT": 0}, []
        for k, s in votes.items():
            st = arena.stats[k]
            rec = st.recent or [1, 0]
            w = max(0.0, sum(rec) / len(rec) - 0.4) * s.strength  # bots doing worse than 40% get no say
            score += w if s.side == "LONG" else -w
            agree[s.side] += 1
            why.append(arena.by_key[k].name)
        side = "LONG" if score > 0 else "SHORT"
        if agree[side] >= 2 and abs(score) >= 0.15:
            return Signal(side, min(1.0, abs(score)), f"{agree[side]} bots agree: " + ", ".join(why[:3]), 40, 25, 600)
        return None


# A bot is only ranked or called "best" with at least this many closed trades AND a total result above zero that is
# unlikely to be luck: its average result after fees at least MIN_T standard errors above zero. A bot above zero by
# less than that is "unproven" - shown with its numbers, never ranked, never "best", never copied.
MIN_TRADES_FOR_RANKING = 20
MIN_T = 2.0
DUP_MS = 10_000  # the same trade stored twice (two servers on one database) is counted once
# Record filter: a bot stops TAKING signals on a coin where its last results there (taken + practice trades together)
# lose money after fees on average. It keeps practice-trading that coin, so it starts again once the results recover.
RECORD_WINDOW = 20  # last results per bot and coin that count
RECORD_MIN = 10  # results needed before the filter can skip a coin
# Risk guard per bot (see risk.RiskGate): signals it blocks are practice-traded only, like the record filter above.
ARENA_RISK = GateLimits(
    daily_loss=300.0,  # bps after fees summed over the UTC day: past -300 the bot only practices until midnight UTC
    loss_streak=5, streak_pause_sec=3600.0,  # 5 losses in a row: practice only for an hour
    max_dd=0.0, max_open=3, max_per_coin=1,  # at most 3 real trades open per bot (one per coin)
    max_stop_to_target=2.5,  # never take a trade whose stop is over 2.5x its target: one loss can't eat many wins
)

STRATEGIES: list[Strategy] = [AILearner(), WallBounce(), ImbalanceMomentum(), WhaleFollow(), Breakout(), Exhaustion(), TrendRider(), MasterTrader(), Team()]


def dedupe(rows: list[dict]) -> tuple[list[dict], int]:
    """Two servers sharing one database (a server move) each paper-trade the same signal and store it: the same bot,
    coin, side, entry, exit and result, opened and closed within a few seconds. Count it once. Rows stay stored."""
    kept: list[dict] = []
    last: dict[tuple, list[dict]] = {}
    dup = 0
    for r in rows:
        k = (r["bot"], r["symbol"], r["side"], round(float(r["entry"] or 0), 8), round(float(r["exit"] or 0), 8),
             round(float(r["net_bps"] or 0), 1))
        same = [x for x in last.get(k, []) if abs(int(x["opened"] or 0) - int(r["opened"] or 0)) <= DUP_MS
                and abs(int(x["closed"] or 0) - int(r["closed"] or 0)) <= DUP_MS and not x.get("_twin")]
        if same:
            same[0]["_twin"] = True  # one twin per stored row: a third copy still counts once more
            dup += 1
            continue
        kept.append(r)
        last.setdefault(k, []).append(r)
    for r in kept:
        r.pop("_twin", None)
    return kept, dup


# ---------------------------------------------------------------- arena
class Arena:
    def __init__(
        self, path: Path, brain: Brain, flows: Callable[[], dict[str, SymbolFlow]],
        walls: Callable[[str], dict | None], whale_thr: Callable[[SymbolFlow], float], wall_thr: Callable[[SymbolFlow], float],
        fee_bps: float = 5.0, slip_bps: float = 1.0, maker: bool = True, maker_fee_bps: float = 2.0, maker_wait: int = 20,
        master_confirm: int = 0, db: Any = None,
    ) -> None:
        self.db = db  # TradeDB: every closed trade is saved there and stats are rebuilt from it at start-up
        self.db_queue: list[dict] = []
        self.maker, self.maker_fee_bps, self.maker_wait = maker, maker_fee_bps, maker_wait
        if master_confirm:
            for st in STRATEGIES:
                if isinstance(st, MasterTrader):
                    st.min_confirm = max(3, min(8, master_confirm))
        self.path, self.brain, self.flows, self.walls = path, brain, flows, walls
        self.whale_thr, self.wall_thr = whale_thr, wall_thr
        self.fee_bps, self.slip_bps = fee_bps, slip_bps
        self.by_key = {s.key: s for s in STRATEGIES}
        self.stats: dict[str, Stats] = {s.key: Stats() for s in STRATEGIES}
        self.gates: dict[str, Head] = {s.key: Head(NF + 1, seed=11 + i) for i, s in enumerate(STRATEGIES)}
        self.gate_n: dict[str, int] = {s.key: 0 for s in STRATEGIES}
        self.open: dict[tuple[str, str], PaperPos] = {}
        self.cool: dict[tuple[str, str], float] = {}
        self.history: dict[str, deque] = {s.key: deque(maxlen=60) for s in STRATEGIES}
        self.record: dict[str, deque] = {}  # "bot|SYMBOL" -> last results in bps after fees (taken + practice)
        self.risk: dict[str, RiskGate] = {s.key: RiskGate(ARENA_RISK, unit="bps") for s in STRATEGIES}
        self.live: dict[str, dict[str, Signal]] = {}  # latest raw signal per strategy per coin
        self.started = time.time()
        self.master: dict[str, dict] = {}  # latest Master Trader checklist per coin
        self.tracking_since: int | None = None  # ms of the first stored trade (None = no trades yet)
        self.doubled = 0  # stored trades left out because another server stored the same trade (see dedupe)
        self.comparison = {s.key: Comparison() for s in STRATEGIES}
        self._load()
        self._load_db()

    # ---------- persistence ----------
    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            d = json.loads(self.path.read_text())
            for k, v in d.get("stats", {}).items():
                if k in self.stats:
                    self.stats[k] = Stats(**v)
            if d.get("nf") == NF:
                for k, v in d.get("gates", {}).items():
                    if k in self.gates:
                        self.gates[k].load(v)
                self.gate_n.update({k: int(v) for k, v in d.get("gate_n", {}).items() if k in self.gate_n})
            for k, v in d.get("history", {}).items():
                if k in self.history:
                    self.history[k].extend(v)
            self.started = float(d.get("started", self.started))
            for k, v in (d.get("risk") or {}).items():
                if k in self.risk:
                    self.risk[k].load(v)
            for k, v in (d.get("record") or {}).items():
                self.record[k] = deque((float(x) for x in v), maxlen=RECORD_WINDOW)
            for key, data in d.get("forward_v1", {}).items():
                if key in self.comparison:
                    self.comparison[key] = Comparison(**data)
            for raw in d.get("open", []):
                try:
                    pos = PaperPos(**raw)
                except TypeError:
                    continue
                if pos.strategy in self.stats:
                    self.open[(pos.strategy, pos.symbol)] = pos
        except Exception as e:
            log.warning("arena: could not load (%s) - starting fresh", e)

    def _load_db(self) -> None:
        """Rebuild every bot's results from the permanent trade table (survives restarts and redeploys)."""
        if not self.db or not getattr(self.db, "ok", False):
            return
        try:
            rows = self.db.trades()
        except Exception as e:
            log.warning("arena: could not read the trade database (%s)", e)
            return
        if not rows:
            return
        rows, self.doubled = dedupe(rows)
        fresh = {s.key: Stats() for s in STRATEGIES}
        for k, st in self.stats.items():  # practice-mode counts are not trades: keep them from the file
            fresh[k].shadow, fresh[k].shadow_wins, fresh[k].unfilled = st.shadow, st.shadow_wins, st.unfilled
        hist: dict[str, deque] = {s.key: deque(maxlen=60) for s in STRATEGIES}
        for r in rows:
            k = r["bot"]
            if k not in fresh:
                continue
            fresh[k].add(float(r["net_bps"] or 0), bool(r["right_dir"]), int(r["closed"]))
            hist[k].append({"symbol": r["symbol"], "side": r["side"], "entry": r["entry"], "exit": r["exit"], "opened": r["opened"],
                            "closed": r["closed"], "net_bps": round(float(r["net_bps"] or 0), 1), "win": bool(r["win"]),
                            "reason": r["reason"], "why": r["why"], "tier": r["tier"] or ""})
        self.stats, self.history = fresh, hist
        first = min(int(r["opened"] or r["closed"]) for r in rows) / 1000
        self.started = min(self.started, first)
        self.tracking_since = int(first * 1000)
        log.info("arena: rebuilt %d trades from the database (since %s)", len(rows), time.strftime("%Y-%m-%d %H:%M", time.gmtime(first)))

    def flush_db(self) -> None:
        """Write queued closed trades to the database (called from a worker thread)."""
        if not self.db or not self.db_queue:
            return
        rows = self.db_queue[:]  # trades closed while we write stay queued for next time
        try:
            self.db.add_trades(rows)
            del self.db_queue[:len(rows)]
        except Exception as e:
            log.warning("arena: could not save %d trades (%s)", len(rows), e)

    def save(self) -> None:
        d = {
            "forward_v1": {k: asdict(v) for k, v in self.comparison.items()},
            "stats": {k: asdict(v) for k, v in self.stats.items()},
            "nf": NF, "gates": {k: g.to_dict() for k, g in self.gates.items()},
            "gate_n": self.gate_n, "history": {k: list(v) for k, v in self.history.items()}, "started": self.started,
            # open paper trades survive a restart or redeploy and are closed by the normal rules afterwards
            "open": [asdict(p) for p in self.open.values()],
            "record": {k: [round(x, 1) for x in v] for k, v in self.record.items()},
            "risk": {k: g.to_dict() for k, g in self.risk.items()},
        }
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(d))
        tmp.replace(self.path)

    # ---------- gate (per-bot self learning) ----------
    def _gate_ok(self, key: str, x: list[float], strength: float) -> tuple[bool, float]:
        if self.gate_n[key] < 30:
            return True, 0.5  # still exploring: take every signal
        p = self.gates[key].predict(x + [strength])
        return p >= 0.5, p

    def record_ok(self, key: str, sym: str) -> bool:
        """False when this bot's recent results on this coin lose money after fees (see RECORD_WINDOW)."""
        r = self.record.get(f"{key}|{sym}")
        return not (r is not None and len(r) >= RECORD_MIN and sum(r) / len(r) < 0)

    def risk_ok(self, key: str, sym: str, sig: Signal, now: float) -> bool:
        """False when the bot's risk guard blocks a real trade (daily loss, losing streak, too many open, stop too wide)."""
        n = sum(1 for (k, _), p in self.open.items() if k == key and p.taken)
        on_coin = sum(1 for (k, s), p in self.open.items() if k == key and s == sym and p.taken)
        return self.risk[key].allow(now, open_total=n, open_coin=on_coin, stop_dist=float(sig.sl_bps), target_dist=float(sig.tp_bps))

    def skipping(self, key: str) -> list[str]:
        return sorted(k.split("|", 1)[1] for k in self.record if k.startswith(key + "|") and not self.record_ok(key, k.split("|", 1)[1]))

    # ---------- main step ----------
    def step(self, now: float, syms: list[str]) -> list[PaperPos]:
        """Returns newly opened arena orders eligible for demo copying."""
        flows = self.flows()
        opened: list[PaperPos] = []
        for key_sym, pos in list(self.open.items()):
            f = flows.get(pos.symbol)
            if f and f.last_price > 0:
                if pos.pending:
                    # Bucket extremes may precede submission. Require an actual later
                    # print through the limit and never revive an expired order.
                    if now >= pos.deadline:
                        del self.open[key_sym]
                        self.stats[pos.strategy].unfilled += 1
                        self.cool[key_sym] = now + 15
                    else:
                        for ts, price, *_ in reversed(f.recent_trades):
                            if ts <= pos.opened * 1000:
                                break
                            if ts <= now * 1000 and (price < pos.entry if pos.side == "LONG" else price > pos.entry):
                                pos.pending, pos.opened = False, now
                                break
                    continue
                self._manage(key_sym, pos, f.last_price, now)
        for sym in syms:
            f = flows.get(sym)
            if f is None or f.last_price <= 0:
                continue
            x = self.brain.features.get(sym)
            ctx = {"sym": sym, "flow": f, "price": f.last_price, "x": x, "now": int(now), "brain": self.brain,
                   "walls": self.walls(sym), "whale_thr": self.whale_thr(f), "wall_thr": self.wall_thr(f), "arena": self}
            votes: dict[str, Signal] = {}
            for s in STRATEGIES:
                if s.key == "team":
                    ctx["votes"] = votes
                try:
                    sig = s.signal(ctx)
                except Exception:
                    log.exception("strategy %s failed", s.key)
                    sig = None
                self.live.setdefault(s.key, {})
                if sig is None:
                    self.live[s.key].pop(sym, None)
                    continue
                self.live[s.key][sym] = sig
                if s.key != "team":
                    votes[s.key] = sig
                k = (s.key, sym)
                if k in self.open or now < self.cool.get(k, 0) or x is None:
                    continue
                taken, _ = self._gate_ok(s.key, x, sig.strength)
                taken = taken and self.record_ok(s.key, sym)  # losing on this coin lately: practice only
                taken = taken and self.risk_ok(s.key, sym, sig, now)  # risk guard says no: practice only
                book = f.book or {}
                limit = float(book.get("bid" if sig.side == "LONG" else "ask") or 0)
                if self.maker and limit > 0:
                    # limit order at the best bid/ask: fills only if the price comes to it
                    pos = PaperPos(s.key, sym, sig.side, limit, now, sig.tp_bps, sig.sl_bps, sig.hold_sec, sig.strength,
                                   sig.reason, list(x), taken, pending=True, deadline=now + self.maker_wait,
                                   size=sig.size, trail=sig.trail, tier=sig.tier)
                else:
                    pos = PaperPos(s.key, sym, sig.side, f.last_price * (1 + (self.slip_bps if sig.side == "LONG" else -self.slip_bps) / 1e4),
                                   now, sig.tp_bps, sig.sl_bps, sig.hold_sec, sig.strength, sig.reason, list(x), taken,
                                   size=sig.size, trail=sig.trail, tier=sig.tier)
                pos.maker_entry = pos.pending
                if taken:
                    cost = (self.maker_fee_bps if pos.pending else self.fee_bps + self.slip_bps)
                    cost += (self.maker_fee_bps + self.fee_bps + self.slip_bps) / 2
                    pos.decision = screen(f, now, s.key, sig.side, sig.tp_bps, sig.sl_bps, cost,
                                          x[I_TREND], x[I_ER], x[I_VOL5], x[I_RET300], x[I_FLOW10], x[I_FLOW60])
                self.open[k] = pos
                if taken and not self.copy_paused(s.key):
                    opened.append(pos)
        return opened

    def copy_paused(self, key: str) -> bool:
        # Keep collecting paper results during quarantine. Never erase losing history.
        st = self.stats[key]
        recent = list(self.history[key])[-20:]
        return st.trades >= 20 and (st.pnl_bps <= 0 or
                                    (len(recent) == 20 and sum(r["net_bps"] for r in recent) <= 0))

    def _manage(self, k: tuple[str, str], pos: PaperPos, px: float, now: float) -> None:
        d = 1 if pos.side == "LONG" else -1
        move = (px / pos.entry - 1) * 1e4 * d
        pos.best = max(pos.best, move)
        maker = self.maker if pos.maker_entry is None else pos.maker_entry
        entry_fee = self.maker_fee_bps if maker else self.fee_bps
        stop = trailing_stop(pos.best, pos.sl_bps, pos.trail, entry_fee + self.fee_bps)
        if move >= pos.tp_bps:
            reason = "Take profit"
        elif move <= stop:
            reason = "Stop loss" if stop <= -pos.sl_bps else "Locked profit" if stop > 0 else "Break-even stop"
        elif now - pos.opened >= pos.hold_sec:
            reason = "Time limit"
        else:
            return
        del self.open[k]
        raw = move  # direction right or wrong is judged on the plain price move
        if reason == "Take profit":
            # the target is a limit order: it fills at the target price, never better, even if the price jumped past it
            move = pos.tp_bps
            px = pos.entry * (1 + d * pos.tp_bps / 1e4)
        else:
            # stops and time exits are market orders: they pay slippage like the entry does
            px = px * (1 - d * self.slip_bps / 1e4)
        exit_fee = self.maker_fee_bps if reason == "Take profit" else self.fee_bps  # target = limit order, stop = market
        net = (px / pos.entry - 1) * 1e4 * d - entry_fee - exit_fee * (px / pos.entry)
        rk = f"{pos.strategy}|{pos.symbol}"
        self.record.setdefault(rk, deque(maxlen=RECORD_WINDOW)).append(net)
        win = net > 0
        # every result (taken or shadow) teaches the bot's gate which of its signals work
        g = self.gates[pos.strategy]
        g.scaler.observe(pos.x + [pos.strength])
        g.learn(pos.x + [pos.strength], int(win), int(now * 1000), weight=1.0 if win else 1.5)
        self.gate_n[pos.strategy] += 1
        st = self.stats[pos.strategy]
        if pos.taken:
            if pos.decision:
                self.comparison[pos.strategy].add(pos.decision, net, reason)
            self.risk[pos.strategy].on_close(net, now)
            st.add(net, raw > 0, int(now * 1000))
            rec = {
                "symbol": pos.symbol, "side": pos.side, "entry": round(pos.entry, 8), "exit": round(px, 8), "opened": int(pos.opened * 1000),
                "closed": int(now * 1000), "net_bps": round(net, 1), "win": win, "reason": reason, "why": pos.reason, "tier": pos.tier,
            }
            self.history[pos.strategy].append(rec)
            if self.tracking_since is None:
                self.tracking_since = rec["opened"]
            if self.db is not None:
                self.db_queue.append({**rec, "bot": pos.strategy, "right": raw > 0})
        else:
            st.shadow += 1
            st.shadow_wins += int(win)
        self.cool[k] = now + (30 if win else 90)

    # ---------- views ----------
    def board(self) -> list[dict]:
        out = []
        for s in STRATEGIES:
            st = self.stats[s.key]
            n = st.trades
            # profit factor = money won / money lost; undefined (None) with no losses yet - never divide by zero
            pf = st.gross_win / st.gross_loss if st.gross_loss > 0 else None
            rec = st.recent
            # ranking score: average profit per trade, shrunk towards 0 until there are ~30 trades
            score = (st.pnl_bps / n) * (n / (n + 30)) if n else -0.001  # untested bots sit between winners and losers
            out.append({
                "key": s.key, "name": s.name, "style": s.style, "about": s.about,
                "trades": n, "wins": st.wins, "win_rate": round(st.wins / n, 4) if n else None,
                "accuracy": round(st.right / n, 4) if n else None,
                "recent_win_rate": round(sum(rec) / len(rec), 4) if rec else None,
                "pnl_bps": round(st.pnl_bps, 1), "avg_bps": round(st.pnl_bps / n, 2) if n else None,
                "profit_factor": round(pf, 2) if pf is not None else None, "max_dd_bps": round(st.max_dd, 1),
                "no_losses": n > 0 and st.gross_loss == 0,
                "forward": self.comparison[s.key].view(), "copy_paused": self.copy_paused(s.key),
                "learned_from": self.gate_n[s.key], "gate_on": self.gate_n[s.key] >= 30,
                "shadow": st.shadow, "unfilled": st.unfilled, "skipping": self.skipping(s.key),
                "open": sum(1 for (k, _), p in self.open.items() if k == s.key and p.taken and not p.pending),
                "curve": st.curve[-120:], "score": round(score, 3), "risk": self.risk[s.key].state(time.time()),
                "signals_now": {sym: {"side": g.side, "strength": round(g.strength, 2), "why": g.reason} for sym, g in self.live.get(s.key, {}).items()},
            })
        # Only bots with MIN_TRADES_FOR_RANKING+ closed trades and an average above zero by MIN_T standard errors get a
        # rank. Everyone else is "warming up" (too few trades), "unproven" (above zero, but it could be luck) or "below
        # zero" - never ranked, never "best".
        for r in out:
            t = self.stats[r["key"]].t_stat()
            r["t"] = None if t is None or math.isinf(t) else round(t, 2)
            if r["trades"] < MIN_TRADES_FOR_RANKING:
                r["status"] = "warming"
            elif r["pnl_bps"] <= 0:
                r["status"] = "below_zero"
            else:
                r["status"] = "ranked" if t is not None and t >= MIN_T else "unproven"
        order = {"ranked": 0, "unproven": 1, "below_zero": 2, "warming": 3}
        out.sort(key=lambda r: (order[r["status"]], 0 if r["status"] != "warming" else -r["trades"], -r["score"]))
        n = 0
        for r in out:
            if r["status"] == "ranked":
                n += 1
                r["rank"] = n
            else:
                r["rank"] = None
        return out

    def best(self, min_trades: int = MIN_TRADES_FOR_RANKING) -> str | None:
        """The top-ranked bot, or None. Never a bot under the threshold or with a total result at or below zero."""
        b = [r for r in self.board() if r["status"] == "ranked" and not r["copy_paused"] and r["trades"] >= max(min_trades, MIN_TRADES_FOR_RANKING)
             and r["pnl_bps"] > 0 and (r["avg_bps"] or 0) > 0]
        b.sort(key=lambda r: r["score"], reverse=True)
        return b[0]["key"] if b else None

    def view(self) -> dict:
        return {"started": int(self.started * 1000), "tracking_since": self.tracking_since, "min_trades": MIN_TRADES_FOR_RANKING,
                "min_t": MIN_T, "doubled": self.doubled,
                "fee_bps": self.fee_bps, "maker": self.maker, "maker_fee_bps": self.maker_fee_bps,
                "board": self.board(), "master": self.master,
                "best": self.best(), "recent": {k: list(v)[-15:][::-1] for k, v in self.history.items()}}


