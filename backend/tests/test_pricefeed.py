"""Gold, silver and EUR/USD stay live without an MT5 broker: public OKX / Binance prices feed the forex page."""
from __future__ import annotations

import time

from flowradar.metals import MetalsState
from flowradar.pricefeed import SOURCES, PublicPriceFeed, binance_day_open, binance_tick, okx_tick

GOLD, SILVER, EUR = SOURCES


def _okx(inst: str, bid: str, ask: str, sod: str = "4000") -> dict:
    return {"code": "0", "data": [{"instId": inst, "last": ask, "bidPx": bid, "askPx": ask, "sodUtc0": sod, "ts": str(int(time.time() * 1000))}]}


class _Resp:
    def __init__(self, body, status=200):
        self.body, self.status = body, status

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def json(self, content_type=None):
        return self.body


class _Session:
    def __init__(self, answers: dict[str, object]):
        self.answers = answers

    def get(self, url, params=None, timeout=None):
        a = self.answers.get(params["instId"])
        return _Resp(a) if not isinstance(a, int) else _Resp({}, a)


class _Binance:
    def __init__(self, fail=False):
        self.fail = fail

    async def get(self, path, params=None, retries=5):
        if self.fail:
            raise RuntimeError("cannot reach Binance")
        if path.endswith("bookTicker"):
            return {"symbol": "EURUSDT", "bidPrice": "1.1500", "askPrice": "1.1501"}
        return [[0, "1.1400", "1.16", "1.13", "1.15"]]


def test_answers_are_read_and_bad_ones_are_refused():
    tick, sod = okx_tick(GOLD, _okx("XAU-USDT-SWAP", "4022.2", "4022.3", "4006.4"))
    assert tick["bid"] == 4022.2 and tick["ask"] == 4022.3 and tick["source"] == "okx" and sod == 4006.4
    assert okx_tick(GOLD, _okx("XAG-USDT-SWAP", "42", "42.1")) is None  # another instrument's answer is never used
    assert okx_tick(GOLD, {"code": "51001", "data": []}) is None
    assert binance_tick(EUR, {"symbol": "EURUSDT", "bidPrice": "0", "askPrice": "1.15"}) is None  # no made-up price
    assert binance_day_open(EUR, [[0, "1.14"]]) == 1.14 and binance_day_open(EUR, []) == 0.0


async def test_prices_fill_the_forex_page_with_their_source():
    m = MetalsState()
    feed = PublicPriceFeed(_Session({"XAU-USDT-SWAP": _okx("XAU-USDT-SWAP", "4022.2", "4022.4", "4000"),
                                     "XAG-USDT-SWAP": _okx("XAG-USDT-SWAP", "42.46", "42.47", "43.36")}), m, _Binance())
    assert await feed.poll_once() == 3
    v = m.view()
    gold, eur = v["symbols"]["XAUUSD"], v["symbols"]["EURUSD"]
    assert gold["source"] == "okx" and gold["mid"] == 4022.3 and gold["chg_pct"] == 0.558 and gold["category"] == "metals"
    assert eur["source"] == "binance" and eur["bid"] == 1.15 and eur["category"] == "forex" and eur["day_open"] == 1.14
    assert "OKX" in gold["description"] and "USDT" in gold["description"]  # the page says where the price comes from
    assert v["bridge_connected"] is False
    pv = feed.view()
    assert pv["on"] and pv["symbols"] == ["XAUUSD", "XAGUSD", "EURUSD"] and pv["venues"] == ["Binance", "OKX"]


async def test_a_failing_source_is_left_out_and_named():
    m = MetalsState()
    feed = PublicPriceFeed(_Session({"XAU-USDT-SWAP": _okx("XAU-USDT-SWAP", "4022.2", "4022.4"), "XAG-USDT-SWAP": 503}), m, _Binance(fail=True))
    assert await feed.poll_once() == 1
    assert set(feed.view()["symbols"]) == {"XAUUSD"}
    assert set(feed.errors) == {"XAGUSD", "EURUSD"}
    assert m.symbols["XAGUSD"].bid == 0  # nothing invented for the missing ones


async def test_the_mt5_bridge_takes_over():
    m = MetalsState()
    feed = PublicPriceFeed(_Session({"XAU-USDT-SWAP": _okx("XAU-USDT-SWAP", "4022.2", "4022.4")}), m, None)
    assert [s.symbol for s in feed.sources] == ["XAUUSD", "XAGUSD"]  # no Binance on this server: no EUR/USD
    await feed.poll_once()
    m.bridge_connected = True
    assert await feed.poll_once() == 0  # paused while the broker is connected
    m.handle({"type": "ticks", "items": [{"symbol": "XAUUSD", "bid": 4030.0, "ask": 4030.3}]})
    assert m.view()["symbols"]["XAUUSD"]["source"] == "mt5" and m.symbols["XAUUSD"].bid == 4030.0
