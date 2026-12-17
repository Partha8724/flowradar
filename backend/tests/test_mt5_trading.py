"""MT5 strategy bots: the bridge's safety rules, lot sizing, and the server desk sending (or refusing) orders."""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "mt5_bridge"))
from orders import ACCOUNT_DEMO, ACCOUNT_REAL, lots_for_risk, trading_allowed, valid_stops  # noqa: E402

from flowradar.mt5desk import MT5Desk  # noqa: E402

H = 3_600_000


# ---------- bridge rules (run on the owner's PC) ----------
def test_trading_is_off_by_default_and_demo_only():
    assert trading_allowed("off", ACCOUNT_DEMO)[0] is False
    assert trading_allowed("", ACCOUNT_DEMO)[0] is False
    assert trading_allowed("demo", ACCOUNT_DEMO)[0] is True
    assert trading_allowed("demo", ACCOUNT_REAL)[0] is False  # demo setting never touches a real account
    assert trading_allowed("real", ACCOUNT_REAL)[0] is True  # only when the owner writes MT5_TRADING=real


def test_lots_follow_the_risk_and_the_caps():
    # EURUSD-like: tick 0.00001 worth $1 per lot; a 20-pip stop = 200 ticks = $200 per lot; risk $5 -> 0.025 -> 0.02
    assert lots_for_risk(5, 1.10000, 1.09800, 0.00001, 1.0, 0.01, 100, 0.01, 0.10) == 0.02
    assert lots_for_risk(5000, 1.10000, 1.09800, 0.00001, 1.0, 0.01, 100, 0.01, 0.10) == 0.10  # MT5_MAX_LOTS cap
    assert lots_for_risk(0.5, 1.10000, 1.09800, 0.00001, 1.0, 0.01, 100, 0.01, 0.10) == 0.0  # min lot would risk 4x the budget
    assert lots_for_risk(50, 1.1, 1.1, 0.00001, 1.0, 0.01, 100, 0.01, 0.10) == 0.0  # no stop distance


def test_every_order_needs_a_valid_stop():
    assert valid_stops("BUY", 1.1, None, None)
    assert valid_stops("BUY", 1.1, 1.2, None)
    assert valid_stops("SELL", 1.1, 1.0, None)
    assert valid_stops("BUY", 1.1, 1.09, 1.0)
    assert valid_stops("BUY", 1.1, 1.09, 1.12) == ""


# ---------- server desk ----------
class FakeWS:
    def __init__(self, desk):
        self.desk, self.sent = desk, []

    async def send_str(self, s):
        cmd = json.loads(s)
        self.sent.append(cmd)
        res = {"type": "result", "id": cmd["id"], "ok": True, "ticket": 1000 + len(self.sent), "price": 1.0, "volume": 0.02, "closed": 1}
        asyncio.get_running_loop().call_soon(self.desk.handle, res)


def range_then_breakout(t0=None):
    import time
    t0 = t0 or (int(time.time() * 1000) // H - 82) * H  # recent candles: stale data is refused
    bars = []
    for i in range(80):  # a tight range around 100
        c = 100 + (0.3 if i % 2 else -0.3)
        bars.append([t0 + i * H, 100.0, 100.5, 99.5, c, 1000.0, 2.0])
    last = bars[-1][0]
    breakout = [last + H, 100.2, 101.4, 100.1, 101.3, 6000.0, 2.0]  # closes above the range on 6x volume
    return bars, breakout


def account(mode="demo", allowed=True):
    return {"type": "account", "mode": mode, "trade_allowed": allowed, "equity": 10_000.0, "balance": 10_000.0, "positions": [], "why": ""}


async def run_jobs(jobs):
    for j in jobs:
        await j
    await asyncio.sleep(0)


async def test_desk_sends_a_demo_order_with_a_stop(tmp_path):
    d = MT5Desk(tmp_path / "desk.json", point_fn=lambda s: 0.01)
    ws = FakeWS(d)
    d.attach(ws)
    d.handle(account("demo"))
    hist, brk = range_then_breakout()
    assert d.handle({"type": "rates", "symbol": "XAUUSD", "tf": "1h", "bars": hist}) == []  # history only warms up
    await run_jobs(d.handle({"type": "rates", "symbol": "XAUUSD", "tf": "1h", "bars": [brk]}))
    orders = [c for c in ws.sent if c["cmd"] == "order"]
    assert orders, d.log
    o = orders[0]
    assert o["symbol"] == "XAUUSD" and o["side"] == "BUY" and o["sl"] < 101.3 and o["risk_money"] == 50.0  # 0.5% of 10,000
    assert d.tickets and d.view(owner=True)["account"]["mode"] == "demo"


async def test_desk_never_trades_a_real_account_without_both_switches(tmp_path):
    d = MT5Desk(tmp_path / "desk.json", allow_real=False)
    ws = FakeWS(d)
    d.attach(ws)
    d.handle(account("real", allowed=True))  # even if the bridge says yes
    hist, brk = range_then_breakout()
    d.handle({"type": "rates", "symbol": "XAUUSD", "tf": "1h", "bars": hist})
    await run_jobs(d.handle({"type": "rates", "symbol": "XAUUSD", "tf": "1h", "bars": [brk]}))
    assert not [c for c in ws.sent if c["cmd"] == "order"]
    assert any("paper only" in x["text"] for x in d.log)


async def test_bridge_trading_off_means_paper_only(tmp_path):
    d = MT5Desk(tmp_path / "desk.json")
    ws = FakeWS(d)
    d.attach(ws)
    d.handle(account("demo", allowed=False))
    hist, brk = range_then_breakout()
    d.handle({"type": "rates", "symbol": "XAUUSD", "tf": "1h", "bars": hist})
    await run_jobs(d.handle({"type": "rates", "symbol": "XAUUSD", "tf": "1h", "bars": [brk]}))
    assert not ws.sent


async def test_stop_closes_everything_and_blocks_new_orders(tmp_path):
    d = MT5Desk(tmp_path / "desk.json")
    ws = FakeWS(d)
    d.attach(ws)
    d.handle(account("demo"))
    res = await d.stop_all("owner")
    assert res["ok"] and ws.sent[-1]["cmd"] == "close_all" and d.stopped
    assert d.live_ok() == (False, "Stopped by the owner.")
    assert MT5Desk(tmp_path / "desk.json").stopped  # remembered after a restart


def test_public_view_hides_the_account(tmp_path):
    d = MT5Desk(tmp_path / "desk.json")
    d.handle(account("demo"))
    v = d.view(owner=False)
    assert "account" not in v and "positions" not in v and len(v["bots"]) == 3
