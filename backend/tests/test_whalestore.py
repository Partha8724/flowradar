"""Big trades survive a restart: they are saved in the database and read back at start-up."""
from __future__ import annotations

import time

from flowradar.tradedb import TradeDB
from flowradar.whalestore import KEEP_MS, WhaleStore

H = 3_600_000


def _ev(t: int, sym: str = "BTCUSDT", usd: int = 500_000) -> dict:
    return {"market": "spot", "symbol": sym, "side": "BUY", "price": 100.0, "qty": usd / 100, "usd": usd, "time": t, "threshold": 250_000}


def test_saved_big_trades_come_back_after_a_restart(tmp_path):
    now = 2_000_000_000_000
    db = TradeDB("", tmp_path / "f.db")
    first = WhaleStore(db)
    assert first.load(now, now) == []
    assert first.since == now  # this database keeps big trades from now on
    for i in range(5):
        first.add(_ev(now + i * 1000, usd=300_000 + i))
    assert first.flush(now / 1000) == 5 and first.pending == []

    # a restart an hour later: a new process, same database
    later = now + H
    again = WhaleStore(TradeDB("", tmp_path / "f.db"))
    back = again.load(later, later)
    assert [w["usd"] for w in back] == [300_000, 300_001, 300_002, 300_003, 300_004]  # oldest first, nothing changed
    assert again.since == now  # the note can still say it covers the time since the first start


def test_only_the_last_day_is_kept(tmp_path):
    now = 2_000_000_000_000
    db = TradeDB("", tmp_path / "f.db")
    s = WhaleStore(db)
    s.load(now, now)
    s.add(_ev(now - KEEP_MS - H, sym="OLDUSDT"))
    s.add(_ev(now - H, sym="NEWUSDT"))
    s.flush(now / 1000)
    assert [w["symbol"] for w in WhaleStore(db).load(now, now)] == ["NEWUSDT"]
    assert len(db.whales_since(0)) == 1  # the old row was deleted, not only hidden


def test_a_missing_database_changes_nothing(tmp_path):
    class Down:
        ok = False

    s = WhaleStore(Down())
    assert s.load(1, 1) == [] and s.since == 1
    s.add(_ev(1))
    assert s.pending == [] and s.flush() == 0


def test_a_failed_save_is_tried_again(tmp_path):
    now = int(time.time() * 1000)
    db = TradeDB("", tmp_path / "f.db")
    s = WhaleStore(db)
    s.load(now, now)
    s.add(_ev(now))
    real = db.whales_add
    db.whales_add = lambda rows: (_ for _ in ()).throw(OSError("connection lost"))  # type: ignore[method-assign]
    assert s.flush() == 0 and len(s.pending) == 1  # kept for the next try
    db.whales_add = real  # type: ignore[method-assign]
    assert s.flush() == 1 and s.pending == []
    assert len(db.whales_since(0)) == 1


def test_two_saves_at_once_store_each_trade_once(tmp_path):
    import threading

    now = int(time.time() * 1000)
    db = TradeDB("", tmp_path / "f.db")
    s = WhaleStore(db)
    s.load(now, now)
    for i in range(3):
        s.add(_ev(now + i))
    real, started = db.whales_add, threading.Event()

    def slow(rows):
        started.set()
        time.sleep(0.2)  # a background save still writing when the shutdown save starts
        return real(rows)

    db.whales_add = slow  # type: ignore[method-assign]
    bg = threading.Thread(target=s.flush)
    bg.start()
    started.wait(2)
    s.flush()  # the save at shutdown
    bg.join()
    assert len(db.whales_since(0)) == 3 and s.pending == []


async def test_server_shows_saved_big_trades_right_after_a_restart(tmp_path):
    import aiohttp

    from test_payments import cfg_on
    from test_qa import _serve

    now = int(time.time() * 1000)
    db = TradeDB("", tmp_path / "flowradar.db")  # the file the server uses: next to bot_data_dir
    s = WhaleStore(db)
    s.load(now - 3 * H, now - 3 * H)
    for i in range(8):
        s.add(_ev(now - 2 * H + i * 60_000, usd=400_000 + i))
    s.flush()
    runner, api = await _serve(cfg_on(), tmp_path)  # a fresh start: nothing has streamed in yet
    try:
        async with aiohttp.ClientSession() as http:
            p = await (await http.get(api + "/api/preview/whales")).json()
            assert [w["usd"] for w in p["items"]] == [400_007, 400_006, 400_005, 400_004, 400_003]
    finally:
        await runner.cleanup()
