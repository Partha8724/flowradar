"""Candle history keeps working when Binance refuses the server: OKX, then Gate.io."""
import time

import pytest

from flowradar.binance_rest import BinanceBusy
from flowradar.candles import UNKNOWN, CandleFeed, NoHistory
from flowradar.signals import H, SignalEngine, detect, structures, atr_list


class BusyRest:
    calls = 0

    async def get(self, path, params, retries=0):
        BusyRest.calls += 1
        raise BinanceBusy("HTTP 418, wait 3229s")


def okx_rows(n, now_ms):
    """OKX history-candles: newest first; [ts, o, h, l, c, vol, volCcy, volCcyQuote, confirm]; newest is still open."""
    last = now_ms // H * H
    rows = []
    for i in range(n):
        t = last - i * H
        p = 100 + (t // H) % 7
        rows.append([str(t), str(p), str(p + 2), str(p - 2), str(p + 1), "10", "1000", "1050", "0" if i == 0 else "1"])
    return rows


class Feed(CandleFeed):
    def __init__(self, rest, okx=None, gate=None):
        super().__init__(rest, session=None)
        self.okx, self.gate, self.urls = okx, gate, []

    async def _json(self, url, params):
        self.urls.append((url, dict(params)))
        if "okx" in url:
            if self.okx is None:
                raise RuntimeError("HTTP 403")
            rows = [r for r in self.okx if "after" not in params or int(r[0]) < params["after"]]
            return {"code": "0", "msg": "", "data": rows[: params["limit"]]}
        if self.gate is None:
            raise RuntimeError("HTTP 403")
        return [r for r in self.gate if params["from"] <= int(r[0]) <= params["to"]]


async def test_okx_when_binance_is_busy():
    now = int(time.time() * 1000)
    f = Feed(BusyRest(), okx=okx_rows(260, now))
    rows = await f.klines("BTCUSDT", "1h", limit=200)
    assert f.last_source == "okx" and "binance" in f.last_errors
    assert len(rows) == 200
    assert [r[0] for r in rows] == sorted(r[0] for r in rows)  # oldest first
    assert rows[-1][0] + H <= now  # closed candles only (the open one is dropped)
    assert rows[-1][6] == 1050 and rows[-1][7] == UNKNOWN  # quote volume; buy/sell split unknown
    assert all(u[1]["instId"] == "BTC-USDT" and u[1]["bar"] == "1H" for u in f.urls)


async def test_gate_when_binance_and_okx_fail():
    now = int(time.time() * 1000)
    last = now // H * H
    # Gate: oldest first; [time s, quote vol, close, high, low, open, base vol, closed]
    gate = [[str((last - i * H) // 1000), "5000", str(101 + i), str(103 + i), str(99 + i), str(100 + i), "50", "true" if i else "false"]
            for i in range(30, -1, -1)]
    f = Feed(BusyRest(), okx=None, gate=gate)
    rows = await f.klines("ETHUSDT", "1h", limit=20)
    assert f.last_source == "gate" and len(rows) == 20
    t, o, h, lo, c, base, qv, tb = rows[-1]
    i = (last - t) // H
    assert (o, h, lo, c, base, qv, tb) == (100 + i, 103 + i, 99 + i, 101 + i, 50, 5000, UNKNOWN)
    assert f.urls[-1][1]["currency_pair"] == "ETH_USDT"


async def test_every_source_failing_says_so():
    with pytest.raises(NoHistory) as e:
        await Feed(BusyRest()).klines("BTCUSDT", "1h", limit=10)
    assert all(k in str(e.value) for k in ("binance", "okx", "gate", "coinbase"))


async def test_okx_history_pages_back_to_the_start():
    now = int(time.time() * 1000)
    f = Feed(BusyRest(), okx=okx_rows(350, now))
    start = now // H * H - 300 * H
    rows = await f.klines("BTCUSDT", "1h", start_ms=start)
    assert rows[0][0] == start and len(rows) == 300 and len([u for u in f.urls if "okx" in u[0]]) == 4


async def test_signals_work_on_backup_data_and_use_our_own_split():
    now = int(time.time() * 1000)

    class Flow:
        data_since = time.time() - 7200
        windows = {"1h": type("W", (), {"tot": {"buy_q": 700.0, "sell_q": 300.0}})()}

    class Info:
        quote_volume_24h = 1e9

    eng = SignalEngine(BusyRest(), lambda: {"BTCUSDT": Info()}, flow_fn=lambda s: Flow(), feed=Feed(BusyRest(), okx=okx_rows(520, now)))
    hour = now // H * H
    eng.record_split(now=hour / 1000 + 60)  # one minute after the hour: keep the last hour's split
    assert eng.live_split["BTCUSDT"] == {hour - H: 0.7}
    await eng.refresh_coin("BTCUSDT")
    cs = eng.h1["BTCUSDT"]
    assert len(cs) == 500 and eng.source == "okx" and eng.view()["source"] == "OKX (backup)"
    assert cs[-1][0] == hour - H and cs[-1][6] == pytest.approx(0.7 * cs[-1][5])  # our own measured split
    assert cs[-2][6] == UNKNOWN


def test_unknown_split_skips_only_that_check():
    # a clean breakout: flat range, then a big-volume close above it
    cs = []
    for i in range(119):
        p = 100 + (i % 5) * 0.2
        cs.append([i * H, p, p + 0.5, p - 0.5, p + 0.1, 1000.0, UNKNOWN])
    cs.append([119 * H, 100.8, 104, 100.6, 103.5, 5000.0, UNKNOWN])
    h, lo, o, c = ([x[k] for x in cs] for k in (2, 3, 1, 4))
    a = atr_list(h, lo, c)
    st = structures(h, lo, o, c, a)
    got = [s for s in detect(cs, st, a, 119, [100.0] * 120) if s.kind == "breakout"]
    assert got and any("unknown" in r for r in got[0].reasons)


async def test_coinbase_last():
    now = int(time.time() * 1000)
    last = now // H * H

    class CB(Feed):
        async def _json(self, url, params):
            self.urls.append((url, dict(params)))
            if "coinbase" not in url:
                raise RuntimeError("HTTP 403")
            # newest first: [time s, low, high, open, close, volume]; the newest hour is still open
            return [[(last - i * H) // 1000, 99, 104, 100, 102, 3] for i in range(0, 40)]

    f = CB(BusyRest())
    rows = await f.klines("SOLUSDT", "1h", limit=24)
    assert f.last_source == "coinbase" and len(rows) == 24 and rows[-1][0] == last - H
    assert rows[-1][1:8] == [100, 104, 99, 102, 3, 306, UNKNOWN]
    assert f.urls[-1][0].endswith("/products/SOL-USD/candles")
