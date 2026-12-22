"""How many different people opened FlowRadar each day, for the owner only. No cookies and no tracking company.

A visitor is a one-way hash of address + browser + a random value that changes every day, so nobody can be followed from
one day to the next. Today's hashes are deleted when the day ends; only the number stays."""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import time
from typing import Any

KEY = "visits.v1"
DAYS = 90
MAX_SEEN = 20_000  # per day; beyond this only the count of the first 20,000 is kept (small server)
BOTS = re.compile(r"bot|crawl|spider|slurp|headless|lighthouse|uptime|monitor|curl|python|preview|facebookexternalhit", re.I)


def day_of(t: float) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(t))


class Visits:
    def __init__(self, db: Any) -> None:
        self.db, self.dirty = db, False
        self.day, self.salt, self.seen, self.days = "", "", set(), {}
        try:
            d = json.loads(db.get(KEY) or "{}") if db is not None else {}
            self.day, self.salt, self.seen, self.days = d.get("day", ""), d.get("salt", ""), set(d.get("seen") or []), dict(d.get("days") or {})
        except (ValueError, AttributeError):
            pass

    def add(self, ip: str, agent: str, now: float | None = None) -> None:
        if not agent or BOTS.search(agent):
            return
        day = day_of(now or time.time())
        if day != self.day:
            self.day, self.salt, self.seen = day, secrets.token_hex(16), set()
            self.days = dict(sorted(self.days.items())[-DAYS + 1:])
            self.dirty = True
        h = hashlib.sha256(f"{self.salt}|{ip}|{agent}".encode()).hexdigest()[:12]
        if h not in self.seen and len(self.seen) < MAX_SEEN:
            self.seen.add(h)
            self.days[day] = len(self.seen)
            self.dirty = True

    def save(self) -> None:
        if self.dirty and self.db is not None:
            self.dirty = False
            self.db.put(KEY, json.dumps({"day": self.day, "salt": self.salt, "seen": sorted(self.seen), "days": self.days}))
