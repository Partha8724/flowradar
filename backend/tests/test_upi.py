"""UPI with owner approval: pay the owner's UPI ID, send the UTR, the owner approves or rejects."""
import time

import aiohttp
from aiohttp import web

from flowradar.config import Settings
from flowradar.payments import DEFAULT_PLANS, Payments
from flowradar.server import build_app
from flowradar.upi import UpiError, UpiPay, clean_utr


class MemDB:
    def __init__(self):
        self.kv = {}

    def view(self):
        return {"permanent": True}

    def get(self, k):
        return self.kv.get(k)

    def put(self, k, v):
        self.kv[k] = v


def cfg_on(**kw):
    c = Settings()
    c.payments_enabled = True
    c.license_secret = "s3cret"
    c.usdt_trc20_address = ""
    c.usdt_bep20_address = ""
    for k, v in kw.items():
        setattr(c, k, v)
    return c


def raises(fn, text=""):
    try:
        fn()
    except UpiError as e:
        assert text in str(e), e
        return
    raise AssertionError("expected UpiError")


def test_usdt_prices_are_099_and_199():
    assert DEFAULT_PLANS["lite"]["price"] == 0.99 and DEFAULT_PLANS["pro"]["price"] == 1.99
    p = Payments(cfg_on())
    assert [x["price"] for x in p.public_state()["plans"]] == [0.99, 1.99]


def test_utr_cleaning():
    assert clean_utr("4123 4567 8901") == "412345678901"
    assert clean_utr("412345678901") == "412345678901"
    assert clean_utr("41234567890") == "" and clean_utr("41234567890a") == "" and clean_utr(None) == ""


def test_off_until_upi_id_set(monkeypatch):
    monkeypatch.delenv("UPI_ID", raising=False)
    u = UpiPay(Payments(cfg_on()), MemDB())
    assert u.public_view() == {"enabled": False}
    raises(lambda: u.create("lite", "412345678901", "1.1.1.1"), "not set up")
    raises(lambda: u.update_settings({"upi_id": "not a upi id"}), "UPI ID")
    u.update_settings({"upi_id": "partha@okhdfcbank", "name": "FlowRadar"})
    v = u.public_view()
    assert v["enabled"] and v["upi_id"] == "partha@okhdfcbank" and v["prices"] == {"lite": 99, "pro": 199}
    # payments off on the server: everything is free, so no UPI either
    assert not UpiPay(Payments(cfg_on(payments_enabled=False)), MemDB()).enabled


def test_env_settings_and_prices(monkeypatch):
    monkeypatch.setenv("UPI_ID", "shop@ybl")
    monkeypatch.setenv("UPI_PRICE_LITE", "149")
    u = UpiPay(Payments(cfg_on()), MemDB())
    assert u.public_view()["prices"] == {"lite": 149, "pro": 199}
    u.update_settings({"prices": {"lite": 99, "pro": 299}})
    assert u.public_view()["prices"] == {"lite": 99, "pro": 299}
    raises(lambda: u.update_settings({"prices": {"pro": 0}}), "1 - 100000")


def test_pending_approve_unlocks_and_survives_restart(monkeypatch):
    monkeypatch.setenv("UPI_ID", "shop@ybl")
    pay, db = Payments(cfg_on()), MemDB()
    u = UpiPay(pay, db)
    r = u.create("pro", "4123 4567 8901", "1.1.1.1")
    assert r["status"] == "pending" and r["amount"] == 199 and r["utr_end"] == "8901" and "utr" not in r
    st = u.status(r["claim"])
    assert st["status"] == "pending" and "license" not in st
    # the same UTR can't be sent twice; bad claims find nothing
    raises(lambda: u.create("lite", "412345678901", "2.2.2.2"), "already sent")
    raises(lambda: u.status("FR-bogus.x"), "not found")
    # restart: the request is still there (kept in the database)
    u2 = UpiPay(pay, db)
    assert [x["utr"] for x in u2.owner_list()] == ["412345678901"]
    u2.decide(r["id"], True)
    raises(lambda: u2.decide(r["id"], False), "already approved")
    st = u2.status(r["claim"])
    assert st["status"] == "approved" and st["license"] == u2.status(r["claim"])["license"]
    a = pay.access(st["license"])
    assert a.tier == "pro" and a.has("signals") and 29.9 * 86400 < a.exp - time.time() <= 30 * 86400


def test_reject_shows_reason_and_allows_new_utr(monkeypatch):
    monkeypatch.setenv("UPI_ID", "shop@ybl")
    u = UpiPay(Payments(cfg_on()), MemDB())
    r = u.create("lite", "111122223333", "1.1.1.1")
    u.decide(r["id"], False, "No payment with this UTR in my bank.")
    st = u.status(r["claim"])
    assert st["status"] == "rejected" and st["reason"] == "No payment with this UTR in my bank." and "license" not in st
    r2 = u.create("lite", "111122223333", "1.1.1.1")  # a rejected UTR may be sent again (typo fixed in the bank app...)
    u.decide(r2["id"], False)
    assert "could not find" in u.status(r2["claim"])["reason"]


def test_paying_again_extends_the_plan(monkeypatch):
    monkeypatch.setenv("UPI_ID", "shop@ybl")
    pay = Payments(cfg_on())
    u = UpiPay(pay, MemDB())
    old, d = pay.issue("lite", 10)
    r = u.create("lite", "999988887777", "1.1.1.1", current_license=old)
    u.decide(r["id"], True)
    exp = pay.access(u.status(r["claim"])["license"]).exp
    assert abs(exp - (d["exp"] + 30 * 86400)) < 5


def test_flood_limit(monkeypatch):
    monkeypatch.setenv("UPI_ID", "shop@ybl")
    u = UpiPay(Payments(cfg_on()), MemDB())
    for i in range(6):
        u.create("lite", f"10000000000{i}", "9.9.9.9")
    raises(lambda: u.create("lite", "100000000099", "9.9.9.9"), "Too many")
    u.create("lite", "100000000099", "8.8.8.8")


async def test_upi_api_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setenv("UPI_ID", "shop@ybl")
    c = cfg_on()
    c.enable_spot = c.enable_futures = False
    c.app_password = "ownerpw"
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
            b = await (await s.get(api + "/api/billing")).json()
            assert b["upi"] == {"enabled": True, "upi_id": "shop@ybl", "name": "FlowRadar", "prices": {"lite": 99, "pro": 199}}
            bad = await s.post(api + "/api/billing/upi/request", json={"plan": "lite", "utr": "123"})
            assert bad.status == 400
            r = await (await s.post(api + "/api/billing/upi/request", json={"plan": "lite", "utr": "412345678901"})).json()
            assert r["ok"] and r["status"] == "pending" and r["amount"] == 99
            st = await (await s.post(api + "/api/billing/upi/status", json={"claim": r["claim"]})).json()
            assert st["status"] == "pending"
            # only the owner can see and approve
            assert (await s.get(api + "/api/billing/upi/admin")).status == 403
            assert (await s.post(api + "/api/billing/upi/admin", json={"action": "approve", "id": r["id"]})).status == 403
            tok = (await (await s.post(api + "/api/login", json={"password": "ownerpw"})).json())["token"]
            o = {"Authorization": f"Bearer {tok}"}
            lst = await (await s.get(api + "/api/billing/upi/admin", headers=o)).json()
            assert lst["requests"][0]["utr"] == "412345678901" and lst["settings"]["prices"] == {"lite": 99, "pro": 199}
            ok = await (await s.post(api + "/api/billing/upi/admin", json={"action": "approve", "id": r["id"]}, headers=o)).json()
            assert ok["ok"] and ok["requests"][0]["status"] == "approved"
            st = await (await s.post(api + "/api/billing/upi/status", json={"claim": r["claim"]})).json()
            assert st["status"] == "approved" and st["license"]
            assert (await s.get(api + "/api/whales", headers={"X-FR-License": st["license"]})).status == 200
            # the owner changes the UPI ID and prices
            sv = await (await s.post(api + "/api/billing/upi/admin", json={"action": "settings", "upi_id": "new@okaxis", "prices": {"pro": 249}}, headers=o)).json()
            assert sv["settings"]["upi_id"] == "new@okaxis" and sv["settings"]["prices"]["pro"] == 249
            assert (await s.post(api + "/api/billing/upi/admin", json={"action": "settings", "upi_id": "1234"}, headers=o)).status == 400
    finally:
        await runner.cleanup()
