"""Browser smoke test: opens site routes on a desktop and a 390px phone and FAILS on any
console error/warning, failed request, HTTP error or sideways scroll. Needs `pip install playwright` +
`python -m playwright install chromium` and the built web app (cd web && npm run build).

    python tools/smoke_browser.py
"""
from __future__ import annotations

import asyncio
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.async_api import async_playwright

ROUTES = ["memes", "zones", "zones/ETH/1h", "truth", "learn", "learn/ETH/15m", "today", "", "whales", "forex", "bot", "account", "pricing", "terms", "help", "privacy", "refunds", "app", "signals", "signals/bots", "strategies", "strategies/test", "strategies/ETHUSDT", "strategies/ETHUSDT/b9", "strategies/b7", "bot/arena", "bot/volume", "alerts", "whales/positions", "coin/spot/BTCUSDT", "signin", "signup", "forgot", "whales/wallets", "whales/bigtraders", "whales/traders", "whales/traders/0x0000000000000000000000000000000000000001", "study", "charts/multi", "liquidations", "signals/record", "practice", "practice/pool/" + "A"*44, "practice/live/spot/BTCUSDT/15m", "practice/test/futures/BTCUSDT/1h", "practice/challenges", "radar"]
BASE = "http://127.0.0.1:8090"


def wait_up(timeout: float = 60) -> None:
    end = time.time() + timeout
    while time.time() < end:
        try:
            urllib.request.urlopen(BASE + "/healthz", timeout=2)
            return
        except Exception:
            time.sleep(0.5)
    raise SystemExit("FlowRadar did not start")


async def run() -> int:
    problems: list[str] = []
    async with async_playwright() as p:
        b = await p.chromium.launch()
        for name, vp in (("desktop", {"width": 1280, "height": 900}), ("phone", {"width": 390, "height": 844})):
            ctx = await b.new_context(viewport=vp)
            await ctx.add_init_script("localStorage.setItem('fr.alerts.off','1')")
            pg = await ctx.new_page()
            async def meme_fixture(route):
                if "?pool=" in route.request.url:
                    await route.fulfill(json=dict(tape=1800000000, chart=1800000000,
                        bars=[[1700000040 + i*60, .0004, .001, .0003, .0005] for i in range(40)],
                        trades=[dict(id="1", tx="test", wallet="B"*44, time=1800000000,
                                     side="buy", usd=1000, price=.0005)]))
                else:
                    await route.fulfill(json=dict(fetched=1800000000, partial=False, pools=[
                        dict(id="A"*44, mint="B"*44, pair="TEST / SOL", dex="Pump.fun",
                             price=.0005, cap=None, fdv=500000, liquidity=9000, volume=75000,
                             day=15, hour=5, five=1, created=None)]))
            await pg.route("**/api/memes*", meme_fixture)
            cur = {"route": ""}
            pg.on("console", lambda m: problems.append(f"{name} #{cur['route']}: console {m.type}: {m.text[:160]}") if m.type in ("error", "warning") else None)
            pg.on("pageerror", lambda e: problems.append(f"{name} #{cur['route']}: page error: {str(e)[:160]}"))
            pg.on("requestfailed", lambda r: problems.append(f"{name} #{cur['route']}: request failed: {r.url}") if "/ws" not in r.url else None)
            pg.on("response", lambda r: problems.append(f"{name} #{cur['route']}: HTTP {r.status} {r.url}") if r.status >= 400 else None)
            for route in ROUTES:
                cur["route"] = route
                await pg.goto(f"{BASE}/#/{route}")
                await pg.wait_for_timeout(3000)
                if name == "desktop" and route:
                    # Check the actual page shells after lazy route CSS loads.
                    for width in (1869, 2560):
                        await pg.set_viewport_size({"width": width, "height": 960})
                        await pg.wait_for_timeout(180)
                        errors = await pg.evaluate("""() => {
                            // The stable scrollbar gutter is outside the app's layout area.
                            const w = document.querySelector('.app > main').getBoundingClientRect().width;
                            const problems = [];
                            if (innerWidth - w < 0 || innerWidth - w > 20) problems.push('constrained main ' + w);
                            const pages = document.querySelectorAll('.app > main > :is(.page,.mm,.authpage)');
                            if (!pages.length) problems.push('missing page shell');
                            for (const el of [...pages, ...document.querySelectorAll('.topbar,.sitefoot')]) {
                                const box = el.getBoundingClientRect();
                                const style = getComputedStyle(el);
                                const left = box.left + parseFloat(style.paddingLeft);
                                const right = w - box.right + parseFloat(style.paddingRight);
                                if (left < 0 || left > 24 || Math.abs(left - right) > 1)
                                    problems.push(el.className + ' edges ' + left + '/' + right);
                            }
                            if (document.documentElement.scrollWidth > document.documentElement.clientWidth + 1) problems.push('horizontal overflow');
                            return problems;
                        }""")
                        problems.extend(f"{width}px #{route}: {e}" for e in errors)
                    await pg.set_viewport_size(vp)
                    await pg.wait_for_timeout(180)
                if route == "":
                    await pg.locator(".fr-plane").wait_for()
                    if name == "desktop":
                        for width in (1366, 1869, 2560):
                            await pg.set_viewport_size({"width": width, "height": 960})
                            await pg.wait_for_timeout(300)
                            # Exclude the vertical scrollbar when measuring both page margins.
                            shell = await pg.locator(".app > main").bounding_box()
                            assert shell and 0 <= width - shell["width"] <= 20, shell
                            usable = shell["width"]
                            print(f"Dashboard viewport {width}, content width {usable}")
                            for selector in (".topbar nav", ".fr-intelligence .fi-layout", ".scannerPage .terminal", "#fr #home", "#fr #tools"):
                                rect = await pg.locator(selector).first.bounding_box()
                                if not rect or rect["x"] < -1 or rect["x"] > 32 or abs(usable - 2 * rect["x"] - rect["width"]) > 1:
                                    problems.append(f"Dashboard width {width}: {selector} {rect}")
                                print(f"Dashboard width {width}: {selector} {rect}")
                            if width >= 1869 and await pg.locator(".topbar nav").evaluate("n => n.scrollWidth > n.clientWidth + 1"):
                                problems.append(f"Dashboard navigation clipped at {width}")
                            if await pg.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth + 1"):
                                problems.append(f"Dashboard horizontal overflow at {width}")
                        await pg.set_viewport_size(vp)
                        await pg.wait_for_timeout(300)
                    await pg.locator(".fr-actions button[aria-controls]").click()
                    await pg.locator("#fr-services a").first.wait_for()
                    if await pg.locator(".fr-picks a").count() != 4:
                        problems.append(f"{name}: missing featured services")
                    await pg.locator(".fr-actions button[aria-controls]").click()
                    await pg.locator(".fr-actions button").first.click()
                    for _ in range(40):
                        box = await pg.locator(".scannerPage").bounding_box()
                        if box and 0 <= box["y"] < 150:
                            break
                        await asyncio.sleep(.1)
                    else:
                        problems.append(f"{name}: scanner jump failed {box}")
                if route == "memes":
                    skip = pg.get_by_role("button", name="Skip the tour")
                    if await skip.is_visible():
                        await skip.click()
                    await pg.locator(".mm-chart canvas").first.wait_for(timeout=8000)
                    await pg.get_by_role("button", name="Expand chart").click()
                    await pg.get_by_role("button", name="Price", exact=True).click()
                    await pg.get_by_role("button", name="Restore").click()
                    await pg.get_by_label("Minimum swap").select_option("500000")
                    await pg.get_by_text("No matching swaps").wait_for(timeout=5000)
                if route.startswith("practice/pool/"):
                    await pg.get_by_role("button", name="Random start").click(timeout=8000)
                    await pg.locator(".replaybuy").click(timeout=5000)
                    await pg.get_by_role("button", name="Next ›").click(timeout=5000)
                    await pg.get_by_role("button", name="Close position").click(timeout=5000)
                    await pg.get_by_text("1 closed trade", exact=False).first.wait_for(timeout=5000)
                if route.startswith("practice/live/"):
                    await pg.get_by_role("button", name="Buy · Long").wait_for(timeout=5000)
                    assert not await pg.get_by_role("button", name="Sell · Short").count()
                if route == "charts/multi":
                    tools = pg.get_by_role("group", name="Trading workspace")
                    await pg.get_by_role("button", name="Spot / futures", exact=True).click()
                    assert await pg.locator(".chartpane").count() == 2
                    assert await pg.locator(".chartpane select").first.input_value() == "spot"
                    await pg.locator(".deskTools summary").click()
                    await pg.get_by_label("Layout or folder name").fill("Pair check")
                    await pg.get_by_role("button", name="Save layout", exact=True).click()
                    await pg.get_by_role("button", name="Pair check", exact=True).click()
                    for tab in ("Liquidity", "Strategy builder", "Discovery", "Charts"):
                        await tools.get_by_role("button", name=tab, exact=True).click()
                        await pg.wait_for_timeout(600)
                        if await pg.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth + 1"):
                            problems.append(f"{name}: desk overflow in {tab}")
                if route == "study":
                    await pg.locator(".studySummary").wait_for(timeout=12000)
                    lang = pg.get_by_label("Summary language")
                    await lang.select_option(label="অসমীয়া")
                    summary = pg.locator('.studySummary[lang="as"]')
                    await summary.get_by_text("২০টা কেণ্ডেলৰ মূল্যসীমা", exact=False).first.wait_for(timeout=5000)
                    await pg.reload()
                    await summary.wait_for(timeout=12000)
                    assert await lang.input_value() == "অসমীয়া"
                    await pg.get_by_role("heading", name="বজাৰ বিশ্লেষণ").wait_for(timeout=5000)
                if route == "radar":
                    skip = pg.get_by_role("button", name="Skip the tour")
                    if await skip.is_visible():
                        await skip.click()
                    desk = pg.locator(".page.radar")
                    # Exercise the real trial on the local fake market, after the free-tier routes.
                    assert not await desk.get_by_text("Load two hours", exact=True).count()
                    await desk.get_by_role("button", name="Start 7-day free trial").click(timeout=10000)
                    await desk.get_by_text("Load two hours", exact=True).click(timeout=10000)
                    await desk.get_by_label("Replay minute").wait_for(timeout=10000)
                    await desk.get_by_label("Net result after fees").fill("12.50")
                    await desk.get_by_text("Add trade", exact=True).click()
                    await desk.get_by_text("Net 12.50 USDT", exact=False).wait_for(timeout=5000)
                extra = await pg.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                if extra > 1:
                    problems.append(f"{name} #{route}: sideways scroll by {extra}px")
            await ctx.close()
        await b.close()
    for x in problems:
        print("FAIL", x)
    print(f"smoke test: {len(ROUTES)} routes x 2 screens, {len(problems)} problems")
    return 1 if problems else 0


def main() -> None:
    here = Path(__file__).resolve().parent
    srv = subprocess.Popen([sys.executable, str(here / "fake_market.py")], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        wait_up()
        time.sleep(8)  # first prices and order books
        code = asyncio.run(run())
    finally:
        srv.terminate()
    sys.exit(code)


if __name__ == "__main__":
    main()
