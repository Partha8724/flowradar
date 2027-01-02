"""Prospective comparisons only. No order or account access."""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field


def quote(flow, now):
    if not flow.book_hist or not flow.recent_trades:
        return None
    if not (0 <= now - flow.book_hist[-1][0] <= 5 and
            -1 <= now - flow.recent_trades[-1][0] / 1000 <= 5):
        return None
    bid, ask = flow.book.get("bid"), flow.book.get("ask")
    if not bid or not ask or not 0 < bid < ask < math.inf:
        return None
    return bid, ask


def screen(flow, now, key, side, target, stop, cost, trend, efficiency, vol, ret5, fast, slow):
    """Freeze the decision before entry. Never use an exit or a future candle."""
    prices = quote(flow, now)
    if not prices or not all(map(math.isfinite, (trend, efficiency, vol, ret5, fast, slow, target, stop, cost))):
        return "Missing or stale data"
    bid, ask = prices
    if min(flow.book.get("bid_usd", 0), flow.book.get("ask_usd", 0)) < 10000:
        return "Thin book"
    if (ask / bid - 1) * 10000 > min(5, target / 5):
        return "Wide spread"
    if target - cost < .7 * (stop + cost):
        return "Net reward below 0.7× risk"
    if vol <= 0 or vol > 2 * stop:
        return "Volatility outside range"
    direction = 1 if side == "LONG" else -1
    if key in ("fade", "wall"):
        if efficiency > .45 or direction * fast <= 0:
            return "Reversal unconfirmed"
    elif efficiency < .25 or direction * trend <= 0 or direction * ret5 <= 0:
        return "Trend unconfirmed"
    elif direction * fast <= 0 or direction * slow <= 0:
        return "Flow disagreement"
    return "Pass"


@dataclass
class Comparison:
    total: int = 0
    net: float = 0
    kept: int = 0
    kept_net: float = 0
    wins: int = 0
    peak: float = 0
    drawdown: float = 0
    reasons: dict = field(default_factory=dict)
    exits: dict = field(default_factory=dict)

    def add(self, decision, net, exit_reason):
        self.total += 1
        self.net += net
        self.exits[exit_reason] = self.exits.get(exit_reason, 0) + net
        if decision != "Pass":
            self.reasons[decision] = self.reasons.get(decision, 0) + 1
            return
        self.kept += 1
        self.kept_net += net
        self.wins += int(net > 0)
        self.peak = max(self.peak, self.kept_net)
        self.drawdown = max(self.drawdown, self.peak - self.kept_net)

    def view(self):
        return dict(total=self.total, kept=self.kept, wins=self.wins, net=round(self.net, 2),
                    kept_net=round(self.kept_net, 2), drawdown=round(self.drawdown, 2),
                    reasons=dict(Counter(self.reasons).most_common()),
                    exits={k: round(v, 2) for k, v in self.exits.items()})
