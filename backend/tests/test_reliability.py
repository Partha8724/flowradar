"""Step 1 reliability fixes: no doubled trades, live Signals prices, readable small prices, owner alerts."""
from __future__ import annotations

import logging
import time

from flowradar.engine import SymbolFlow
from flowradar.monitor import ErrorCounter, Monitor
from flowradar.signals import D, SignalEngine
from flowradar.util import fmt_price


# ---------------- doubled trades ----------------
def test_same_exchange_trade_twice_is_counted_once():
    f = SymbolFlow("spot", "BTCUSDT")
    t = 1_700_000_000_000
    f.add_trade(t, 100.0, 1.0, True, 1e9, trade_id=501)
    f.add_trade(t, 100.0, 1.0, True, 1e9, trade_id=501)  # the same trade from a second, overlapping stream
    f.add_trade(t + 5, 101.0, 2.0, False, 1e9, trade_id=502)
    assert len(f.recent_trades) == 2
    assert f.cvd == 100.0 - 202.0
    assert [x[5] for x in f.recent_trades] == [501, 502]


def test_trades_after_uses_trade_ids_and_still_reads_an_old_time_cursor():
    f = SymbolFlow("spot", "BTCUSDT")
    t = 1_700_000_000_000
    for i in range(5):
        f.add_trade(t + i, 100.0 + i, 1.0, True, 1e9, trade_id=10 + i)
    assert [x[5] for x in f.trades_after(12)] == [13, 14]
    assert [x[5] for x in f.trades_after(t + 2)] == [13, 14]  # a millisecond time from an older page
    # two trades in the same millisecond both arrive, which a time cursor used to drop
    f.add_trade(t + 4, 105.0, 1.0, True, 1e9, trade_id=15)
    assert [x[5] for x in f.trades_after(14)] == [15]


def test_trades_without_an_id_get_ids_above_the_real_ones():
    f = SymbolFlow("spot", "BTCUSDT")
    f.add_trade(1, 100.0, 1.0, True, 1e9, trade_id=3_000_000_000)
    f.add_trade(2, 100.0, 1.0, True, 1e9)
    f.add_trade(3, 100.0, 1.0, True, 1e9)
    ids = [x[5] for x in f.recent_trades]
    assert ids[1] > ids[0] and ids[2] > ids[1]
    assert len(f.trades_after(ids[0])) == 2


def test_old_trade_ids_are_forgotten_so_memory_stays_small():
    f = SymbolFlow("spot", "BTCUSDT")
    for i in range(5000):
        f.seen_trade(i)
    assert len(f._seen_set) == 1500
    assert not f.seen_trade(0)  # long gone, counted as new


# ---------------- prices people can read ----------------
def test_fmt_price_has_no_scientific_notation():
    assert fmt_price(3.84915e-06) == "0.00000385"
    assert fmt_price(46150.5) == "46,150.50"
    assert fmt_price(0.4321) == "0.43210"
    assert fmt_price(2.5) == "2.5000"
    assert "e" not in fmt_price(1.2e-9)
    assert fmt_price(0) == "0"


# ---------------- Signals prices ----------------
def daily(n=60, close=100.0):
    today = int(time.time() * 1000) // D
    return [[(today - n + i) * D, close, close * 1.01, close * 0.99, close, 1e6, -1] for i in range(n)]


class Flow:
    def __init__(self, last, open_24h):
        self.last_price, self.open_24h = last, open_24h
        self.recent_trades = [(1, last, 1.0, True, last, 1)]


def test_movers_show_the_live_price_not_yesterdays_close():
    flows = {"BTCUSDT": Flow(46150.0, 44000.0)}
    eng = SignalEngine(None, lambda: {}, flow_fn=flows.get)
    eng.d1["BTCUSDT"] = daily(close=44040.0)
    eng.d1["INITUSDT"] = daily(close=0.5)
    rows = {r["symbol"]: r for r in eng.movers()["rows"]}
    btc = rows["BTCUSDT"]
    assert btc["price"] == 46150.0 and btc["price_live"] is True
    assert abs(btc["chg_1d"] - (46150 / 44000 - 1)) < 1e-4
    init = rows["INITUSDT"]  # no live price: says so, the page marks it with *
    assert init["price"] == 0.5 and init["price_live"] is False


def test_movers_use_a_fresh_ticker_and_ignore_an_old_one():
    eng = SignalEngine(None, lambda: {})
    eng.d1["INITUSDT"] = daily(close=0.5)
    eng.tickers["INITUSDT"] = (0.62, 0.55, time.time())
    r = eng.movers()["rows"][0]
    assert r["price"] == 0.62 and r["price_live"]
    eng.tickers["INITUSDT"] = (0.62, 0.55, time.time() - 600)
    assert eng.movers()["rows"][0]["price_live"] is False


async def test_daily_candles_are_fetched_again_until_yesterday_is_there():
    eng = SignalEngine(None, lambda: {})
    calls = []
    lagging = daily(close=1.0)[:-1]  # the source hasn't added yesterday yet

    async def klines(sym, interval, limit):
        calls.append(sym)
        return lagging

    eng._klines = klines  # type: ignore[method-assign]
    await eng.refresh_daily("BTCUSDT")
    await eng.refresh_daily("BTCUSDT")  # too soon: waits 10 minutes
    assert len(calls) == 1
    eng.d1_tried["BTCUSDT"] -= 601
    await eng.refresh_daily("BTCUSDT")
    assert len(calls) == 2


# ---------------- owner alerts ----------------
def make_monitor(markets, sent, started=0.0):
    return Monitor(markets=lambda: markets, universe_error=lambda: None, signals_error=lambda: "", notify=sent.append, started=started)


def test_stopped_market_data_alerts_once_then_says_fixed():
    now = 10_000.0
    m = {"spot": {"symbols": 30, "last_message_at": now - 300}}
    sent: list[str] = []
    mon = make_monitor(m, sent)
    mon.check(now)
    assert sent == []  # one bad check could be a blip
    mon.check(now + 30)
    assert len(sent) == 1 and "spot" in sent[0]
    assert mon.status()["ok"] is False
    mon.check(now + 60)
    assert len(sent) == 1  # not sent again while it lasts
    m["spot"]["last_message_at"] = now + 85
    mon.check(now + 90)
    assert sent[-1].startswith("FlowRadar fixed")
    assert mon.status()["ok"] is True


def test_no_alert_while_the_server_is_still_starting():
    sent: list[str] = []
    mon = make_monitor({"spot": {"symbols": 30, "last_message_at": 0}}, sent, started=1000.0)
    mon.check(1060)
    mon.check(1090)
    assert sent == []


def test_server_errors_alert_but_do_not_fail_the_uptime_check():
    sent: list[str] = []
    now = 10_000.0
    mon = make_monitor({"spot": {"symbols": 30, "last_message_at": now}}, sent)
    for i in range(6):
        mon.errors.events.append((now - i, "flowradar.server"))
    mon.check(now)
    mon.check(now + 1)
    assert any("server errors" in s for s in sent)
    assert mon.status()["ok"] is True and "errors" in mon.status()["problems"]


def test_browser_errors_need_several_visitors():
    sent: list[str] = []
    now = 10_000.0
    mon = make_monitor({}, sent)
    for i in range(30):
        mon.browser_error("1.1.1.1", now)
    mon.check(now)
    mon.check(now + 1)
    assert sent == []  # one visitor's broken browser isn't an outage
    for i in range(30):
        mon.browser_error(f"2.2.2.{i % 3}", now)
    mon.check(now + 2)
    mon.check(now + 3)
    assert any("browsers" in s for s in sent)


def test_error_counter_skips_its_own_alert_failures():
    c = ErrorCounter()
    c.emit(logging.LogRecord("flowradar.server", logging.ERROR, "", 0, "x", None, None))
    c.emit(logging.LogRecord("flowradar.monitor", logging.ERROR, "", 0, "x", None, None))
    assert len(c.events) == 1


def test_a_broken_alert_channel_never_breaks_the_check():
    def boom(_):
        raise RuntimeError("telegram down")

    now = 10_000.0
    mon = Monitor(markets=lambda: {"spot": {"symbols": 1, "last_message_at": 1}}, universe_error=lambda: None,
                  signals_error=lambda: "", notify=boom, started=0)
    mon.check(now)
    assert len(mon.check(now + 30)) == 1


def test_finished_seconds_are_packed_and_read_the_same():
    """A finished second is packed into one block of numbers (memory on a 512 MB server) and still reads like a Bucket."""
    import time as _t
    from flowradar.engine import FrozenBucket
    f = SymbolFlow("spot", "BTCUSDT")
    t0 = int(_t.time()) // 60 * 60 - 120  # two seconds inside one minute
    f.add_trade(t0 * 1000, 100.0, 2.0, True, 1e9, trade_id=1)
    f.add_trade(t0 * 1000 + 5, 101.0, 1.0, False, 1e9, trade_id=2)
    f.add_trade((t0 + 1) * 1000, 102.0, 1.0, True, 1e9, trade_id=3)
    old = f.history[0]
    assert isinstance(old, FrozenBucket) and f.history[-1] is f.current
    assert old.sec == t0 and isinstance(old.sec, int) and old.trades == 2
    assert old.buy_q == 200.0 and old.sell_q == 101.0 and old.high == 101.0 and old.low == 100.0 and old.close == 101.0
    assert f.windows["1m"].buckets[0] is old  # the windows point at the packed second too
    assert f.windows["1m"].tot["buy_q"] == 302.0
    assert f.candles(60)[-1][5] == 403  # candles still built from the packed seconds
