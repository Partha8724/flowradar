import asyncio
import pytest
from aiohttp import web
from flowradar.desk import preferences, validate, headlines
from flowradar.users import Users
from flowradar.tgalerts import clean_rules, evaluate
from flowradar.alertfeed import build_feed


def test_private_library_and_conflicts(tmp_path):
    users = Users("", tmp_path / "desk.db", None)
    async def check():
        data = {"folders": [{"name": "Focus", "coins": ["BTC"]}], "layouts": []}
        body = {"revision": 0, "data": data}
        assert await preferences(users, "one", body) == {"revision": 1}
        assert (await preferences(users, "one"))["data"] == data
        assert (await preferences(users, "two"))["data"] is None
        with pytest.raises(web.HTTPConflict):
            await preferences(users, "one", body)
        assert await preferences(users, "one", dict(body, revision=1)) == {"revision": 2}
        with pytest.raises(web.HTTPConflict):
            await preferences(users, "one", dict(body, revision=1))
    asyncio.run(check())


def test_typed_preferences():
    pane = dict(coin="ETH", market="spot", interval="1h")
    layout = dict(name="Spot", panes=[pane]*4, split=50, n=2, sync=["time"])
    data = dict(folders=[], layouts=[layout])
    assert validate(data) == data
    with pytest.raises(web.HTTPBadRequest):
        validate(dict(data, token="unexpected"))
    pane["coin"] = "../"
    with pytest.raises(web.HTTPBadRequest):
        validate(data)


def test_listing_host():
    def item(host):
        return dict(title="Exchange notice", publishTime=123, url="https://" + host + "/article")
    assert len(headlines([item("announcements.bybit.com"), item("www.bybit.com.fake.test")])) == 1


def test_confirmations_on_cross():
    for pressure, expected in [(70, 1), (50, 0), (None, 0)]:
        raw = dict(id="abcd", value=101, kind="above", on=True, symbol="BTCUSDT",
                   confirm=dict(share=60, spike=2, whales=5000), pressure="buy")
        rules = clean_rules([raw], [], 1000)
        state = {"hist": {}, "sig": {}}
        def check(price):
            data = dict(price=price, market="spot")
            if pressure:
                data["confirm"] = dict(buy=pressure, spike=3, whales=6000)
            feed = build_feed(["BTCUSDT"], 1000, 2000, lambda _: data, [], lambda *_: [])
            return evaluate(rules, feed, state, 2000)[0]
        assert not check(99)
        assert len(check(102)) == expected
        assert not check(103)
        assert not clean_rules([dict(raw, confirm={"share": 101})], [], 1000)
