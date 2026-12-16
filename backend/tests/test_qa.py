"""QA re-test fixes (16 Dec 2026)."""
import aiohttp
from aiohttp import web

from flowradar.payments import DEFAULT_PLANS, FEATURES, Payments, features_for
from flowradar.server import build_app

from test_payments import cfg_on


async def _serve(c, tmp_path):
    c.enable_spot = c.enable_futures = False
    c.web_dist = str(tmp_path)
    c.bot_data_dir = str(tmp_path / "bot")
    runner = web.AppRunner(build_app(c))
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    return runner, f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"


def test_one_feature_map():
    # every plan's features come from the one map; longs/shorts, forex and signals are Pro only
    assert FEATURES["positions"]["plan"] == "pro"
    for k, p in DEFAULT_PLANS.items():
        assert p["features"] == features_for(k)
    assert "positions" not in DEFAULT_PLANS["lite"]["features"] and "positions" in DEFAULT_PLANS["pro"]["features"]


async def test_server_refuses_pro_data_to_lite(tmp_path):
    c = cfg_on()
    c.public_view = True
    runner, api = await _serve(c, tmp_path)
    p = Payments(cfg_on())
    lite, _ = p.issue("lite", 30)
    pro, _ = p.issue("pro", 30)
    try:
        async with aiohttp.ClientSession() as s:
            b = await (await s.get(api + "/api/billing")).json()
            assert {f["key"]: f["plan"] for f in b["features"]} == {k: f["plan"] for k, f in FEATURES.items()}
            for path, free, lite_ok, pro_ok in (("/api/whales", 402, 200, 200), ("/api/positions", 402, 402, 200), ("/api/metals", 402, 402, 200)):
                assert (await s.get(api + path)).status == free, path
                assert (await s.get(api + path, headers={"X-FR-License": lite})).status == lite_ok, path
                assert (await s.get(api + path, headers={"X-FR-License": pro})).status == pro_ok, path
            # the backup connection refuses the same data
            r = await (await s.post(api + "/api/poll", json={"events": True}, headers={"X-FR-License": lite})).json()
            assert next(m for m in r["messages"] if m["type"] == "positions")["items"] == []
    finally:
        await runner.cleanup()
