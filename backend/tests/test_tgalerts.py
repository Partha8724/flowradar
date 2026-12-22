"""Telegram alerts while FlowRadar is closed, the daily summary, and the owner's visitor count."""
import time

from flowradar.payments import Access
from flowradar.tgalerts import COOLDOWN_MS, TelegramAlerts, clean_rules, evaluate, remember, rule_limit, runnable, summary_text
from flowradar.users import Users
from flowradar.visits import Visits

NOW = 1_800_000_000_000


def rule(kind="above", value=100.0, **kw):
    return {"id": "abcd1234", "kind": kind, "symbol": "BTCUSDT", "value": value, "dir": "any", "repeat": False, "on": True,
            "created": NOW - 1000, "seen": NOW - 1000, **kw}


def feed(price=None, signal=None, whales=(), liqs=()):
    return {"coins": {"BTCUSDT": {"price": price, "signal": signal, "market": "futures", "whales": list(whales), "liqs": list(liqs)}}, "now": NOW}


def fresh():
    return {"hist": {}, "sig": {}}


def test_price_rule_needs_a_cross_and_survives_a_restart():
    r, st = rule(), fresh()
    assert evaluate([r], feed(105), st, NOW) == ([], False)  # already above: wait
    hits, dirty = evaluate([r], feed(99), st, NOW + 5000)
    assert not hits and dirty and r["armed"]
    hits, _ = evaluate([r], feed(101), fresh(), NOW + 9000)  # memory lost in between: still fires
    assert len(hits) == 1 and "BTC is above" in hits[0][1] and not r["on"] and r["fired"] == NOW + 9000
    assert evaluate([r], feed(99), st, NOW + 12000) == ([], False)


def test_move_rule_window_cooldown_and_direction():
    r, st = rule("move", 2.0, repeat=True, dir="up"), fresh()
    remember(st, feed(100), NOW)
    assert not evaluate([r], feed(97), st, NOW + 5000)[0]
    assert evaluate([r], feed(102.5), st, NOW + 10_000)[0]
    remember(st, feed(102.5), NOW + 10_000)
    assert not evaluate([r], feed(110), st, NOW + 20_000)[0]  # cooling down
    remember(st, feed(110), NOW + COOLDOWN_MS)
    assert evaluate([r], feed(113), st, NOW + COOLDOWN_MS + 20_000)[0]


def test_event_rules_only_after_the_rule_was_made():
    w = {"time": NOW - 5000, "side": "BUY", "usd": 2e6, "price": 100, "market": "spot"}
    assert not evaluate([rule("whale", 1e6)], feed(100, whales=[w]), fresh(), NOW)[0]
    w["time"] = NOW - 100
    r = rule("whale", 1e6, repeat=True)
    assert "Whale bought $2.0M of BTC" in evaluate([r], feed(100, whales=[w]), fresh(), NOW)[0][0][1]
    w2 = {**w, "time": NOW + 4000}
    assert not evaluate([r], feed(100, whales=[w2]), fresh(), NOW + 5000)[0]  # at most one a minute
    assert evaluate([r], feed(100, whales=[w2]), fresh(), NOW + 61_000)[0]
    q = {"time": NOW, "side": "LONG", "usd": 6e5, "price": 100, "venue": "OKX"}
    assert not evaluate([rule("liq", 5e5, dir="up")], feed(100, liqs=[q]), fresh(), NOW)[0]
    assert evaluate([rule("liq", 5e5, dir="down")], feed(100, liqs=[q]), fresh(), NOW)[0]


def test_flow_rule_needs_a_change():
    st = fresh()
    r = rule("flow", 0)
    assert not evaluate([r], feed(100, "HEAVY_BUY"), st, NOW)[0]
    remember(st, feed(100, "NEUTRAL"), NOW)
    assert evaluate([r], feed(100, "HEAVY_BUY"), st, NOW + 5000)[0]


def test_rules_from_a_browser_are_checked():
    good = {"id": "abcd1234", "kind": "above", "symbol": "BTCUSDT", "value": 100, "dir": "x", "on": True, "created": 5, "fired": 9e18}
    bad = [{**good, "id": "<b>"}, {**good, "id": "bbbb", "kind": "rm"}, {**good, "id": "cccc", "symbol": "btc"},
           {**good, "id": "dddd", "value": float("nan")}, {**good, "id": "eeee", "value": -1}, "text", None]
    out = clean_rules([good, good, *bad], [], NOW)
    assert len(out) == 1 and out[0]["dir"] == "any" and out[0]["seen"] == NOW and out[0]["fired"] == NOW
    assert clean_rules("no", [], NOW) == []
    # fired on the server while the browser still thinks it is on: stays off, until the person switches it on again
    old = [rule(value=100, on=False, fired=NOW - 500)]
    assert not clean_rules([{**good, "fired": 0}], old, NOW)[0]["on"]
    assert clean_rules([{**good, "fired": 0, "touched": NOW - 100}], old, NOW)[0]["on"]


def test_plan_limits():
    rs = [rule(id=f"r{i:04d}", created=i, symbol="SOLUSDT" if i % 2 else "BTCUSDT") for i in range(30)]
    assert [rule_limit(t) for t in ("free", "lite", "pro", "trial")] == [1, 5, 20, 20]
    assert [r["symbol"] for r in runnable(rs, "free", False, ["BTCUSDT"])] == ["BTCUSDT"]
    assert len(runnable(rs, "lite", True, [])) == 5


def test_summary_text():
    assert summary_text({"lines": []}, []) is None
    assert "• BTC is 5" in summary_text({"lines": ["Whales bought."]}, ["BTC is 5"])


class Pay:
    free_coins = ["BTCUSDT", "ETHUSDT"]

    def access(self, lic, owner=False):
        return Access("pro", {"data"}) if lic == "PRO" else Access("free", set())


async def make(tmp_path, f):
    u = Users("", tmp_path / "u.db", None)
    now = int(time.time())
    for k, lic in (("u1", "PRO"), ("u2", None)):
        await u._q("INSERT INTO users (id, email, pw, verified, trial_used, license, created) VALUES (?, ?, 'x', 1, 0, ?, ?)", (k, f"{k}@x.org", lic, now))

    async def get(syms, since):
        return f["feed"]

    async def note():
        return {"lines": ["Whales bought."]}, []

    t = TelegramAlerts(None, "T", u, Pay(), get, note)
    t.bot = "flow_bot"
    return u, t


def said(t):
    out = []
    while not t.q.empty():
        out.append(t.q.get_nowait())
    return out


async def test_connect_fire_stop(tmp_path):
    f = {"feed": feed(99)}
    u, t = await make(tmp_path, f)
    msg = lambda text, chat=7: {"chat": {"id": chat, "type": "private"}, "text": text}  # noqa: E731
    assert t.view({"id": "u1"})["linked"] is False
    code = (await t.act({"id": "u1"}, "link", {}))["url"].split("start=")[1]
    assert len(f"{code}") <= 64  # Telegram's limit
    await t.on_message(msg("/start wrong"))
    assert "expired" in said(t)[0][1] and not t.links
    await t.on_message({**msg("/start " + code), "chat": {"id": 7, "type": "group"}})
    assert not t.links
    await t.on_message(msg("/start " + code))
    assert "Connected" in said(t)[0][1] and t.links["u1"]["chat"] == 7 and t.view({"id": "u1"})["rules"] is None
    await t.on_message(msg("/start " + code, 8))  # one use only
    assert "expired" in said(t)[0][1]
    sent = {"id": "abcd1234", "kind": "above", "symbol": "BTCUSDT", "value": 100, "on": True}
    v = await t.act({"id": "u1"}, "rules", {"rules": [sent]})
    assert v["rules"][0]["on"] and "seen" not in v["rules"][0]
    ms = int(time.time() * 1000)
    assert await t.tick(ms) == 0
    f["feed"] = feed(101)
    assert await t.tick(ms + 5000) == 1
    chat, text, href = said(t)[0]
    assert chat == 7 and "above" in text and href.endswith("/#/coin/futures/BTCUSDT")
    t.links = {}
    await t.refresh()  # what a restart reads back
    assert not t.links["u1"]["rules"][0]["on"]
    # the same chat connected to another account moves over
    code = (await t.act({"id": "u2"}, "link", {}))["url"].split("start=")[1]
    await t.on_message(msg("/start " + code))
    assert list(t.links) == ["u2"]
    await t.on_message(msg("/stop"))
    assert not t.links and await u._q("SELECT * FROM tg_links", (), True) == []


async def test_free_plan_and_daily_summary(tmp_path):
    f = {"feed": feed(99)}
    u, t = await make(tmp_path, f)
    await t.connect("u2", 9)
    sol = {"id": "abcd1234", "kind": "above", "symbol": "SOLUSDT", "value": 100, "on": True}
    await t.act({"id": "u2"}, "rules", {"rules": [sol]})
    assert t.running(t.links["u2"]) == []  # a paid coin on the free plan
    day = 1_800_000_000 // 86400 * 86400
    assert not await t.daily(day + 2 * 3600)
    assert await t.daily(day + 3 * 3600)
    assert "daily summary" in said(t)[0][1]
    t._day = ""
    assert not await t.daily(day + 3 * 3600 + 60) and not said(t)  # once a day, also after a restart
    await t.on_message({"chat": {"id": 9, "type": "private"}, "text": "/summary"})
    said(t)
    await t.daily(day + 27 * 3600)
    assert not said(t)


async def test_blocked_bot_is_forgotten_and_token_never_logged(tmp_path, caplog):
    import asyncio
    u, t = await make(tmp_path, {})
    await t.connect("u1", 7)

    async def call(method, timeout=20, **body):
        return 403, {"description": "Forbidden: bot was blocked by the user"}

    t._call = call
    t.say(7, "x")
    task = asyncio.create_task(t.sender())
    await asyncio.sleep(0.1)
    task.cancel()
    assert not t.links


class KV(dict):
    put = dict.__setitem__


def test_visits_count_people_once_a_day_and_forget_them():
    db = KV()
    v = Visits(db)
    d = 1_800_000_000
    for ip, ua in (("1.1.1.1", "Chrome"), ("1.1.1.1", "Chrome"), ("1.1.1.2", "Chrome"), ("1.1.1.3", "Googlebot"), ("1.1.1.4", "")):
        v.add(ip, ua, d)
    v.save()
    assert "1.1.1.1" not in db["visits.v1"]
    v = Visits(db)
    v.add("1.1.1.1", "Chrome", d)  # after a restart: still the same person
    assert list(v.days.values()) == [2]
    old = set(v.seen)
    v.add("1.1.1.1", "Chrome", d + 86400)
    v.save()
    assert list(v.days.values()) == [2, 1] and not any(h in db["visits.v1"] for h in old)
    Visits(None).save()
