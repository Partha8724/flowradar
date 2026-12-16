"""Topic pages made at build time are served at normal addresses, with no scripts allowed."""
from __future__ import annotations

import aiohttp

from test_payments import cfg_on
from test_qa import _serve


async def test_topic_pages_and_sitemap_are_served(tmp_path):
    (tmp_path / "index.html").write_text("<!doctype html><title>app</title><div id=root></div>")
    (tmp_path / "whale-alerts").mkdir()
    (tmp_path / "whale-alerts" / "index.html").write_text("<!doctype html><title>Crypto whale alerts | FlowRadar</title><h1>Whales</h1>")
    (tmp_path / "sitemap.xml").write_text("<urlset></urlset>")
    runner, api = await _serve(cfg_on(), tmp_path)
    try:
        async with aiohttp.ClientSession() as s:
            for path in ("/whale-alerts", "/whale-alerts/"):
                r = await s.get(api + path)
                assert r.status == 200 and "Crypto whale alerts" in await r.text()
                assert "script-src 'none'" in r.headers["Content-Security-Policy"]
            assert (await s.get(api + "/sitemap.xml")).status == 200
            assert (await s.get(api + "/no-such-page")).status == 404
            assert (await s.get(api + "/../etc/passwd")).status in (400, 404)
    finally:
        await runner.cleanup()
