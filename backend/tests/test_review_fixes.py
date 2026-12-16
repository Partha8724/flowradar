"""Fixes from the 16 Dec 2026 site review: backup polling, owner login lock + 2-step code, arena ranking,
gold without futures, cloud backup of bot results, contact setting, 404 pages."""
import base64
import json
import time

import aiohttp
from aiohttp import web

from flowradar.arena import STRATEGIES, Arena
from flowradar.auth import Auth, totp_now
from flowradar.backup import Backup
from flowradar.config import Settings
from flowradar.payments import Payments
from flowradar.server import build_app

from test_payments import cfg_on


def test_login_lock_and_global_cap():
    a = Auth("a-long-owner-password")
    for _ in range(5):
        assert a.login("wrong", "1.1.1.1") is None
    assert a.blocked("1.1.1.1")
    assert a.login("a-long-owner-password", "1.1.1.1") is None  # locked even with the right password
    assert a.login("a-long-owner-password", "2.2.2.2")  # other visitors unaffected
    # someone rotating addresses: after 30 wrong tries in an hour nobody can log in
    b = Auth("a-long-owner-password")
    for i in range(30):
        b.login("wrong", f"10.0.0.{i}")
    assert b.login("a-long-owner-password", "9.9.9.9") is None


def test_two_step_code():
    secret = base64.b32encode(b"0123456789abcdefghij").decode()
    a = Auth("a-long-owner-password", totp_secret=secret)
    assert a.needs_code
    assert a.login("a-long-owner-password", "1.1.1.1") is None  # code missing
    assert a.login("a-long-owner-password", "1.1.1.1", "000000" if totp_now(secret)[1] != "000000" else "111111") is None
    assert a.login("a-long-owner-password", "1.1.1.1", totp_now(secret)[1])
    # RFC 6238 test vector (SHA1, T=59s -> 94287082, last 6 digits)
    rfc = base64.b32encode(b"12345678901234567890").decode()
    assert totp_now(rfc, t=59)[1] == "287082"


def test_untested_bots_rank_last(tmp_path):
    ar = Arena(tmp_path / "arena.json", None, lambda: {}, lambda s: None, lambda f: 1e9, lambda f: 1e9)  # type: ignore[arg-type]
    keys = [s.key for s in STRATEGIES]
    ar.stats[keys[0]].add(-30.0, False, 1)  # a losing bot with one trade
    ar.stats[keys[1]].add(25.0, True, 1)
    board = ar.board()
    traded = [r["key"] for r in board if r["trades"] > 0]
    assert [r["key"] for r in board][:2] == [keys[1], keys[0]] and traded == [keys[1], keys[0]]
    assert all(r["trades"] == 0 for r in board[2:])


async def test_cloud_backup_roundtrip(tmp_path):
    gist: dict = {}

    async def list_gists(r):
        return web.json_response([gist] if gist else [])

    async def create(r):
        b = await r.json()
        assert b["public"] is False and set(b["files"]) <= {"brain.json", "arena.json"}
        gist.update(id="g1", description=b["description"], files={k: {"content": v["content"]} for k, v in b["files"].items()})
        return web.json_response(gist)

    async def get(r):
        return web.json_response(gist)

    app = web.Application()
    app.router.add_get("/gists", list_gists)
    app.router.add_post("/gists", create)
    app.router.add_get("/gists/g1", get)
    rn = web.AppRunner(app)
    await rn.setup()
    site = web.TCPSite(rn, "127.0.0.1", 0)
    await site.start()
    import flowradar.backup as bk
    old = bk.API
    bk.API = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
    try:
        async with aiohttp.ClientSession() as s:
            d1 = tmp_path / "a"
            d1.mkdir()
            (d1 / "arena.json").write_text(json.dumps({"stats": {"x": 1}}))
            (d1 / "accounts.json").write_text("secret")  # never uploaded
            await Backup(s, d1, token="t").save()
            assert "accounts.json" not in gist["files"]
            d2 = tmp_path / "b"  # a fresh, wiped disk after a restart
            b2 = Backup(s, d2, token="t")
            assert await b2.restore() and json.loads((d2 / "arena.json").read_text()) == {"stats": {"x": 1}}
    finally:
        bk.API = old
        await rn.cleanup()


def test_contact_setting(tmp_path):
    import asyncio
    from cryptography.fernet import Fernet
    p = Payments(cfg_on(), data_dir=str(tmp_path), fernet=Fernet(Fernet.generate_key()))
    try:
        asyncio.run(p.update_settings({"contact": "not an email"}))
        raise AssertionError("bad email accepted")
    except ValueError:
        pass
    asyncio.run(p.update_settings({"contact": "help@flowradar.app"}))
    assert p.public_state()["contact"] == "help@flowradar.app"


async def test_poll_endpoint_and_pages(tmp_path):
    (tmp_path / "index.html").write_text("<html><meta property='og:image' content='__ORIGIN__/og.png'></html>")
    (tmp_path / "robots.txt").write_text("User-agent: *")
    c = cfg_on()
    c.enable_spot = c.enable_futures = False
    c.public_view = True
    c.web_dist = str(tmp_path)
    c.bot_data_dir = str(tmp_path / "bot")
    runner = web.AppRunner(build_app(c))
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    api = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
    try:
        async with aiohttp.ClientSession() as s:
            r = await (await s.post(api + "/api/poll", json={"hello": True, "events": True})).json()
            types = [m["type"] for m in r["messages"]]
            assert types[:2] == ["hello", "access"] and "whales" in types
            assert next(m for m in r["messages"] if m["type"] == "access")["tier"] == "free"
            assert next(m for m in r["messages"] if m["type"] == "whales")["items"] == []  # paid data stays locked
            home = await s.get(api + "/")
            assert home.status == 200 and api + "/og.png" in await home.text()
            assert (await s.get(api + "/robots.txt")).status == 200
            assert (await s.get(api + "/no-such-page")).status == 404
            assert (await s.get(api + "/missing.png")).status == 404
            a = await (await s.get(api + "/api/auth")).json()
            assert a["code"] is False
    finally:
        await runner.cleanup()


def test_contact_defaults_to_support_email(monkeypatch):
    from flowradar.config import Settings as Config
    monkeypatch.delenv("SUPPORT_EMAIL", raising=False)
    monkeypatch.setenv("CONTACT_EMAIL", "old@example.com")  # the old variable is no longer read
    assert Config().contact_email == "support@flowradar.dpdns.org"
    monkeypatch.setenv("SUPPORT_EMAIL", "")  # an empty Render variable still falls back
    assert Config().contact_email == "support@flowradar.dpdns.org"
    monkeypatch.setenv("SUPPORT_EMAIL", "help@flowradar.dpdns.org")
    assert Config().contact_email == "help@flowradar.dpdns.org"


def test_support_telegram_setting(tmp_path):
    import asyncio
    from cryptography.fernet import Fernet
    from flowradar.payments import telegram_username
    assert telegram_username("@flowradar_support") == "flowradar_support"
    assert telegram_username("https://t.me/FlowRadarHelp") == "FlowRadarHelp"
    assert telegram_username("t.me/abcd_1/") == "abcd_1"
    assert telegram_username("not a name!") is None and telegram_username("@ab") is None
    p = Payments(cfg_on(), data_dir=str(tmp_path), fernet=Fernet(Fernet.generate_key()))
    assert p.public_state()["telegram"] == "Flowrader"  # the default support Telegram, t.me/Flowrader
    try:
        asyncio.run(p.update_settings({"telegram": "https://evil.example/x"}))
        assert False, "a non-Telegram link must be refused"
    except ValueError:
        pass
    asyncio.run(p.update_settings({"telegram": "@flowradar_support"}))
    assert p.public_state()["telegram"] == "flowradar_support"
    asyncio.run(p.update_settings({"telegram": ""}))
    assert p.public_state()["telegram"] == "Flowrader"  # clearing the owner setting falls back to the default
