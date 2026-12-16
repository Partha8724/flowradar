"""Risk limits and the kill switch for the strategy bots (paper money).

- per trade: at most RISK_PER_TRADE of a bot's capital is at risk (sizing in sim.BotBook)
- per bot: drawdown past RISK_BOT_MAX_DD pauses that bot (sim.BotBook)
- portfolio: total drawdown past RISK_PORTFOLIO_MAX_DD pauses all bots
- daily: losses past RISK_DAILY_LOSS of capital in one UTC day stop new trades until the next day
- kill switch: a config flag or one owner-only action stops all new orders and closes open paper positions
- stale data: no new trades on candles older than two bar lengths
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
