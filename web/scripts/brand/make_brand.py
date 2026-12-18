"""Makes every FlowRadar logo file from one design (rising candles on a graphite tile, faint radar ring):

  web/public: icon.svg, favicon.ico, favicon-32.png, icon-192.png, icon-512.png, apple-touch-icon.png, og.png
  mobile/assets: icon-only.png, icon-foreground.png, icon-background.png, splash.png, splash-dark.png
  (then, in mobile/: npx capacitor-assets generate --android ...)

Run: python3 web/scripts/brand/make_brand.py   (needs Playwright with Chromium, Pillow, and the Inter font)
"""
import asyncio
import io
from pathlib import Path

from PIL import Image
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[3]
PUBLIC = ROOT / "web" / "public"
ASSETS = ROOT / "mobile" / "assets"

DEFS = """<defs>
<linearGradient id="fr-tile" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1c1f26"/><stop offset="1" stop-color="#07080a"/></linearGradient>
<linearGradient id="fr-up" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3ee09a"/><stop offset="1" stop-color="#16a866"/></linearGradient>
<radialGradient id="fr-glow" cx="0.68" cy="0.3" r="0.6"><stop offset="0" stop-color="#1fc77e" stop-opacity=".22"/><stop offset="1" stop-color="#1fc77e" stop-opacity="0"/></radialGradient>
</defs>"""
MARK = """<circle cx="32" cy="32" r="22" fill="none" stroke="#fff" stroke-opacity=".09" stroke-width="2"/>
<g stroke-linecap="round" stroke-width="2.4">
<line x1="20" y1="34" x2="20" y2="48" stroke="#fff" stroke-opacity=".45"/><rect x="16" y="37" width="8" height="8" rx="2" fill="#fff" fill-opacity=".5"/>
<line x1="32" y1="23" x2="32" y2="47" stroke="#fff" stroke-opacity=".85"/><rect x="28" y="27" width="8" height="15" rx="2" fill="#fff" fill-opacity=".9"/>
<line x1="44" y1="11" x2="44" y2="45" stroke="#3ee09a"/><rect x="40" y="15" width="8" height="24" rx="2" fill="url(#fr-up)"/>
</g>"""


def tile_svg(rx: float = 15, edge: bool = True, mark_scale: float = 1.0) -> str:
    """The logo tile. rx=0 and a smaller mark for icons that phones crop into their own shape."""
    t = (64 - 64 * mark_scale) / 2
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">{DEFS}'
            f'<rect width="64" height="64" rx="{rx}" fill="url(#fr-tile)"/><rect width="64" height="64" rx="{rx}" fill="url(#fr-glow)"/>'
            + (f'<rect x=".75" y=".75" width="62.5" height="62.5" rx="{max(rx - .75, 0)}" fill="none" stroke="#fff" stroke-opacity=".1" stroke-width="1.5"/>' if edge else "")
            + f'<g transform="translate({t} {t}) scale({mark_scale})">{MARK}</g></svg>')


def mark_only_svg(scale: float) -> str:
    t = (64 - 64 * scale) / 2
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">{DEFS}<g transform="translate({t} {t}) scale({scale})">{MARK}</g></svg>'


def page(body: str, w: int, h: int, bg: str = "transparent") -> str:
    return (f"<html><head><style>html,body{{margin:0;width:{w}px;height:{h}px;background:{bg};overflow:hidden}}"
            f"svg{{display:block}}</style></head><body>{body}</body></html>")


async def shot(pg, html: str, w: int, h: int) -> Image.Image:
    await pg.set_viewport_size({"width": w, "height": h})
    await pg.set_content(html)
    await pg.wait_for_timeout(150)
    return Image.open(io.BytesIO(await pg.screenshot(omit_background=True))).convert("RGBA")


async def main() -> None:
    PUBLIC.mkdir(exist_ok=True)
    ASSETS.mkdir(exist_ok=True)
    (PUBLIC / "icon.svg").write_text(tile_svg() + "\n")
    async with async_playwright() as p:
        b = await p.chromium.launch()
        pg = await b.new_page()

        async def svg_png(svg: str, size: int) -> Image.Image:
            return await shot(pg, page(svg.replace("<svg ", f'<svg width="{size}" height="{size}" ', 1), size, size), size, size)

        (await svg_png(tile_svg(), 32)).save(PUBLIC / "favicon-32.png")
        (await svg_png(tile_svg(), 192)).save(PUBLIC / "icon-192.png")
        (await svg_png(tile_svg(rx=0, edge=False, mark_scale=0.82), 512)).save(PUBLIC / "icon-512.png")  # also "maskable"
        (await svg_png(tile_svg(rx=0, edge=False, mark_scale=0.86), 180)).convert("RGB").save(PUBLIC / "apple-touch-icon.png")  # iPhone rounds it
        ico = await svg_png(tile_svg(), 48)
        ico.save(PUBLIC / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)])

        # app icons: full tile (old phones), and the two layers of Android's adaptive icon (safe zone: middle 66%)
        (await svg_png(tile_svg(rx=0, edge=False, mark_scale=0.84), 1024)).convert("RGB").save(ASSETS / "icon-only.png")
        bg_svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">{DEFS}<rect width="64" height="64" fill="url(#fr-tile)"/><rect width="64" height="64" fill="url(#fr-glow)"/></svg>'
        (await svg_png(bg_svg, 1024)).convert("RGB").save(ASSETS / "icon-background.png")
        (await svg_png(mark_only_svg(0.62), 1024)).save(ASSETS / "icon-foreground.png")

        # splash: the tile and the name in the middle of a dark screen
        tile = tile_svg().replace("<svg ", '<svg width="470" height="470" ', 1)
        splash = page(f"""<div style="position:absolute;inset:0;display:grid;place-items:center;background:#060708">
          <div style="display:grid;justify-items:center;gap:56px;transform:translateY(40px)">
          <div style="filter:drop-shadow(0 30px 80px rgba(31,199,126,.18))">{tile}</div>
          <div style="font:700 96px Inter;letter-spacing:-2px;color:#eceef2">FlowRadar</div></div></div>""", 2732, 2732, "#060708")
        img = await shot(pg, splash, 2732, 2732)
        img.convert("RGB").save(ASSETS / "splash.png")
        img.convert("RGB").save(ASSETS / "splash-dark.png")

        # share picture (links in chats and social posts): real words only, no numbers
        og_tile = tile_svg().replace("<svg ", '<svg width="76" height="76" ', 1)
        big = tile_svg().replace("<svg ", '<svg width="380" height="380" ', 1)
        og = page(f"""<div style="position:absolute;inset:0;background:#060708;font-family:Inter;color:#eceef2">
          <div style="position:absolute;right:-60px;top:-80px;width:760px;height:760px;background:radial-gradient(closest-side,rgba(31,199,126,.16),transparent)"></div>
          <div style="position:absolute;left:80px;top:150px;display:flex;align-items:center;gap:22px">{og_tile}
            <span style="font:700 44px Inter;letter-spacing:-1px">FlowRadar</span></div>
          <div style="position:absolute;left:80px;top:290px;font:700 64px/1.08 Inter;letter-spacing:-2px;width:620px">See where the money moves.
            <span style="color:#7c828c">Every trade, every second.</span></div>
          <div style="position:absolute;right:110px;top:125px;filter:drop-shadow(0 40px 90px rgba(0,0,0,.6))">{big}</div></div>""", 1200, 630, "#060708")
        (await shot(pg, og, 1200, 630)).convert("RGB").save(PUBLIC / "og.png", optimize=True)
        await b.close()
    for f in ["icon.svg", "favicon.ico", "favicon-32.png", "icon-192.png", "icon-512.png", "apple-touch-icon.png", "og.png"]:
        print("web/public/" + f)
    for f in ["icon-only.png", "icon-foreground.png", "icon-background.png", "splash.png", "splash-dark.png"]:
        print("mobile/assets/" + f)


if __name__ == "__main__":
    asyncio.run(main())
