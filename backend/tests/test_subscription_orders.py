"""Authorization checks exercise the handlers without an exchange connection."""
import asyncio
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiohttp import web

from flowradar.payments import Signer
from flowradar.server import FlowRadar


def setup_trade(plan=None, delta=3600, enabled=True, mode="live", **body):
    fr = object.__new__(FlowRadar)
    signer = Signer("subscription-test-only")
    fr.payments = SimpleNamespace(enabled=enabled, signer=signer)
    token = signer.sign("lic", {"plan": plan, "exp": int(time.time()) + delta}) if plan else ""
    req = SimpleNamespace(headers={"X-FR-License": token}, json=AsyncMock(return_value={"confirm": True, **body}))
    trader = SimpleNamespace(cfg=SimpleNamespace(trading_mode=mode), place=AsyncMock(return_value={}),
                             close_position=AsyncMock(return_value={}), set_leverage=AsyncMock(return_value={}))
    fr._trader = lambda request: trader
    fr._account = lambda request: ("mock", {"kind": mode})
    fr.accounts = SimpleNamespace(check_pin=lambda aid, pin: pin == "123456")
    return fr, req, trader


@pytest.mark.parametrize("plan,delta,enabled", [
    (None, 60, True), ("free", 60, True), ("trial", 60, True), ("owner", 60, True),
    ("lite", -10, True), ("pro", -1, True), ("pro", 60, False), ("unknown", 60, True),
])
def test_new_live_order_and_leverage_require_subscription(plan, delta, enabled):
    fr, req, t = setup_trade(plan, delta, enabled, market="spot", side="BUY", pin="123456")
    for handler in (fr.trade_order, fr.trade_leverage):
        with pytest.raises(web.HTTPPaymentRequired):
            asyncio.run(handler(req))
    t.place.assert_not_awaited()
    t.set_leverage.assert_not_awaited()


@pytest.mark.parametrize("tier", ["lite", "pro"])
def test_subscription_still_needs_pin(tier):
    fr, req, t = setup_trade(tier, market="spot", side="BUY")
    assert asyncio.run(fr.trade_order(req)).status == 403
    t.place.assert_not_awaited()
    req.json.return_value["pin"] = "123456"
    assert asyncio.run(fr.trade_order(req)).status == 200
    t.place.assert_awaited_once()


def test_demo_unaffected():
    fr, req, t = setup_trade(mode="testnet", market="spot", side="BUY")
    assert asyncio.run(fr.trade_order(req)).status == 200
    t.place.assert_awaited_once()


def test_exit_only_preserves_pin_checks():
    fr, req, t = setup_trade(market="futures", reduce_only=True)
    assert asyncio.run(fr.trade_close(req)).status == 403
    assert asyncio.run(fr.trade_order(req)).status == 403
    req.json.return_value["pin"] = "123456"
    assert asyncio.run(fr.trade_order(req)).status == 200
    assert asyncio.run(fr.trade_close(req)).status == 200
    t.place.assert_awaited_once()
    t.close_position.assert_awaited_once()


@pytest.mark.parametrize("market,flag", [("spot", True), ("futures", False), ("futures", "false")])
def test_regular_orders_are_locked(market, flag):
    fr, req, t = setup_trade("trial", market=market, reduce_only=flag, pin="123456")
    with pytest.raises(web.HTTPPaymentRequired):
        asyncio.run(fr.trade_order(req))
    t.place.assert_not_awaited()
