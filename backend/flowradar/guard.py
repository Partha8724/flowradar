"""Daily loss limit and cool-down for orders placed through FlowRadar (your own Binance key, demo or real).

- Daily loss limit (USDT): when the account's value has fallen this much since the first order of the UTC day,
  FlowRadar places no new orders until 00:00 UTC. Closing orders (reduce-only, "Close position") always go through.
- Cool-down (minutes): while the account is down on the day, new orders must be at least this far apart,
  so one loss can't turn into a fast string of revenge trades.
- A stricter setting starts at once. A looser one (higher limit, shorter cool-down, or off) starts at the next
  00:00 UTC, so the limit can't be switched off in the heat of a losing day.
- Account value = futures wallet + unrealised profit for futures orders, and the USDT value of all spot balances
  for spot orders, read from Binance right before the order. Each market has its own day.
Settings and the day's state are kept in a small JSON file per account, so a restart doesn't reset them.
"""
from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger("flowradar.guard")


def utc_day(now: float) -> str:
    return datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%d")


def next_midnight(now: float) -> float:
    d = datetime.fromtimestamp(now, timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    return d.timestamp() + 86400


class GuardBlocked(Exception):
    pass


class LossGuard:
    def __init__(self, path: str | Path | None, daily_loss_usd: float = 0.0, cooldown_min: float = 0.0) -> None:
        self.path = Path(path) if path else None
        self.daily_loss_usd = max(0.0, float(daily_loss_usd or 0))
        self.cooldown_min = max(0.0, float(cooldown_min or 0))
        self.pending: dict | None = None  # a looser setting waiting for 00:00 UTC: {"daily_loss_usd", "cooldown_min", "from"}
        self.days: dict[str, dict] = {}  # market -> {"day", "start", "last_order", "blocked"}
        self._load()

    # ---------- settings ----------
    @staticmethod
    def _looser(new_loss: float, new_cool: float, old_loss: float, old_cool: float) -> bool:
        loss_looser = old_loss > 0 and (new_loss == 0 or new_loss > old_loss)
        cool_looser = old_cool > 0 and new_cool < old_cool
        return loss_looser or cool_looser

    def set(self, daily_loss_usd: float, cooldown_min: float, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        loss = max(0.0, float(daily_loss_usd or 0))
        cool = max(0.0, min(24 * 60.0, float(cooldown_min or 0)))
        if self._looser(loss, cool, self.daily_loss_usd, self.cooldown_min):
            # apply the stricter half now, keep the looser half for the next UTC day
            self.daily_loss_usd = loss if (loss and (not self.daily_loss_usd or loss < self.daily_loss_usd)) else self.daily_loss_usd
            self.cooldown_min = max(cool, self.cooldown_min)
            self.pending = {"daily_loss_usd": loss, "cooldown_min": cool, "from": next_midnight(now)}
        else:
            self.daily_loss_usd, self.cooldown_min, self.pending = loss, cool, None
        self._save()
        return self.view(now)

    def _roll(self, now: float) -> None:
        if self.pending and now >= self.pending["from"]:
            self.daily_loss_usd, self.cooldown_min = self.pending["daily_loss_usd"], self.pending["cooldown_min"]
            self.pending = None
            self._save()

    # ---------- orders ----------
    @property
    def active(self) -> bool:
        return bool(self.daily_loss_usd or self.cooldown_min or self.pending)

    def check(self, market: str, equity: float, now: float | None = None) -> None:
        """Raises GuardBlocked with the reason if a new (opening) order must wait. Call it right before sending."""
        now = time.time() if now is None else now
        self._roll(now)
        day = utc_day(now)
        st = self.days.get(market)
        if not st or st.get("day") != day:
            st = self.days[market] = {"day": day, "start": equity, "last_order": 0.0, "blocked": False}
            self._save()
        loss = st["start"] - equity
        if st.get("blocked") or (self.daily_loss_usd and loss >= self.daily_loss_usd):
            if not st.get("blocked"):
                st["blocked"] = True
                self._save()
            until = datetime.fromtimestamp(next_midnight(now), timezone.utc).strftime("%H:%M UTC")
            raise GuardBlocked(f"Daily loss limit reached: your {market} account is down ${loss:,.2f} today "
                               f"(limit ${self.daily_loss_usd:,.2f}). New orders open again at {until}. Closing orders still work.")
        if self.cooldown_min and loss > 0 and st.get("last_order"):
            wait = st["last_order"] + self.cooldown_min * 60 - now
            if wait > 0:
                raise GuardBlocked(f"Cool-down: your {market} account is down ${loss:,.2f} today, so orders are at least "
                                   f"{self.cooldown_min:g} minutes apart. Next order in {int(wait // 60)} min {int(wait % 60)} s.")

    def placed(self, market: str, now: float | None = None) -> None:
        now = time.time() if now is None else now
        st = self.days.get(market)
        if st is not None:
            st["last_order"] = now
            self._save()

    def view(self, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        self._roll(now)
        day = utc_day(now)
        return {"daily_loss_usd": self.daily_loss_usd, "cooldown_min": self.cooldown_min,
                "pending": ({**self.pending, "from": int(self.pending["from"] * 1000)} if self.pending else None),
                "today": {m: {"start": round(s["start"], 2), "blocked": bool(s.get("blocked"))}
                          for m, s in self.days.items() if s.get("day") == day}}

    # ---------- file ----------
    def _load(self) -> None:
        if not self.path or not self.path.exists():
            return
        try:
            d = json.loads(self.path.read_text())
            self.daily_loss_usd = float(d.get("daily_loss_usd", self.daily_loss_usd))
            self.cooldown_min = float(d.get("cooldown_min", self.cooldown_min))
            self.pending = d.get("pending")
            self.days = d.get("days") or {}
        except (OSError, ValueError, TypeError) as e:
            log.warning("guard settings unreadable (%s), keeping defaults", e)

    def _save(self) -> None:
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"daily_loss_usd": self.daily_loss_usd, "cooldown_min": self.cooldown_min,
                                       "pending": self.pending, "days": self.days}))
            tmp.replace(self.path)
        except OSError as e:
            log.warning("could not save guard settings: %s", e)
