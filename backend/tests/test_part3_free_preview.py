"""Part 3: free previews are delayed and limited by the SERVER, not hidden with CSS."""
from __future__ import annotations

from collections import deque
from types import SimpleNamespace

import aiohttp

from flowradar.server import FREE_PREVIEW_DELAY_MIN, FREE_PREVIEW_WHALES, FlowRadar
from test_payments import cfg_on
from test_qa import _serve


def _fake(now: float):
    ws = deque(maxlen=5000)
    for i in range(40):  # one whale every minute for the last 40 minutes
        ws.append({"symbol": "BTCUSDT", "side": "BUY", "usd": 200_000 + i, "price": 1.0, "time": int((now - (40 - i) * 60) * 1000), "market": "spot"})
    snaps = deque(maxlen=90)
    for m in (30, 20, 16, 14, 5, 1):  # prices remembered m minutes ago
        snaps.append((now - m * 60, {"XAUUSD": {"symbol": "XAUUSD", "name": "Gold", "category": "metals", "price": 2000.0 + m}}))
    return SimpleNamespace(whales_delayed=ws, fx_snaps=snaps)


def test_whale_preview_is_delayed_and_limited():
    now = 2_000_000_000.0
    p = FlowRadar.whales_preview(_fake(now), now)  # type: ignore[arg-type]
    assert p["delay_min"] == FREE_PREVIEW_DELAY_MIN == 15
    assert len(p["items"]) == FREE_PREVIEW_WHALES == 5
    assert all(w["time"] <= (now - 15 * 60) * 1000 for w in p["items"])
    assert p["items"][0]["time"] > p["items"][-1]["time"]  # newest first


def test_forex_preview_uses_prices_at_least_15_minutes_old():
    now = 2_000_000_000.0
    p = FlowRadar.forex_preview(_fake(now), now)  # type: ignore[arg-type]
    assert p["as_of"] == int((now - 16 * 60) * 1000)  # the newest snapshot that is 15+ minutes old
    assert p["symbols"] == [{"symbol": "XAUUSD", "name": "Gold", "category": "metals", "price": 2016.0}]
    assert "pressure" not in str(p) and "flow" not in str(p)  # no order flow in the free preview


async def test_preview_endpoints_are_public_and_full_feeds_stay_locked(tmp_path):
    runner, api = await _serve(cfg_on(), tmp_path)
    try:
        async with aiohttp.ClientSession() as s:
            for path in ("/api/preview/whales", "/api/preview/forex"):
                r = await s.get(api + path)
                assert r.status == 200 and (await r.json())["delay_min"] == 15
            assert (await s.get(api + "/api/whales")).status == 402  # the live feed is still paid
            assert (await s.get(api + "/api/metals")).status == 402
    finally:
        await runner.cleanup()
