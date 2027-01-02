"""Shared Binance spot forward test. Only reads market data, never submits orders."""
import asyncio
import json
import logging
import math
import time

from .forward import quote
from .universe import is_stock_token

EXCLUDE = set("USDC FDUSD USDP USD1 DAI TUSD USDE USDS U EUR EURI GBP TRY BRL AUD MXN ZAR XUSD RLUSD".split())
FEE, SLIP = .001, .0005


def qualifies(row, day, bid, ask):
    return (row["symbol"].endswith("USDT") and row["base"] not in EXCLUDE and not is_stock_token(row["base"])
            and "5m" not in row["collecting"] and ask / bid <= 1.001
            and abs(row["price"] / ask - 1) < .01 and abs(row["chg24h"]) <= 20
            and row["volume_usd"] >= 100000 and row["trades"] >= 100
            and day.get("volume_usd", 0) >= 500000 and day.get("net_usd", 0) > 0
            and row["spike"] >= 2 and row["buy_usd"] >= 1.5 * row["sell_usd"] >= 0)


def continuous(flow, now):
    """Reject observed holes in the retained trade tape, including a replayed last print."""
    recent = [t[0] / 1000 for t in flow.recent_trades if t[0] >= (now-30)*1000]
    if not recent or not 0 <= now-recent[-1] <= 2:
        return False
    # Fast pairs may rotate through the entire 400-print buffer in under 30s.
    limit = getattr(flow.recent_trades, "maxlen", None)
    if len(recent) < 2 or (recent[0] > now-25 and len(recent) != limit):
        return False
    return all(0 <= b-a <= 5 for a, b in zip(recent, recent[1:]))


class VolumeTrial:
    def __init__(self, path):
        self.path = path
        self.watch = {}
        self.days = {}
        self.last = 0
        self.cool_until = {}
        self.blocked = 0
        self.status = "Waiting for spot data"
        self.state = dict(balance=10., peak=10., drawdown=0., position=None, cooldown=0, day=-1,
                          start=10., count=0, total=0, wins=0, history=[], since=0)
        if path.exists():
            saved = json.loads(path.read_text())
            if not self.state.keys() <= saved.keys() or not math.isfinite(saved["balance"]):
                raise ValueError("Invalid paper state")
            self.state = saved
        for trade in self.state["history"]:
            if trade["reason"] == "Data gap":
                self.cool_until[trade["symbol"]] = trade["closed"] + 1800
        self.gap = bool(self.state["position"])

    def save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, allow_nan=False))
        tmp.replace(self.path)

    def view(self):
        s = self.state
        gaps = [r for r in s["history"] if r["reason"] == "Data gap"]
        return dict(gap_count=len(gaps), gap_pnl=sum(r["pnl"] for r in gaps),
                    reviewed=len(s["history"]), blocked=self.blocked, balance=s["balance"], drawdown=s["drawdown"], trades=s["total"], wins=s["wins"],
                    since=s["since"], updated=self.last, status=self.status, history=s["history"][-10:][::-1])

    def step(self, now, rows, flows):
        if now <= self.last:
            return
        s = self.state
        day = int(now // 86400)
        if self.last and now - self.last >= 15:
            self.watch.clear()
            self.days.clear()
            self.gap = bool(s["position"])
        if s["day"] != day:
            self.days.clear()
            self.watch.clear()
            s.update(day=day, start=s["balance"], count=0)
        self.last = now
        if not s["since"]:
            s["since"] = now
        p = s["position"]
        if p:
            sym = p["symbol"]
            prices = quote(flows[sym], now) if sym in flows else None
            if not prices:
                self.gap = True
                self.status = "Stale quote · exit pending"
                return
            fill = prices[0] * (1 - SLIP)
            pnl = fill * p["qty"] * (1 - FEE) - p["stake"]
            equity = s["balance"] + pnl
            s["peak"] = max(s["peak"], equity)
            s["drawdown"] = max(s["drawdown"], 1 - equity / s["peak"])
            age = now - p["at"]
            r = next((r for r in rows if r["symbol"] == sym), None)
            reason = ("Data gap" if self.gap else "Stop" if pnl <= -.02 * p["stake"] else
                      "Target" if pnl >= .04 * p["stake"] else "30m exit" if age >= 1800 else
                      "Sell pressure" if age >= 60 and r and r["sell_usd"] > 1.2 * r["buy_usd"] else "")
            if not reason:
                self.status = "Managing one paper position"
                return
            s["history"] = (s["history"] + [dict(**p, exit=fill, closed=now, pnl=pnl, reason=reason)])[-500:]
            s.update(position=None, balance=equity, cooldown=now+300, total=s["total"]+1,
                     count=s["count"]+1, wins=s["wins"]+int(pnl > 0))
            if self.gap:
                self.cool_until[sym] = now + 1800
            self.gap = False
            self.status = "Cooling down"
            return
        if s["balance"] <= .97 * s["start"] or s["count"] >= 10 or s["balance"] <= 0:
            self.status = "Daily limit reached"
            return
        if now < s["cooldown"]:
            self.status = "Cooling down"
            return

        # Only accept a daily stream snapshot observed to change since warmup.
        watch, ready = {}, []
        self.blocked = 0
        for row in rows:
            sym = row["symbol"]
            f = flows.get(sym)
            if not f or not f.today:
                continue
            previous, updated = self.days.get(sym, (None, 0))
            if previous is not None and previous is not f.today:
                updated = now
            self.days[sym] = (f.today, updated)
            prices = quote(f, now)
            if not updated or now - updated > 15 or not prices or not qualifies(row, f.today, *prices):
                continue
            # Skip unstable symbols before committing paper capital. Never relax exit freshness.
            if now < self.cool_until.get(sym, 0):
                self.blocked += 1
                continue
            start, price, count = self.watch.get(sym, (now, row["price"], 0))
            if now - start > 90:
                start, price, count = now, row["price"], 0
            watch[sym] = (start, price, count + 1)
            if count >= 2 and now - start >= 30 and 1.001 <= row["price"] / price <= 1.015:
                # Check the tape over the same window as the price confirmation.
                # Requiring both windows in series would delay the entry by 25s.
                if not continuous(f, now):
                    self.blocked += 1
                    watch.pop(sym)
                    continue
                ready.append((row["volume_usd"], sym, prices[1]))
        self.watch = watch
        self.status = "Confirming volume" if watch else "Scanning"
        if ready:
            _, sym, ask = max(ready)
            stake = min(5., s["balance"] / 2)
            entry = ask * (1 + SLIP)
            s["position"] = dict(symbol=sym, at=now, stake=stake, entry=entry, qty=stake / (entry * (1 + FEE)))
            self.status = "Managing one paper position"
            self.watch.clear()

    async def run(self, collector):
        saved = None
        while True:
            try:
                rows = collector.scanner_rows("5m")
                self.step(time.time(), rows, collector.flows)
                s = self.state
                key = (s["day"], s["total"], bool(s["position"]), s["peak"], s["drawdown"])
                if key != saved:
                    self.save()
                    saved = key
            except OSError:
                self.status = "Paused · cannot save paper state"
                logging.exception("Volume trial storage unavailable")
                return
            except Exception:
                self.status = "Waiting for healthy data"
                self.watch.clear()
                self.gap = bool(self.state["position"])
                logging.exception("Spot paper trial tick failed")
            await asyncio.sleep(5)
