import json
import time
from flowradar.alert_inbox import AlertInbox
from flowradar.payments import Access


def test_inbox_isolation_and_expiry(monkeypatch):
    box = AlertInbox()
    who = Access("trial", {"data"}, int(time.time())+60, "first")
    other = Access("lite", {"data"}, who.exp, "other")
    assert box.control(Access("free", set()), "start").status == 402
    addr = json.loads(box.control(who, "start").text)["address"]
    snap = lambda symbol: {"price": 120, "market": "spot"}
    assert box.receive(addr, {"symbol": "ETHUSDT", "extra": 2}, snap).status == 400
    assert box.receive(addr, {"symbol": "BTCUSDT.P"}, snap).status == 202
    assert json.loads(box.control(other, "read").text)["events"] == []
    assert json.loads(box.control(who, "read").text)["events"][0]["symbol"] == "BTCUSDT"
    monkeypatch.setattr(time, "time", lambda: who.exp+1)
    assert box.receive(addr, {"symbol": "BTCUSDT"}, snap).status == 404
    assert json.loads(box.control(who, "read").text)["events"] == []


def test_removal_revokes_address():
    box = AlertInbox()
    who = Access("pro", {"data"}, int(time.time())+500, "paid")
    address = json.loads(box.control(who, "start").text)["address"]
    box.control(who, "remove")
    assert box.receive(address, {"symbol": "BTCUSDT"}, lambda _: {}).status == 404
