"""MT5 desk: FlowRadar's candle strategy bots (trend, breakout, range) on your MT5 symbols.

Every closed hourly candle from the MT5 bridge runs each bot through its paper account (sim.BotBook, with the
broker's real spread as the cost). When the bridge says trading is allowed (MT5_TRADING=demo on a DEMO account,
set on your PC), the same decisions go to MT5 as real orders on that account: market order with a stop-loss
(and take-profit when the bot has one), stop moves for trailing stops, and closes on exit signals.

Two locks keep real money out unless you choose it: the bridge refuses non-demo accounts unless MT5_TRADING=real
in mt5_bridge/.env, and this server refuses them too unless MT5_ALLOW_REAL=1. Neither is set by FlowRadar.
The owner's Stop button closes every FlowRadar MT5 position and stops new orders.
"""
from __future__ import annotations

import asyncio
import itertools
import json
import logging
import time
from collections import deque
from pathlib import Path
from typing import Any

from .regime import detect
from .report import report
from .risk import stale
from .sim import BotBook
from .strategies import FACTORIES
from .strategies.costs import Costs

log = logging.getLogger("mt5desk")
BOTS = ("s_trend", "s_breakout", "s_meanrev")
H1 = 3_600_000


class MT5Desk:
    def __init__(self, state_path: str | Path, allow_real: bool = False, risk_per_trade: float = 0.005,
                 commission_bps: float = 0.0, point_fn=None) -> None:  # type: ignore[no-untyped-def]
        self.path = Path(state_path)
        self.allow_real = allow_real
        self.risk = risk_per_trade
        self.commission_bps = commission_bps
        self.point_fn = point_fn or (lambda sym: 0.0)
        self.ws: Any = None
        self.account: dict = {}
        self.candles: dict[str, list[list[float]]] = {}
        self.done_bar: dict[str, int] = {}
        self.books: dict[str, BotBook] = {k: BotBook(FACTORIES[k](), Costs(0.0, commission_bps / 1e4, 1.0), 10_000.0, risk_per_trade) for k in BOTS}
        self.tickets: dict[str, int] = {}  # "bot|symbol|leg" -> MT5 ticket
        self.pending: dict[int, asyncio.Future] = {}
        self.ids = itertools.count(1)
        self.log: deque[dict] = deque(maxlen=60)
        self.stopped = False
        self.regimes: dict[str, dict] = {}
        self._load()

    # ---------- bridge connection ----------
    def attach(self, ws) -> None:  # type: ignore[no-untyped-def]
        self.ws = ws

    def detach(self) -> None:
        self.ws = None
        for f in self.pending.values():
            if not f.done():
                f.set_result({"ok": False, "error": "MT5 bridge disconnected"})
        self.pending.clear()

    def live_ok(self) -> tuple[bool, str]:
        """May orders go to MT5 right now?"""
        a = self.account
        if self.stopped:
            return False, "Stopped by the owner."
        if self.ws is None:
            return False, "The MT5 bridge is not connected."
        if not a:
            return False, "No MT5 account information yet."
        if not a.get("trade_allowed"):
            return False, a.get("why") or "Trading is off in mt5_bridge/.env."
        if a.get("mode") != "demo" and not self.allow_real:
            return False, "This is not a demo account. The server only trades it with MT5_ALLOW_REAL=1."
        return True, ""

    async def command(self, cmd: dict, timeout: float = 15.0) -> dict:
        if self.ws is None:
            return {"ok": False, "error": "The MT5 bridge is not connected."}
        cid = next(self.ids)
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self.pending[cid] = fut
        try:
            await self.ws.send_str(json.dumps({"type": "command", "id": cid, **cmd}))
            return await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError:
            return {"ok": False, "error": "MT5 did not answer in time."}
        except Exception as e:
            return {"ok": False, "error": f"Could not reach the MT5 bridge: {e}"}
        finally:
            self.pending.pop(cid, None)

    def _note(self, kind: str, text: str, ok: bool = True) -> None:
        self.log.appendleft({"time": int(time.time() * 1000), "kind": kind, "text": text, "ok": ok})

    # ---------- messages from the bridge ----------
    def handle(self, msg: dict) -> list:
        """Returns coroutines to run (orders) - the caller schedules them."""
        typ = msg.get("type")
        if typ == "account":
            self.account = {k: v for k, v in msg.items() if k != "type"}
            live = {str(p["ticket"]) for p in self.account.get("positions", [])}
            for k, t in list(self.tickets.items()):
                if str(t) not in live:
                    self.tickets.pop(k)  # hit its stop or target at the broker
            return []
        if typ == "result":
            f = self.pending.get(int(msg.get("id") or 0))
            if f and not f.done():
                f.set_result(msg)
            return []
        if typ == "rates" and msg.get("tf") == "1h":
            return self._rates(str(msg.get("symbol")), msg.get("bars") or [])
        return []

    def _rates(self, sym: str, bars: list) -> list:
        have = {c[0]: c for c in self.candles.get(sym, [])}
        for b in bars:
            have[int(b[0])] = [float(x) for x in b]
        cs = sorted(have.values(), key=lambda c: c[0])[-800:]
        self.candles[sym] = cs
        todo = []
        first_run = sym not in self.done_bar
        if first_run:
            self.done_bar[sym] = cs[-1][0] if cs else 0  # history only warms the bots up; trade from the next new candle
            return []
        for i, c in enumerate(cs):
            if c[0] > self.done_bar[sym]:
                self.done_bar[sym] = c[0]
                todo.extend(self._step(sym, cs[: i + 1]))
        self._save()
        return todo

    # ---------- one closed candle ----------
    def _step(self, sym: str, cs: list[list[float]]) -> list:
        now_ms = time.time() * 1000
        reg = detect(cs[-720:], 24)
        self.regimes[sym] = reg
        point = self.point_fn(sym) or 0.0
        spread_bps = (cs[-1][6] * point / cs[-1][4] * 1e4) if point and cs[-1][4] else 1.0
        can_trade = not stale(cs, H1, now_ms)  # no trading on old candles (e.g. history replayed after a reconnect)
        out = []
        for key, book in self.books.items():
            book.costs.slippage_bps = max(0.5, spread_bps / 2)  # pay half the broker's spread on each side
            before = {k: (p.stop, p.target) for k, p in book.positions.items() if p.symbol == sym}
            closed = book.on_bar(sym, cs, {"regime": reg["label"], "can_short": True}, allow_new=can_trade and not self.stopped)
            after = {k: p for k, p in book.positions.items() if p.symbol == sym}
            for k, p in after.items():
                tk = f"{key}|{k}"
                if k not in before:
                    out.append(self._open(tk, key, p))
                elif tk in self.tickets and p.stop != before[k][0]:
                    out.append(self._modify(tk, p.stop))
            for t in closed:
                tk = f"{key}|{t['symbol']}|{t['leg']}"
                self._note("paper", f"{book.strategy.name} {t['symbol']} closed: {t['reason']}, {t['net']:+.2f}")
                if t["reason"] == "Signal exit" and tk in self.tickets:
                    out.append(self._close(tk))
                else:
                    self.tickets.pop(tk, None)
        return out

    async def _open(self, tk: str, key: str, p) -> None:  # type: ignore[no-untyped-def]
        ok, why = self.live_ok()
        name = self.books[key].strategy.name
        if not ok:
            self._note("paper", f"{name} {p.symbol} {p.side} (paper only: {why})")
            return
        equity = float(self.account.get("equity") or 0)
        res = await self.command({"cmd": "order", "symbol": p.symbol, "side": "BUY" if p.side == "LONG" else "SELL",
                                  "sl": p.stop, "tp": p.target, "risk_money": round(equity * self.risk, 2), "comment": f"FR {key[2:]}"})
        if res.get("ok"):
            self.tickets[tk] = int(res["ticket"])
            self._note("order", f"{name} {p.symbol} {p.side} {res.get('volume')} lots at {res.get('price')}")
        else:
            self._note("order", f"{name} {p.symbol} {p.side}: {res.get('error')}", ok=False)

    async def _modify(self, tk: str, stop) -> None:  # type: ignore[no-untyped-def]
        if self.live_ok()[0]:
            res = await self.command({"cmd": "modify", "ticket": self.tickets[tk], "sl": stop})
            if not res.get("ok"):
                self._note("stop", f"Stop move failed: {res.get('error')}", ok=False)

    async def _close(self, tk: str) -> None:
        t = self.tickets.pop(tk, None)
        if t is not None and self.ws is not None:
            res = await self.command({"cmd": "close", "ticket": t})
            self._note("close", f"Closed ticket {t}" if res.get("ok") else f"Close failed: {res.get('error')}", ok=bool(res.get("ok")))

    async def stop_all(self, who: str) -> dict:
        self.stopped = True
        res = await self.command({"cmd": "close_all"}) if self.ws is not None else {"ok": True, "closed": 0}
        self.tickets.clear()
        self._note("stop", f"Stopped by {who}: closed {res.get('closed', 0)} MT5 positions" if res.get("ok") else f"Stop: {res.get('error')}", ok=bool(res.get("ok")))
        self._save()
        return res

    def start(self, who: str) -> None:
        self.stopped = False
        self._note("start", f"Started by {who}")
        self._save()

    # ---------- view / state ----------
    def view(self, owner: bool) -> dict:
        ok, why = self.live_ok()
        bots = []
        for key, b in self.books.items():
            r = report(b.trades, b.capital, b.bars_seen, b.bars_exposed)
            bots.append({**b.strategy.view(), "report": r, "open": len(b.positions), "paused": b.paused or b.risk_note, "badge": "DEMO" if ok else "PAPER"})
        v = {"connected": self.ws is not None, "live": ok, "why": why, "stopped": self.stopped, "bots": bots,
             "symbols": {s: {"bars": len(c), "regime": self.regimes.get(s, {}).get("label")} for s, c in self.candles.items()},
             "note": "Paper results use the broker's spread; swap and commission are not included unless MT5_COMMISSION_BPS is set."}
        if owner:
            a = dict(self.account)
            v.update(account={k: a.get(k) for k in ("login", "server", "company", "mode", "currency", "balance", "equity", "leverage", "trading", "why")},
                     positions=a.get("positions", []), log=list(self.log))
        return v

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            d = {"books": {k: {**b.state(), "trades": b.trades[-500:]} for k, b in self.books.items()}, "tickets": self.tickets,
                 "stopped": self.stopped, "done_bar": self.done_bar}
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(d))
            tmp.replace(self.path)
        except OSError as e:
            log.warning("mt5 desk: could not save (%s)", e)

    def _load(self) -> None:
        try:
            d = json.loads(self.path.read_text())
        except (OSError, ValueError):
            return
        for k, s in (d.get("books") or {}).items():
            if k in self.books:
                self.books[k].load_state(s)
                self.books[k].trades = list(s.get("trades", []))
        self.tickets = {k: int(v) for k, v in (d.get("tickets") or {}).items()}
        self.stopped = bool(d.get("stopped"))
