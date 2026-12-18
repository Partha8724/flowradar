"""Risk limits and the kill switch for the strategy bots (paper money).

- per trade: at most RISK_PER_TRADE of a bot's capital is at risk (sizing in sim.BotBook)
- per bot: drawdown past RISK_BOT_MAX_DD pauses that bot (sim.BotBook)
- portfolio: total drawdown past RISK_PORTFOLIO_MAX_DD pauses all bots
- daily: losses past RISK_DAILY_LOSS of capital in one UTC day stop new trades until the next day
- kill switch: a config flag or one owner-only action stops all new orders and closes open paper positions
- stale data: no new trades on candles older than two bar lengths

RiskGate (below) is the shared guard every paper bot uses before it takes a new trade: a daily loss limit, a pause
after a run of losses, a drawdown pause, a cap on open trades (in total and per coin) and a cap on how wide a stop
may be compared with its target, so one loss can't wipe out many wins. position_size() sizes a trade so that
hitting the stop loses a fixed share of the account. atr_stop() puts a stop a set number of ATRs away, so the stop
is wider on a wild coin and tighter on a calm one.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field


@dataclass
class RiskLimits:
    risk_per_trade: float = 0.01
    bot_max_dd: float = 0.15
    portfolio_max_dd: float = 0.20
    daily_loss: float = 0.03


@dataclass
class RiskState:
    limits: RiskLimits = field(default_factory=RiskLimits)
    kill_flag: bool = False  # STRATEGY_KILL_SWITCH=1
    killed_by: str = ""
    killed_at: float = 0.0
    portfolio_paused: str = ""
    day: str = ""
    day_start_equity: float = 0.0

    @property
    def killed(self) -> bool:
        return self.kill_flag or bool(self.killed_by)

    def kill(self, who: str) -> None:
        self.killed_by, self.killed_at = who, time.time()

    def resume(self) -> None:
        self.killed_by, self.killed_at = "", 0.0

    def check(self, total_equity: float, total_capital: float, peak: float, now: float | None = None) -> str:
        """Returns why new trades are blocked right now ("" = allowed)."""
        if self.killed:
            return "Kill switch is on"
        if peak > 0 and (peak - total_equity) / peak >= self.limits.portfolio_max_dd:
            self.portfolio_paused = f"Portfolio drawdown reached {self.limits.portfolio_max_dd * 100:.0f}%"
        if self.portfolio_paused:
            return self.portfolio_paused
        day = time.strftime("%Y-%m-%d", time.gmtime(now if now is not None else time.time()))
        if day != self.day:
            self.day, self.day_start_equity = day, total_equity
        if total_capital and (self.day_start_equity - total_equity) / total_capital >= self.limits.daily_loss:
            return f"Daily loss limit of {self.limits.daily_loss * 100:.0f}% reached"
        return ""


def stale(candles: list[list[float]], bar_ms: int, now_ms: float) -> bool:
    """The newest closed candle is older than two bar lengths -> data is stale, do not trade."""
    if not candles:
        return True
    return now_ms - (candles[-1][0] + bar_ms) > 2 * bar_ms


# ---------------------------------------------------------------- shared helpers for every paper bot
def position_size(equity: float, risk_frac: float, entry: float, stop: float, max_notional_frac: float = 1.0) -> float:
    """Coins to buy or sell so that the stop loses risk_frac of equity, never more than max_notional_frac of equity
    in total value. 0 when the numbers make no sense (no equity, no distance to the stop)."""
    if equity <= 0 or risk_frac <= 0 or entry <= 0 or stop <= 0:
        return 0.0
    dist = abs(entry - stop)
    if dist <= 0:
        return 0.0
    return max(0.0, min(equity * risk_frac / dist, equity * max_notional_frac / entry))


def atr_stop(side: str, entry: float, atr: float, mult: float) -> float:
    """A stop mult ATRs away from the entry, on the losing side."""
    return entry - mult * atr if side == "LONG" else entry + mult * atr


def stop_ok(stop_dist: float, target_dist: float, max_ratio: float) -> bool:
    """False when the stop is more than max_ratio times as far as the target (one loss would eat that many wins)."""
    return target_dist > 0 and stop_dist >= 0 and stop_dist <= max_ratio * target_dist


@dataclass
class GateLimits:
    daily_loss: float = 0.03  # stop new trades for the rest of the UTC day after losing this much (share, or bps for arena)
    loss_streak: int = 4  # this many losses in a row ...
    streak_pause_sec: float = 6 * 3600  # ... pause new trades this long
    max_dd: float = 0.15  # stop new trades while equity is this far below its peak (share)
    max_open: int = 5  # open trades at once
    max_per_coin: int = 1  # open trades on one coin at once
    max_stop_to_target: float = 0.0  # 0 = no cap; else skip trades whose stop is this many times wider than the target


@dataclass
class RiskGate:
    """Decides whether a bot may take one more trade, and remembers why not. Works in money (daily_loss as a share
    of the day's starting equity) or, with unit="bps", in summed basis points per trade (for the order-flow bots)."""
    limits: GateLimits = field(default_factory=GateLimits)
    unit: str = "money"  # "money" or "bps"
    day: str = ""
    day_start: float = 0.0  # equity at the start of the UTC day (money) - unused for bps
    day_pnl: float = 0.0  # result so far today (money or bps)
    streak: int = 0  # losses in a row
    paused_until: float = 0.0  # loss-streak pause end (unix seconds)
    peak: float = 0.0
    blocked: int = 0  # trades skipped by this gate (for the page)
    last_reason: str = ""

    def _roll(self, now: float, equity: float) -> None:
        day = time.strftime("%Y-%m-%d", time.gmtime(now))
        if day != self.day:
            self.day, self.day_start, self.day_pnl = day, equity, 0.0

    def on_close(self, pnl: float, now: float, equity: float = 0.0) -> None:
        """Call once for every closed trade (pnl in money or bps, after costs)."""
        self._roll(now, equity - pnl)
        self.day_pnl += pnl
        if pnl < 0:
            self.streak += 1
            if self.limits.loss_streak and self.streak >= self.limits.loss_streak:
                self.paused_until = now + self.limits.streak_pause_sec
                self.streak = 0
        else:
            self.streak = 0
        self.peak = max(self.peak, equity)

    def reason(self, now: float, equity: float = 0.0, open_total: int = 0, open_coin: int = 0,
               stop_dist: float | None = None, target_dist: float | None = None) -> str:
        """Why a new trade is not allowed right now ("" = allowed)."""
        L = self.limits
        self._roll(now, equity)
        self.peak = max(self.peak, equity)
        if self.unit == "bps":
            if L.daily_loss and self.day_pnl <= -L.daily_loss:
                return f"Daily loss limit reached ({self.day_pnl:.0f} bps today)"
        elif L.daily_loss and self.day_start > 0 and -self.day_pnl >= L.daily_loss * self.day_start:
            return f"Daily loss limit of {L.daily_loss * 100:.0f}% reached"
        if now < self.paused_until:
            return f"Paused after {L.loss_streak} losses in a row"
        if self.unit == "money" and L.max_dd and self.peak > 0 and (self.peak - equity) / self.peak >= L.max_dd:
            return f"Drawdown limit of {L.max_dd * 100:.0f}% reached"
        if L.max_open and open_total >= L.max_open:
            return f"Already {open_total} trades open (limit {L.max_open})"
        if L.max_per_coin and open_coin >= L.max_per_coin:
            return "Already in a trade on this coin"
        if L.max_stop_to_target and stop_dist is not None and target_dist is not None \
                and not stop_ok(stop_dist, target_dist, L.max_stop_to_target):
            return f"Stop is more than {L.max_stop_to_target:g}x wider than the target"
        return ""

    def allow(self, now: float, **kw: float) -> bool:
        r = self.reason(now, **kw)
        if r:
            self.blocked += 1
        self.last_reason = r
        return not r

    def state(self, now: float, equity: float = 0.0) -> dict:
        self._roll(now, equity)
        return {"day_pnl": round(self.day_pnl, 2), "streak": self.streak,
                "paused_until": int(self.paused_until * 1000) if self.paused_until > now else None,
                "blocked": self.blocked, "reason": self.reason(now, equity)}

    def to_dict(self) -> dict:
        return {"day": self.day, "day_start": self.day_start, "day_pnl": self.day_pnl, "streak": self.streak,
                "paused_until": self.paused_until, "peak": self.peak, "blocked": self.blocked}

    def load(self, d: dict) -> None:
        for k in ("day", "day_start", "day_pnl", "streak", "paused_until", "peak", "blocked"):
            if k in d:
                setattr(self, k, type(getattr(self, k))(d[k]))
