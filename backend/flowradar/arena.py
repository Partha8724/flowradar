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
from typing import Callable

from .bot import NF, Brain, OnlineModel
from .engine import SymbolFlow

log = logging.getLogger("flowradar.arena")


@dataclass
class Signal:
    side: str  # LONG / SHORT
    strength: float  # 0..1
    reason: str
    tp_bps: float
    sl_bps: float
    hold_sec: int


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
    recent: list = field(default_factory=list)  # last 50 taken results: 1 win / 0 loss
    curve: list = field(default_factory=list)  # [time_ms, cumulative bps] every trade (last 300)

    def add(self, net_bps: float, right: bool, t_ms: int) -> None:
        self.trades += 1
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
    about = "Online model on 15 order-book & flow features, learns every 5 seconds from what the price really did."

    def signal(self, ctx: dict) -> Signal | None:
        brain: Brain = ctx["brain"]
        sig = brain.signals.get(ctx["sym"])
        ok, _ = brain.ready()
        if not ok or not sig:
            return None
        p = sig["p"]
        if p >= 0.62:
            return Signal("LONG", min(1.0, (p - 0.5) * 4), ", ".join(sig["reasons"][:2]) or "model says up", 40, 25, 600)
        if p <= 0.38:
            return Signal("SHORT", min(1.0, (0.5 - p) * 4), ", ".join(sig["reasons"][:2]) or "model says down", 40, 25, 600)
        return None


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
        near, flow60, flow10 = x[1], x[5], x[4]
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
    about = "Buys a break of the 15-minute high (sells a break of the low) when volume spikes and buyers/sellers agree."

    def signal(self, ctx: dict) -> Signal | None:
        f, now, px, x = ctx["flow"], ctx["now"], ctx["price"], ctx["x"]
        if x is None or px <= 0:
            return None
        hi, lo = _range(f, now - 900, now - 60)  # range of the 15 minutes before the last minute
        if not hi or not lo:
            return None
        spike, flow60 = x[10], x[5]
        if px > hi and spike > 1.0 and flow60 > 0.25:
            return Signal("LONG", min(1.0, flow60 + 0.3), f"broke 15m high {hi:g} on {math.expm1(spike):.1f}x volume", 45, 25, 900)
        if px < lo and spike > 1.0 and flow60 < -0.25:
            return Signal("SHORT", min(1.0, -flow60 + 0.3), f"broke 15m low {lo:g} on {math.expm1(spike):.1f}x volume", 45, 25, 900)
        return None


class Exhaustion(Strategy):
    key, name, style = "fade", "Exhaustion Fade", "Mean reversion"
    about = "Fades a sharp 5-minute move once the pushing side runs out of steam and the book leans the other way."

    def signal(self, ctx: dict) -> Signal | None:
        x = ctx["x"]
        if x is None:
            return None
        ret300, flow10, near = x[9], x[4], x[1]
        if ret300 > 60 and flow10 < -0.2 and near < 0:
            return Signal("SHORT", min(1.0, ret300 / 150), f"up {ret300:.0f}bps in 5m, buyers fading", 35, 30, 600)
        if ret300 < -60 and flow10 > 0.2 and near > 0:
            return Signal("LONG", min(1.0, -ret300 / 150), f"down {-ret300:.0f}bps in 5m, sellers fading", 35, 30, 600)
        return None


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


STRATEGIES: list[Strategy] = [AILearner(), WallBounce(), ImbalanceMomentum(), WhaleFollow(), Breakout(), Exhaustion(), Team()]


# ---------------------------------------------------------------- arena
class Arena:
    def __init__(
        self, path: Path, brain: Brain, flows: Callable[[], dict[str, SymbolFlow]],
        walls: Callable[[str], dict | None], whale_thr: Callable[[SymbolFlow], float], wall_thr: Callable[[SymbolFlow], float],
        fee_bps: float = 5.0, slip_bps: float = 1.0,
    ) -> None:
        self.path, self.brain, self.flows, self.walls = path, brain, flows, walls
        self.whale_thr, self.wall_thr = whale_thr, wall_thr
        self.fee_bps, self.slip_bps = fee_bps, slip_bps
        self.by_key = {s.key: s for s in STRATEGIES}
        self.stats: dict[str, Stats] = {s.key: Stats() for s in STRATEGIES}
        self.gates: dict[str, OnlineModel] = {s.key: OnlineModel(NF + 1, lr=0.05) for s in STRATEGIES}
        self.gate_n: dict[str, int] = {s.key: 0 for s in STRATEGIES}
        self.open: dict[tuple[str, str], PaperPos] = {}
        self.cool: dict[tuple[str, str], float] = {}
        self.history: dict[str, deque] = {s.key: deque(maxlen=60) for s in STRATEGIES}
        self.live: dict[str, dict[str, Signal]] = {}  # latest raw signal per strategy per coin
        self.started = time.time()
        self._load()

    # ---------- persistence ----------
    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            d = json.loads(self.path.read_text())
            for k, v in d.get("stats", {}).items():
                if k in self.stats:
                    self.stats[k] = Stats(**v)
            for k, v in d.get("gates", {}).items():
                if k in self.gates:
                    g = OnlineModel(NF + 1, lr=0.05)
                    if len(v.get("w", [])) == NF + 1:
                        g.w, g.b, g.count = v["w"], v["b"], v["count"]
                        g.mean, g.m2, g.g2 = v["mean"], v["m2"], v["g2"]
                    self.gates[k] = g
            self.gate_n.update({k: int(v) for k, v in d.get("gate_n", {}).items() if k in self.gate_n})
            for k, v in d.get("history", {}).items():
                if k in self.history:
                    self.history[k].extend(v)
            self.started = float(d.get("started", self.started))
        except Exception as e:
            log.warning("arena: could not load (%s) - starting fresh", e)

    def save(self) -> None:
        d = {
            "stats": {k: asdict(v) for k, v in self.stats.items()},
            "gates": {k: {"w": g.w, "b": g.b, "count": g.count, "mean": g.mean, "m2": g.m2, "g2": g.g2} for k, g in self.gates.items()},
            "gate_n": self.gate_n, "history": {k: list(v) for k, v in self.history.items()}, "started": self.started,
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

    # ---------- main step ----------
    def step(self, now: float, syms: list[str]) -> list[PaperPos]:
        """Returns paper positions opened this step (taken ones are what followers copy)."""
        flows = self.flows()
        opened: list[PaperPos] = []
        for key_sym, pos in list(self.open.items()):
            f = flows.get(pos.symbol)
            if f and f.last_price > 0:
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
                pos = PaperPos(s.key, sym, sig.side, f.last_price * (1 + (self.slip_bps if sig.side == "LONG" else -self.slip_bps) / 1e4),
                               now, sig.tp_bps, sig.sl_bps, sig.hold_sec, sig.strength, sig.reason, list(x), taken)
                self.open[k] = pos
                if taken:
                    opened.append(pos)
        return opened

    def _manage(self, k: tuple[str, str], pos: PaperPos, px: float, now: float) -> None:
        d = 1 if pos.side == "LONG" else -1
        move = (px / pos.entry - 1) * 1e4 * d
        if move >= pos.tp_bps:
            reason = "Take profit"
        elif move <= -pos.sl_bps:
            reason = "Stop loss"
        elif now - pos.opened >= pos.hold_sec:
            reason = "Time limit"
        else:
            return
        del self.open[k]
        net = move - 2 * self.fee_bps
        win = net > 0
        # every result (taken or shadow) teaches the bot's gate which of its signals work
        self.gates[pos.strategy].observe(pos.x + [pos.strength])
        self.gates[pos.strategy].learn(pos.x + [pos.strength], int(win), weight=1.0 if win else 1.5)
        self.gate_n[pos.strategy] += 1
        st = self.stats[pos.strategy]
        if pos.taken:
            st.add(net, move > 0, int(now * 1000))
            self.history[pos.strategy].append({
                "symbol": pos.symbol, "side": pos.side, "entry": round(pos.entry, 8), "exit": px, "opened": int(pos.opened * 1000),
                "closed": int(now * 1000), "net_bps": round(net, 1), "win": win, "reason": reason, "why": pos.reason,
            })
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
            pf = st.gross_win / st.gross_loss if st.gross_loss > 0 else (None if st.gross_win == 0 else 99.0)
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
                "learned_from": self.gate_n[s.key], "gate_on": self.gate_n[s.key] >= 30,
                "shadow": st.shadow, "open": sum(1 for (k, _), p in self.open.items() if k == s.key and p.taken),
                "curve": st.curve[-120:], "score": round(score, 3),
                "signals_now": {sym: {"side": g.side, "strength": round(g.strength, 2), "why": g.reason} for sym, g in self.live.get(s.key, {}).items()},
            })
        out.sort(key=lambda r: r["score"], reverse=True)
        for i, r in enumerate(out):
            r["rank"] = i + 1
        return out

    def best(self, min_trades: int = 30) -> str | None:
        b = [r for r in self.board() if r["trades"] >= min_trades and (r["avg_bps"] or 0) > 0]
        return b[0]["key"] if b else None

    def view(self) -> dict:
        return {"started": int(self.started * 1000), "fee_bps": self.fee_bps, "board": self.board(),
                "best": self.best(), "recent": {k: list(v)[-15:][::-1] for k, v in self.history.items()}}

