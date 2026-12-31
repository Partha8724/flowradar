import json
import time

import aiohttp
import pytest
from aiohttp import web

from flowradar.config import Settings
from flowradar.payments import USDT_TRC20_CONTRACT, Payments
from flowradar.server import build_app

ADDR = "TXyzMyWallet1111111111111111111111"


def cfg_on(**kw):
    c = Settings()
    c.payments_enabled = True
    c.license_secret = "s3cret"
    c.usdt_trc20_address = ADDR
    c.usdt_bep20_address = "0x1111111111111111111111111111111111111111"
    for k, v in kw.items():
        setattr(c, k, v)
    return c


def test_licenses_and_access():
    p = Payments(cfg_on())
    assert p.access(None).tier == "free" and not p.access(None).has("data")
    lic, d = p.issue("lite", 30)
    a = p.access(lic)
    assert a.tier == "lite" and a.has("data") and not a.has("forex")
    pro, _ = p.issue("pro", 30)
    assert p.access(pro).has("signals") and p.access(pro).has("forex")
    # tampering with the token breaks the signature
    body, sig = lic[3:].rsplit(".", 1)
    assert p.access("FR-" + body + "x." + sig).tier == "free"
    # a token from another server (other secret) is not valid here
    other = Payments(cfg_on(license_secret="different"))
    assert other.access(lic).tier == "free"
    # expired
    old, _ = p.issue("pro", -1)
    assert p.access(old).tier == "free"
    # owner and payments-off always have everything
    assert p.access(None, owner=True).tier == "owner"
    assert Payments(cfg_on(payments_enabled=False)).access(None).has("signals")


def test_trial_only_once():
    p = Payments(cfg_on())
    lic, d = p.start_trial("1.2.3.4", None)
    a = p.access(lic)
    assert a.tier == "trial" and a.has("signals") and 6.99 * 86400 < d["exp"] - time.time() <= 7 * 86400
    try:
        p.start_trial("1.2.3.4", lic)
        raise AssertionError("second trial while active")
    except ValueError:
        pass
    ended, _ = p.issue("trial", -0.01)
    try:
        p.start_trial("5.6.7.8", ended)
        raise AssertionError("trial again after it ended")
    except ValueError as e:
        assert "ended" in str(e)


async def test_invoice_paid_on_tron():
    p = Payments(cfg_on())
    inv = p.create_invoice("pro", "trc20")
    amt = float(inv["amount"])
    assert 1.99 < amt < 2.09 and inv["address"] == ADDR
    inv2 = p.create_invoice("pro", "trc20")
    assert inv2["invoice"] != inv["invoice"]
    paid = {"tx": []}

    async def fake_tron(addr, since):
        return paid["tx"]
    p._tron = fake_tron
    r = await p.check_invoice(inv["invoice"])
    assert r["paid"] is False
    paid["tx"] = [{"hash": "aa11", "amount": round(amt - 0.0001, 4), "time": time.time()}]  # wrong amount
    p._check_cache.clear()
    assert (await p.check_invoice(inv["invoice"]))["paid"] is False
    paid["tx"].append({"hash": "bb22", "amount": amt, "time": time.time()})  # exact amount
    p._check_cache.clear()
    r = await p.check_invoice(inv["invoice"])
    assert r["paid"] is True and p.access(r["license"]).tier == "pro" and p.paid_log[0]["tx"] == "bb22"
    # a payment made long before the invoice does not count
    p2 = Payments(cfg_on())
    inv3 = p2.create_invoice("lite", "trc20")

    async def old_tx(addr, since):
        return [{"hash": "cc33", "amount": float(inv3["amount"]), "time": time.time() - 7200}]
    p2._tron = old_tx
    assert (await p2.check_invoice(inv3["invoice"]))["paid"] is False


async def test_tron_and_bsc_parsing():
    p = Payments(cfg_on())

    async def fake_get(method, url, **kw):
        if "trongrid" in url:
            return {"data": [
                {"transaction_id": "t1", "from": "TPayer1", "to": ADDR, "value": "9993700", "block_timestamp": 1_800_000_000_000,
                 "token_info": {"address": USDT_TRC20_CONTRACT, "decimals": 6}},
                {"transaction_id": "fake", "to": ADDR, "value": "9993700", "block_timestamp": 1_800_000_000_000,
                 "token_info": {"address": "TFakeUSDT", "decimals": 6}},  # a fake token must be ignored
            ]}
        body = kw["json"]
        if body["method"] == "eth_blockNumber":
            return {"result": hex(1000)}
        return {"result": [{"transactionHash": "b1", "data": hex(int(5.5 * 10**18)),
                            "topics": ["0xddf2", "0x" + "0" * 24 + "ab" * 20, "0x" + "0" * 24 + "11" * 20]}]}
    p._get_json = fake_get
    tr = await p._tron(ADDR, 0)
    assert tr == [{"hash": "t1", "amount": 9.9937, "time": 1_800_000_000.0, "from": "TPayer1", "to": ADDR, "source": "blockchain"}]
    bs = await p._bsc("0x1111111111111111111111111111111111111111")
    assert bs[0]["hash"] == "b1" and abs(bs[0]["amount"] - 5.5) < 1e-9
    assert bs[0]["from"] == "0x" + "ab" * 20 and bs[0]["to"] == "0x1111111111111111111111111111111111111111"  # payer from the Transfer log


async def test_server_gates_data_by_plan(tmp_path):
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
            assert b["enabled"] and b["access"]["tier"] == "free" and {p["key"] for p in b["plans"]} == {"lite", "pro"}
            assert (await s.get(api + "/api/whales")).status == 402
            assert (await s.get(api + "/api/positions")).status == 402
            t = await (await s.post(api + "/api/billing/trial", json={})).json()
            h = {"X-FR-License": t["license"]}
            assert (await s.get(api + "/api/whales", headers=h)).status == 200
            assert (await (await s.get(api + "/api/billing", headers=h)).json())["access"]["tier"] == "trial"
            inv = await (await s.post(api + "/api/billing/invoice", json={"plan": "pro", "network": "trc20"})).json()
            assert inv["ok"] and inv["address"] == ADDR
            # only the owner can hand out licenses
            assert (await s.post(api + "/api/billing/issue", json={"plan": "pro", "days": 30})).status == 403
            tok = (await (await s.post(api + "/api/login", json={"password": "ownerpw"})).json())["token"]
            o = {"Authorization": f"Bearer {tok}"}
            g = await (await s.post(api + "/api/billing/issue", json={"plan": "lite", "days": 7, "note": "UPI"}, headers=o)).json()
            assert g["ok"] and (await s.get(api + "/api/whales", headers={"X-FR-License": g["license"]})).status == 200
            async with s.ws_connect(api.replace("http", "ws") + "/ws") as ws:
                msgs = [json.loads((await ws.receive(timeout=3)).data) for _ in range(2)]
                assert msgs[1]["type"] == "access" and msgs[1]["tier"] == "free"
    finally:
        await runner.cleanup()


async def test_owner_settings_and_binance_deposits(tmp_path):
    from cryptography.fernet import Fernet
    c = cfg_on(usdt_trc20_address="", usdt_bep20_address="")
    p = Payments(c, data_dir=str(tmp_path), fernet=Fernet(Fernet.generate_key()))
    assert p.networks() == []
    for bad in ({"trc20": "hello"}, {"bep20": "0x12"}, {"plans": {"pro": {"price": 0, "days": 30}}}):
        try:
            await p.update_settings(bad)
            raise AssertionError(bad)
        except ValueError:
            pass
    v = await p.update_settings({"trc20": "TQn9Y2khEsLJW1ChVWFMSMeRDow5KcbLSE", "plans": {"pro": {"price": 7.99, "days": 30}},
                                 "trial_days": 2, "free_coins": ["btc", "SOLUSDT"]})
    assert v["plans"]["pro"]["price"] == 7.99 and v["trial_days"] == 2 and v["free_coins"] == ["BTCUSDT", "SOLUSDT"]
    assert [n["key"] for n in p.networks()] == ["trc20"]
    # saved: a new instance (server restart on a normal disk) reads it back
    p2 = Payments(c, data_dir=str(tmp_path), fernet=p.fernet)
    assert p2.plans["pro"]["price"] == 7.99 and p2.trc20 == p.trc20

    # Binance key: withdrawals refused, read-only accepted and stored encrypted
    async def test_bad(key, sec):
        raise ValueError("This key can WITHDRAW money - refused.")
    p.test_binance = test_bad
    try:
        await p.update_settings({"binance_key": "K" * 64, "binance_secret": "S" * 64})
        raise AssertionError("withdrawal key accepted")
    except ValueError:
        pass

    async def test_ok(key, sec):
        return {"read_only": True, "ip_restricted": False, "checked": 1}
    p.test_binance = test_ok
    await p.update_settings({"binance_key": "K" * 64, "binance_secret": "S" * 64})
    assert "S" * 64 not in (tmp_path / "business.json").read_text() and p.binance_keys() == ("K" * 64, "S" * 64)

    # a Binance-to-Binance transfer (no blockchain tx) unlocks the plan via deposit history
    inv = p.create_invoice("pro", "trc20")

    async def deposits(since):
        return [{"hash": "Off-chain transfer 123", "amount": float(inv["amount"]), "time": time.time(), "net": "trc20"}]

    async def chain_down(net, addr, since):
        raise RuntimeError("trongrid down")
    p._binance_deposits = deposits
    p._incoming = chain_down
    r = await p.check_invoice(inv["invoice"])
    assert r["paid"] and p.access(r["license"]).tier == "pro"


async def test_payment_history_records_wallets_and_survives_restart(tmp_path):
    p = Payments(cfg_on(), data_dir=str(tmp_path))
    inv = p.create_invoice("lite", "trc20", user_id="u123")
    amt = float(inv["amount"])

    async def fake_tron(addr, since):
        return [{"hash": "cc33", "amount": amt, "time": time.time(), "from": "TPayerWallet111", "to": addr, "source": "blockchain"}]
    p._tron = fake_tron
    r = await p.check_invoice(inv["invoice"])
    assert r["paid"] is True and r["user"] == "u123"
    e = p.paid_log[-1]
    assert (e["from"], e["to"], e["wallet"], e["user"], e["source"]) == ("TPayerWallet111", ADDR, ADDR, "u123", "blockchain")
    p.note_payment_user("cc33", "buyer@example.com")
    # a restart (new object, same folder) keeps the history, the payer and the account email
    p2 = Payments(cfg_on(), data_dir=str(tmp_path))
    assert [(x["tx"], x["from"], x.get("email")) for x in p2.paid_log] == [("cc33", "TPayerWallet111", "buyer@example.com")]


def test_no_database_file_without_a_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Payments(cfg_on())
    assert not (tmp_path / "flowradar.db").exists()


def test_trial_is_one_week_with_everything():
    p = Payments(cfg_on())
    assert p.trial_days == 7 and p.public_state()["trial_days"] == 7
    lic, d = p.start_trial("9.9.9.9", None)
    a = p.access(lic)
    from flowradar.payments import ALL_FEATURES
    assert a.tier == "trial" and set(ALL_FEATURES) <= a.features
    # it ends by itself: after 7 days the same key gives the free view, and no second trial
    ended, _ = p.issue("trial", -0.001)
    assert p.access(ended).tier == "free" and not p.trial_available("8.8.8.8", ended)


def test_old_three_day_setting_becomes_one_week_once(tmp_path):
    # the live server: TRIAL_DAYS=3 copied from the old .env.example, or 3 saved on the owner page
    (tmp_path / "business.json").write_text(json.dumps({"trial_days": 3}))
    p = Payments(cfg_on(trial_days=3), data_dir=str(tmp_path))
    assert p.trial_days == 7
    assert json.loads((tmp_path / "business.json").read_text())["trial_days"] == 7
    # the owner can still choose a shorter trial later, and it stays
    p2 = Payments(cfg_on(trial_days=3), data_dir=str(tmp_path / "other"))
    assert p2.trial_days == 7
    (tmp_path / "b2").mkdir()
    (tmp_path / "b2" / "business.json").write_text(json.dumps({"trial_days": 3, "trial_month_v1": True}))
    assert Payments(cfg_on(), data_dir=str(tmp_path / "b2")).trial_days == 3
    # any other length the owner picked is left alone
    (tmp_path / "b3").mkdir()
    (tmp_path / "b3" / "business.json").write_text(json.dumps({"trial_days": 7}))
    assert Payments(cfg_on(), data_dir=str(tmp_path / "b3")).trial_days == 7


async def test_trial_expiry_on_an_open_connection():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from flowradar.server import FlowRadar
    from flowradar.payments import Access, ALL_FEATURES
    client = SimpleNamespace(access=Access("trial", set(ALL_FEATURES), int(time.time()) - 1),
                             send=AsyncMock(), focus=("spot", "SOLUSDT"), scanner=None, metals=True)
    server = SimpleNamespace(clients=[client], payments=Payments(cfg_on()))
    await FlowRadar._broadcast_scanner(server)
    assert client.access.tier == "free" and not client.access.has("data")
    assert not client.metals and client.focus is None
    assert client.send.await_args_list[0].args[0]["tier"] == "free"


async def test_upgrade_preserves_issued_licenses_and_limits_new_trials(tmp_path):
    cfg = cfg_on(trial_days=30)
    old = Payments(cfg)
    existing, claims = old.issue("trial", 30)
    (tmp_path / "business.json").write_text(json.dumps({"trial_days": 30, "trial_month_v1": True}))
    p = Payments(cfg, data_dir=str(tmp_path))
    assert p.trial_days == 7
    assert p.access(existing).exp == claims["exp"]
    _, fresh = p.start_trial("10.10.10.10", None)
    assert abs(fresh["exp"] - fresh["iat"] - 7 * 86400) <= 1
    assert [(key, plan["price"], plan["days"]) for key, plan in p.plans.items()] == [
        ("lite", 0.99, 30), ("pro", 1.99, 30)]
    with pytest.raises(ValueError):
        await p.update_settings({"trial_days": 8})


async def test_owner_shortens_trial_after_the_switch(tmp_path):
    p = Payments(cfg_on(trial_days=3), data_dir=str(tmp_path))
    assert p.trial_days == 7
    await p.update_settings({"trial_days": 5})
    assert Payments(cfg_on(trial_days=3), data_dir=str(tmp_path)).trial_days == 5


def test_network_limit_with_accounts_lets_a_shared_mobile_network_through():
    p = Payments(cfg_on())
    ip = "100.64.0.1"  # one carrier address shared by many phones
    for _ in range(2):
        p.start_trial(ip, None)
    assert not p.trial_available(ip, None)  # no accounts: 2 per network
    assert p.trial_available(ip, None, accounts=True)
    for _ in range(3):
        p.start_trial(ip, None, accounts=True)
    assert not p.trial_available(ip, None, accounts=True)  # 5 a day from one network, then it waits


def test_no_trial_when_owner_sets_zero():
    p = Payments(cfg_on(trial_days=0))
    assert not p.trial_available("1.1.1.1", None)
    try:
        p.start_trial("1.1.1.1", None)
        raise AssertionError("trial with 0 days")
    except ValueError:
        pass
