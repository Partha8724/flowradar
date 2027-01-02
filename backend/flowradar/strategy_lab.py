"""Isolated long-only spot research. The simulator cannot place exchange orders."""
from __future__ import annotations

import asyncio
import logging
import json
import math
import sqlite3
import time
from contextlib import closing
from statistics import fmean, pstdev

from .btc_strats import COST, TF_MS, Result, defaults, run, stats

SYMBOLS = ("BTCUSDT", "ETHUSDT")
EXTRA = {
    "momentum": ("Multi-horizon momentum", "1d", "Positive returns over at least two of 30, 90 and 365 days, above EMA 50."),
    "confluence": ("Sweep + confirmation", "4h", "Reclaim a 10-bar low with a bullish close, rising EMA 50 and above-average volume."),
    "squeeze": ("Volatility squeeze", "4h", "20-bar Bollinger compression inside 1.5 ATR, then a breakout above the previous upper band."),
    "rebound": ("EMA + RSI recovery", "4h", "EMA 20 above EMA 50 and 14-bar RSI recovers above 45."),
    "body": ("Full body breakout", "4h", "Bullish body over 75% of range, above 10 prior highs on elevated volume."),
}
log = logging.getLogger(__name__)


def variants(rows, keys):
    """Original research variants. All indicators use only closed bars up to i."""
    results = {k: Result() for k in keys}
    positions = {}
    prev = {}
    closes, highs, lows, vols, ranges, moves = [], [], [], [], [], []
    fast = slow = rows[0][4]
    for i, (ts, o, h, low, c, vol, *_) in enumerate(rows):
        lag = closes[-1] if i else c
        ranges.append(max(h, lag) - min(low, lag))
        moves.append(c - lag)
        fast += (c - fast) * 2 / 21
        slow_before = slow
        slow += (c - slow) * 2 / 51
        closes.append(c)
        if i >= 50:
            atr = fmean(ranges[-14:])
            avg = fmean(closes[-20:])
            width = 2 * pstdev(closes[-20:])
            total = sum(abs(x) for x in moves[-14:])
            rsi = 50 + 50 * sum(moves[-14:]) / total if total else 50
            volume = vol > fmean(vols[-20:])
            conditions = {
                "momentum": i >= 365 and sum(c > closes[i-n] for n in (30, 90, 365)) >= 2 and c > slow,
                "confluence": low < min(lows[-10:]) < c and c > o and slow > slow_before and volume,
                "squeeze": prev.get("tight", False) and c > prev["upper"] and c > slow,
                "rebound": fast > slow and prev.get("rsi", 100) <= 45 < rsi,
                "body": c-o > .75*(h-low) and c > max(highs[-10:]) and volume,
            }
            detail = {
                "momentum": [["Positive horizons ≥ 2 of 3", i >= 365 and sum(c > closes[i-n] for n in (30,90,365)) >= 2]],
                "confluence": [["Low swept and reclaimed",low < min(lows[-10:]) < c],["Bullish close",c>o],["EMA rising",slow>slow_before],["Volume above mean",volume]],
                "squeeze": [["Previous squeeze",prev.get("tight",False)],["Upper band broken",c > prev.get("upper",c)]],
                "rebound": [["EMA 20 above EMA 50", fast > slow],["RSI recovered past 45",prev.get("rsi",100) <= 45 < rsi]],
                "body": [["Bull body above 75%",c-o > .75*(h-low)],["10-bar breakout", c > max(highs[-10:])],["Volume above mean",volume]],
            }
            for key, r in results.items():
                checks = detail[key] + [["Above EMA 50",c>slow]]
                r.status["checks"] = checks
                eq = r.equity[-1][1] if r.equity else 1.0
                if key in positions:
                    start, entry, capital, stop, target = positions[key]
                    eq = capital * (c / entry) * (1-COST) / (1+COST)
                    why = "Stop" if c <= stop else "Target" if c >= target else "Trend exit" if c < slow else ""
                    if why:
                        r.events.append(dict(time=ts, kind="SELL", reason=why, price=c))
                        r.trades.append(dict(entry_time=start, exit_time=ts, profit=eq/capital-1))
                        del positions[key]
                elif conditions[key] and not prev.get(key) and 0 < atr < c / 2 and c > slow:
                    positions[key] = (ts, c, eq, c-2*atr, c+3*atr)
                    r.events.append(dict(time=ts, kind="BUY", reason=EXTRA[key][0], price=c, checks=checks, stop=c-2*atr, target=c+3*atr))
                    eq *= (1-COST)/(1+COST)
                r.equity.append((ts, eq))
                r.hold.append((ts, c / rows[50][4] * (1-COST)/(1+COST)))
            prev = dict(conditions, tight=width < 1.5*atr, upper=avg+width, rsi=rsi)
        highs.append(h)
        lows.append(low)
        vols.append(vol)
    for key, r in results.items():
        r.status["in_trade"] = key in positions
        if key in positions:
            start, entry, _, stop, target = positions[key]
            r.status.update(entry_time=start, entry_price=entry, stop_loss=stop, take_profit=target)
    return results


def screen(m):
    recent = (m.get("split") or {}).get("recent")
    if m["trades"] < 30 or not recent or recent["trades"] < 10:
        return "Too few trades"
    if m["dollar_became"] <= 1 or m["avg_trade"] <= 0 or recent["change"] <= 0 or recent["avg_trade"] <= 0:
        return "Loss or flat after costs"
    if min(m["win_rate"], recent["win_rate"]) < .60:
        return "Below 60% wins"
    if (m["profit_factor"] or 0) < 1.5 or m["max_drawdown"] < -.15:
        return "Risk filter"
    return ""


def entry_check(trades, cut):
    """Diagnostic for new paper entries. No re-optimisation or changes to exits."""
    if cut is None:
        return "No recent period"
    recent = [t["profit"] for t in trades if t["entry_time"] >= cut]
    if len(recent) < 20:
        return "Need 20 recent closes"
    if not all(math.isfinite(x) for x in recent):
        return "Invalid trade result"
    # Raw trade returns are net of the model's costs, before allocation.
    # Stress another 5 bps each way and remove the largest winner.
    stress = [x - .001 for x in recent]
    if sum(stress) - max(stress) <= 0:
        return "Recent profits fail the cost and best-trade test"
    if sum(stress[-10:]) <= 0:
        return "Last 10 trades fail the cost test"
    return ""


def evaluate(symbol, tf, rows):
    out = {}
    models = {k: (s["name"], "FlowRadar preset · default settings", run(rows, s))
              for k, s in defaults().items() if s["tf"] == tf}
    for k, r in variants(rows, [k for k, v in EXTRA.items() if v[1] == tf]).items():
        models[k] = (EXTRA[k][0], EXTRA[k][2] + " Close above EMA 50 required. Exit on a close below it, −2 ATR or +3 ATR.", r)
    for k, (name, rule, r) in models.items():
        if k not in EXTRA:
            params = defaults()[k]["params"]
            for event in r.events[-100:]:
                if event["kind"] != "BUY":
                    continue
                index = int((event["time"]-rows[0][0])/TF_MS[tf])
                if "SL" in params:
                    event["stop"] = event["price"] * (1-params["SL"])
                    event["target"] = event["price"] * (1+params["TP"])
                else:
                    event["stop"] = min(x[3] for x in rows[index+1-params["EXIT"]:index+1])
                event["checks"] = explain(rows,k,None,{"entry_time":event["time"]})["checks"]
        m = sized(r)
        m["full_drawdown"] = stats(r)["max_drawdown"]
        last = r.events[-1] if r.events else None
        ident = symbol + ":" + k
        out[ident] = dict(id=ident, name=name, rule=rule, symbol=symbol, tf=tf, metrics=m,
                          excluded=screen(m), entry_block=entry_check(r.trades, (m.get("split") or {}).get("cut")),
                          explain=explain(rows,k,last,r.status), state=r.status, last=last, events=r.events[-100:],
                          closed=int(rows[-1][0])+TF_MS[tf])
    return out


def history(rows, tf, now):
    step = TF_MS[tf]
    # Use a contiguous suffix only. Never bridge an exchange outage or use an open bar.
    end = now // step * step
    end = max((int(x[0])+step for x in rows if x[0]+step <= end), default=0)
    result = []
    for row in reversed(rows):
        t = int(row[0])
        if t >= end:
            continue
        if t != end - step*(len(result)+1):
            break
        o, h, low, c, vol = map(float, row[1:6])
        if not all(math.isfinite(x) for x in (o, h, low, c, vol)) or not (0 < low <= min(o,c) <= max(o,c) <= h and vol >= 0):
            break
        result.append([t, o, h, low, c, vol])
    return result[::-1] if len(result) >= 400 else []


def signal(row, now):
    if not 0 <= now - row["closed"] < TF_MS[row["tf"]]:
        return "STALE"
    last = row["last"]
    if last and last["time"] + TF_MS[row["tf"]] == row["closed"] and now-row["closed"] < 900_000:
        if last["kind"] == "BUY" and row.get("entry_block"):
            return "WAIT"
        return last["kind"]
    return "HOLD" if row["state"]["in_trade"] else "WAIT"


def sized(r):
    """Risk budget: invest 10% of current equity once per entry, 90% stays cash."""
    scale = 1.0
    cash = 0.0
    events = {e["time"]: e["kind"] for e in r.events}
    out = Result(hold=r.hold, trades=[dict(t, profit=t["profit"]*.1) for t in r.trades])
    prior = balance = 1.0
    for t, value in r.equity:
        if events.get(t) == "BUY":
            scale = .1 * balance / prior
            cash = .9 * balance
        balance = cash + value * scale
        out.equity.append((t, balance))
        prior = value
    return stats(out)


def explain(rows, key, last, state):
    """Show checks at the actual entry candle, or current checks when flat."""
    start = state.get("entry_time")
    if start is not None:
        rows = rows[:1 + int((start-rows[0][0]) / (rows[1][0]-rows[0][0]))]
    c = rows[-1][4]
    checks = []
    def add(label, ok):
        checks.append([label, bool(ok)])
    if key not in EXTRA:
        s = defaults()[key]
        p = s["params"]
        def ma(n, lag=0):
            return fmean(x[4] for x in rows[len(rows)-lag-n:len(rows)-lag])
        n = p.get("FAST") or p.get("LOOK") or p.get("ENTRY")
        breakout = c > max(x[2] for x in rows[-n-1:-1])
        if "FAST" in p:
            a, b = p["FAST"], p["SLOW"]
            add(f"SMA {a} above SMA {b}", ma(a) > ma(b))
            add(f"New crossover or {n}-bar high", ma(a,1) <= ma(b,1) or breakout)
        else:
            add(f"Close above {n} prior highs", breakout)
            if "TREND" in p:
                add(f"Above SMA {p['TREND']}", c > ma(p["TREND"]))
    else:
        checks = last.get("checks", []) if start and last else state.get("checks", [])
    return {"time":rows[-1][0], "checks":checks}


def paper_ok(row):
    return not row["excluded"]


def quote(flow, now):
    trades = getattr(flow, "recent_trades", None)
    if not trades:
        return None
    ts, px = trades[-1][:2]
    return px if math.isfinite(px) and px > 0 and 0 <= now-ts <= 30_000 else None


class PaperBook:
    """One independent virtual account for each user and model. No trading credentials."""
    def __init__(self, path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS papers(
                uid TEXT, model TEXT, enabled INTEGER, expires INTEGER, since_ms INTEGER,
                cash REAL, units REAL, basis REAL, entry_ms INTEGER, history TEXT,
                PRIMARY KEY(uid,model))""")

    def items(self, uid):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            return {r["model"]: dict(enabled=bool(r["enabled"]), cash=r["cash"], units=r["units"],
                                     basis=r["basis"], fills=json.loads(r["history"]), since=r["since_ms"])
                    for r in db.execute("SELECT * FROM papers WHERE uid=?", (uid,))}

    def forget(self, uid):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DELETE FROM papers WHERE uid=?", (uid,))

    def toggle(self, uid, key, enabled, expires, now):
        with closing(sqlite3.connect(self.path)) as db, db:
            if enabled:
                db.execute("""INSERT INTO papers VALUES(?,?,1,?,?,1000,0,0,0,'[]')
                  ON CONFLICT(uid,model) DO UPDATE SET enabled=1,expires=excluded.expires,
                  since_ms=excluded.since_ms WHERE enabled=0""", (uid,key,expires,now))
            else:
                db.execute("UPDATE papers SET enabled=0 WHERE uid=? AND model=?", (uid,key))

    def tick(self, board, prices, now):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE")
            for r in db.execute("SELECT * FROM papers WHERE enabled=1 OR units>0").fetchall():
                key, uid = r["model"], r["uid"]
                m = board.get(key)
                enabled = bool(r["enabled"]) and (not r["expires"] or r["expires"]*1000 > now)
                if m and not paper_ok(m):
                    enabled = False
                if not enabled and r["enabled"]:
                    db.execute("UPDATE papers SET enabled=0 WHERE uid=? AND model=?", (uid,key))
                px = prices.get(key.split(":")[0])
                if not px or not math.isfinite(px) or px <= 0:
                    continue
                cash, units, basis, entered = r["cash"], r["units"], r["basis"], r["entry_ms"]
                fresh = m and signal(m, now) != "STALE"
                if units:
                    if enabled and (not fresh or m["state"].get("entry_time") == entered):
                        continue
                    cash += units*px*(1-COST)
                    pnl = units*px*(1-COST)-basis
                    reason = "Stopped or eligibility ended" if not enabled else "Model exit"
                    kind, units, basis = "SELL", 0, 0
                elif enabled and fresh and signal(m, now) == "BUY" and m["closed"] > r["since_ms"] and m["last"]["time"] > entered:
                    entered = m["last"]["time"]
                    basis = cash*.1
                    cash -= basis
                    units = basis / (px*(1+COST))
                    kind, pnl, reason = "BUY", None, m["name"]
                else:
                    continue
                fills = json.loads(r["history"])
                fills.insert(0, dict(time=now, price=px, side=kind, profit=pnl, reason=reason))
                if cash + units*px*(1-COST) <= 850:
                    enabled = False
                db.execute("""UPDATE papers SET cash=?,units=?,basis=?,entry_ms=?,history=?,enabled=?
                          WHERE uid=? AND model=?""",
                           (cash,units,basis,entered,json.dumps(fills[:100]),enabled,uid,key))


class Lab:
    def __init__(self, hub, collectors):
        self.hub = hub
        self.collectors = collectors
        self.book = PaperBook(hub.dir / "strategy-paper.sqlite")
        self.board = {}
        self.charts = {}
        self.lock = asyncio.Lock()

    def prices(self, now):
        col = self.collectors.get("spot")
        return {s: quote(col.flows.get(s), now) if col else None for s in SYMBOLS}

    async def refresh(self):
        now = int(time.time()*1000)
        for s in SYMBOLS:
            for tf, step in TF_MS.items():
                idx = (s,tf)
                prior = self.charts.get(idx)
                if prior and prior[-1][0]+step == now//step*step:
                    continue
                raw = await self.hub.candles_for(s,tf)
                if not raw or (prior and prior[-1][0] == raw[-1][0]):
                    continue
                rows = await asyncio.to_thread(history, raw, tf, now)
                if rows:
                    models = await asyncio.to_thread(evaluate,s,tf,rows)
                    for model in models.values():
                        model["source"] = self.hub.coins[s].source or "Cached exchange history"
                    self.board.update(models)
                    self.charts[idx] = rows[-500:]
        await self.step()

    async def step(self):
        async with self.lock:
            now = int(time.time()*1000)
            await asyncio.to_thread(self.book.tick, dict(self.board), self.prices(now), now)

    async def loop(self):
        await asyncio.sleep(18)
        while True:
            try:
                await self.refresh()
            except Exception:
                log.exception("Strategy research refresh failed")
            await asyncio.sleep(30)

    async def view(self, uid, allowed, selected):
        now = int(time.time()*1000)
        papers = await asyncio.to_thread(self.book.items,uid) if uid else {}
        models = []
        for m in self.board.values():
            show = allowed and not m["excluded"]
            item = {k:v for k,v in m.items() if k not in ("events","state","last","explain")}
            item.update(signal=signal(m,now) if show else None)
            if show:
                item.update(state=m["state"],last=m["last"],explain=m["explain"])
            models.append(item)
        models.sort(key=lambda m:(bool(m["excluded"]), -(m["metrics"]["profit_factor"] or 0), m["id"]))
        chosen = self.board.get(selected)
        chart = None
        if chosen:
            candles = self.charts[chosen["symbol"],chosen["tf"]]
            # Archived and free previews are delayed by a complete bar.
            if not allowed or chosen["excluded"]:
                candles = candles[:-1]
            chart = dict(id=selected, candles=candles,
                         events=[e for e in chosen["events"] if candles[0][0] <= e["time"] <= candles[-1][0]])
        return dict(models=models, chart=chart, signed=bool(uid), allowed=allowed, papers=papers,
                    prices=self.prices(now), now=now)
