"""Public pages: one address per page, cache headers, and the live parts (prices, whale trades) filled in."""
import json
import re

import aiohttp

from flowradar.payments import DEFAULT_PLANS
from flowradar.server import PUBLIC_CACHE, app_ld, plans_html, whales_html

from test_payments import cfg_on
from test_qa import _serve

PAGE = """<!doctype html><html lang="en"><head><title>t</title>
<script type="application/ld+json">__APP_LD__</script></head><body><main><!--PLANS--></main></body></html>"""


def _ld(html: str) -> list[dict]:
    return [json.loads(m) for m in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)]


def _dist(tmp_path):
    (tmp_path / "index.html").write_text('<!doctype html><html lang="en"><head><script type="application/ld+json">__APP_LD__</script>'
                                         '</head><body><div id="root"><div id="seo-home"><h1>Live crypto order flow</h1></div></div></body></html>')
    for name, body in (("pricing", PAGE), ("whales", "<html><body><!--WHALES--></body></html>"),
                       ("crypto-order-flow", "<html><body><h1>Order flow</h1></body></html>")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "index.html").write_text(body)
    (tmp_path / "learn").mkdir()
    (tmp_path / "learn" / "index.html").write_text("<html><body><h1>Learn</h1></body></html>")
    (tmp_path / "robots.txt").write_text("User-agent: *\nAllow: /\n")
    (tmp_path / "sitemap.xml").write_text('<?xml version="1.0"?><urlset></urlset>')


async def test_public_pages(tmp_path):
    _dist(tmp_path)
    runner, base = await _serve(cfg_on(), tmp_path)
    try:
        async with aiohttp.ClientSession() as s:
            # one address per page: the trailing slash is a permanent redirect
            r = await s.get(base + "/crypto-order-flow/", allow_redirects=False)
            assert r.status == 301 and r.headers["Location"] == "/crypto-order-flow"
            r = await s.get(base + "/learn/?a=1", allow_redirects=False)
            assert r.status == 301 and r.headers["Location"] == "/learn?a=1"
            # static pages, robots and sitemap: cacheable, right types
            for path, ctype in (("/crypto-order-flow", "text/html"), ("/learn", "text/html"), ("/", "text/html"),
                                ("/robots.txt", "text/plain"), ("/sitemap.xml", "application/xml")):
                r = await s.get(base + path)
                assert r.status == 200, path
                assert r.headers["Cache-Control"] == PUBLIC_CACHE, path
                assert r.headers["Content-Type"].startswith(ctype), path
            # unknown pages are real 404s, never cached as pages; the API is never cached
            r = await s.get(base + "/no-such-page")
            assert r.status == 404 and r.headers["Cache-Control"] == "no-cache"
            assert (await s.get(base + "/missing.png")).status == 404
            r = await s.get(base + "/api/health")
            assert r.headers["Cache-Control"] == "private, no-store"
            # pricing: the live plan prices, in the page and in its structured data
            html = await (await s.get(base + "/pricing")).text()
            for p in DEFAULT_PLANS.values():
                assert f"{p['price']:.2f} USDT" in html
            app = next(x for x in _ld(html) if x["@type"] == "WebApplication")
            assert app["applicationCategory"] == "FinanceApplication" and app["operatingSystem"] == "Web"
            prices = {o["name"]: o["price"] for o in app["offers"]}
            assert prices["Free"] == "0" and prices["Lite"] == f"{DEFAULT_PLANS['lite']['price']:.2f}"
            # home: the same offers, filled in
            home = await (await s.get(base + "/")).text()
            assert "__APP_LD__" not in home and next(x for x in _ld(home) if x["@type"] == "WebApplication")["offers"] == app["offers"]
            # whales: no trades yet -> a plain explanation, no made-up rows
            html = await (await s.get(base + "/whales")).text()
            assert "No whale trades older than 15 minutes yet" in html and "<tr>" not in html
    finally:
        await runner.cleanup()


def test_live_parts():
    state = {"plans": [{"key": "lite", "name": "Lite", "price": 5.99, "days": 30, "features": ["data"], "about": "All coins"}],
             "features": [{"key": "data", "name": "All coins live"}], "trial_days": 3}
    html = plans_html(state)
    assert "5.99 USDT" in html and "All coins live" in html and "free for 3 days" in html
    assert "free for 1 month" in plans_html({**state, "trial_days": 30}) and "free for 1 day," in plans_html({**state, "trial_days": 1})
    ld = app_ld(state)
    json.dumps(ld)
    assert [o["price"] for o in ld["offers"]] == ["0", "5.99"]
    rows = whales_html({"delay_min": 15, "items": [
        {"symbol": "BTCUSDT", "side": "BUY", "market": "spot", "usd": 1_250_000, "price": 101000.5, "time": 1_797_500_000_000},
        {"symbol": "ETHUSDT", "side": "SELL", "market": "futures", "usd": 310_000, "price": 3400, "time": 1_797_500_001_000}]}, now=1_797_500_900)
    assert rows.count("<tr>") == 3 and "Market buy" in rows and "$1.25M" in rows and "$310.00K" in rows and "at least 15 minutes old" in rows
