"""Top traders (Hyperliquid): leaderboard pick, positions, moves, win rate, worst drop, stops, API gating."""
import asyncio

import aiohttp
from aiohttp import web

from flowradar.config import Settings
from flowradar.server import FR_KEY, build_app

from flowradar import hltraders as hl
from flowradar.hltraders import TraderDesk

A1 = "0x" + "a1" * 20
A2 = "0x" + "b2" * 20
A3 = "0x" + "c3" * 20


def lb_row(addr, account, month_pnl, name=None, vlm="1000000"):
    return {"ethAddress": addr, "accountValue": str(account), "displayName": name, "prize": 0,
            "windowPerformances": [
                ["day", {"pnl": "100", "roi": "0.001", "vlm": "5000"}],
                ["week", {"pnl": "2000", "roi": "0.02", "vlm": "50000"}],
                ["month", {"pnl": str(month_pnl), "roi": "0.25", "vlm": vlm}],
                ["allTime", {"pnl": "9000000", "roi": "1.5", "vlm": "90000000"}],
            ]}


def state(*pos, account="1500000"):
    return {"assetPositions": [{"type": "oneWay", "position": {
        "coin": c, "szi": str(szi), "entryPx": str(entry), "positionValue": str(abs(szi) * mark),
        "unrealizedPnl": "1200.5", "returnOnEquity": "0.12", "liquidationPx": "80000.0",
        "leverage": {"type": "cross", "value": 10}, "marginUsed": "5000"}} for c, szi, entry, mark in pos],
        "marginSummary": {"accountValue": account}, "time": 1}


def test_pick_board_filters_sorts_ranks():
    raw = {"leaderboardRows": [
        lb_row(A1, 300_000, 50_000, "Alpha"), lb_row(A2, 2_000_000, 900_000), lb_row(A3, 100_000, 5_000_000),
        lb_row("0xnotanaddress", 9e9, 9e9), lb_row("0x" + "d4" * 20, 500_000, 1, vlm="0"),
    ]}
    rows = hl.pick_board(raw)
    assert [r["addr"] for r in rows] == [A2, A1]  # A3 too small, bad address skipped, no volume this month skipped
    assert rows[0]["rank"] == 1 and rows[0]["pnl_30d"] == 900_000 and rows[0]["roi_30d"] == 25.0
    assert rows[1]["name"] == "Alpha" and rows[1]["pnl_7d"] == 2000 and rows[1]["pnl_all"] == 9_000_000


def test_positions_and_stops():
    ps = hl.positions(state(("BTC", 0.5, 95000, 97000), ("ETH", -20, 3600, 3500), ("@107", 5, 1, 1), ("xyz:TSLA", 3, 1, 1)))
    assert [p["coin"] for p in ps] == ["ETH", "BTC"]  # biggest first ($70k, $48.5k), spot and other dexes left out
    btc = ps[1]
    assert btc["side"] == "LONG" and btc["size"] == 0.5 and btc["usd"] == 48500 and btc["mark"] == 97000
    assert btc["lev"] == 10 and btc["lev_type"] == "cross" and btc["liq"] == 80000 and btc["roe"] == 12.0
    assert ps[0]["side"] == "SHORT" and ps[0]["size"] == 20
    orders = [
        {"coin": "BTC", "isTrigger": True, "reduceOnly": True, "triggerPx": "93000", "orderType": "Stop Market"},
        {"coin": "BTC", "isTrigger": True, "isPositionTpsl": True, "triggerPx": "105000", "orderType": "Take Profit Market"},
        {"coin": "ETH", "isTrigger": False, "limitPx": "3000", "orderType": "Limit"},
        {"coin": "ETH", "isTrigger": True, "reduceOnly": False, "triggerPx": "3000", "orderType": "Stop Market"},
    ]
    assert hl.stops(orders) == {"BTC": {"stop": 93000.0, "tp": 105000.0}}


def test_diff_kinds():
    got = hl.diff({"BTC": 1, "ETH": -5, "SOL": 10, "DOGE": 100, "XRP": 50}, {"BTC": 1.5, "ETH": 2, "SOL": 10.5, "LINK": 3, "XRP": 20})
    assert ("BTC", "ADD", 1, 1.5) in got
    assert ("ETH", "FLIP", -5, 2) in got
    assert ("DOGE", "CLOSE", 100, 0.0) in got
    assert ("LINK", "OPEN", 0.0, 3) in got
    assert ("XRP", "REDUCE", 50, 20) in got
    assert not [g for g in got if g[0] == "SOL"]  # +5% is noise


def test_record_moves_need_a_first_read():
    d = TraderDesk(client=None)
    d.board = [{"addr": A1, "name": "Alpha", "rank": 1}]
    assert d.record(A1, hl.positions(state(("BTC", 1, 95000, 97000))), 1000) == []
    moves = d.record(A1, hl.positions(state(("BTC", 2, 96000, 98000), ("ETH", -10, 3500, 3500))), 2000)
    kinds = {m["coin"]: m for m in moves}
    assert kinds["BTC"]["kind"] == "ADD" and kinds["BTC"]["usd"] == 98000 and kinds["BTC"]["size_usd"] == 196000
    assert kinds["ETH"]["kind"] == "OPEN" and kinds["ETH"]["side"] == "SHORT" and kinds["ETH"]["entry"] == 3500
    assert kinds["ETH"]["name"] == "Alpha" and kinds["ETH"]["rank"] == 1
    closed = d.record(A1, [], 3000)
    assert {m["kind"] for m in closed} == {"CLOSE"} and {m["side"] for m in closed} == {"LONG", "SHORT"}
    assert [m["time"] for m in d.moves_for([A1], since_ms=2500)] == [3000, 3000]
    assert d.moves_for([A2]) == []


def test_round_trips_win_rate():
    def fill(t, coin, side, sz, start, pnl=0, fee=1):
        return {"time": t, "coin": coin, "side": side, "sz": str(sz), "startPosition": str(start), "px": "100",
                "closedPnl": str(pnl), "fee": str(fee), "dir": ""}
    fills = [  # newest first, as Hyperliquid sends them
        fill(9, "ETH", "A", 1, 0),             # opens a short still open
        fill(8, "SOL", "B", 3, -2, pnl=-50),   # short 2 flips to long 1: closes the short at a loss
        fill(7, "SOL", "A", 2, 0),             # opens the short
        fill(6, "BTC", "A", 1, 1, pnl=300),    # closes the long: win
        fill(5, "BTC", "B", 0.5, 0.5),         # adds
        fill(4, "BTC", "B", 0.5, 0),           # opens
        fill(3, "@107", "B", 1, 0),            # spot: ignored
    ]
    r = hl.round_trips(fills)
    assert r["closed"] == 2 and r["wins"] == 1 and r["win_rate"] == 50.0
    assert r["since"] == 4 and r["fills"] == 6
    assert r["last"][0]["coin"] == "SOL" and r["last"][0]["side"] == "SHORT" and r["last"][0]["pnl"] == -52
    assert r["last"][1]["coin"] == "BTC" and r["last"][1]["pnl"] == 297
    assert hl.round_trips([])["win_rate"] is None


def test_worst_drop_uses_pnl_not_deposits():
    pf = [["day", {}], ["month", {
        "accountValueHistory": [[1, "100000"], [2, "150000"], [3, "120000"], [4, "500000"]],
        "pnlHistory": [[1, "0"], [2, "50000"], [3, "20000"], [4, "30000"]],
    }]]
    assert hl.worst_drop(pf) == {"usd": 30000.0, "pct": 20.0}  # deposit at t=4 is not a gain
    assert hl.worst_drop([["month", {"pnlHistory": [[1, "5"]]}]]) is None
    assert hl.worst_drop("bad") is None


class FakeHL:
    def __init__(self):
        self.calls = []

    async def leaderboard(self):
        return {"leaderboardRows": [lb_row(A1, 3_000_000, 800_000, "Alpha"), lb_row(A2, 1_000_000, 100_000)]}

    async def info(self, body):
        self.calls.append(body["type"])
        t = body["type"]
        if t == "clearinghouseState":
            return state(("BTC", 1, 95000, 97000))
        if t == "frontendOpenOrders":
            return [{"coin": "BTC", "isTrigger": True, "reduceOnly": True, "triggerPx": "90000", "orderType": "Stop Market"}]
        if t == "userFills":
            return [{"time": 2, "coin": "BTC", "side": "A", "sz": "1", "startPosition": "1", "px": "97000", "closedPnl": "500", "fee": "5", "dir": "Close Long"},
                    {"time": 1, "coin": "BTC", "side": "B", "sz": "1", "startPosition": "0", "px": "96000", "closedPnl": "0", "fee": "5", "dir": "Open Long"}]
        if t == "portfolio":
            return [["month", {"accountValueHistory": [[1, "1000000"], [2, "1000000"]], "pnlHistory": [[1, "0"], [2, "-1000"]]}]]
        raise AssertionError(t)


def test_detail_is_cached_and_complete():
    async def go():
        d = TraderDesk(FakeHL())
        await d.refresh_board()
        x = await d.detail(A1.upper().replace("0X", "0x"))
        y = await d.detail(A1)
        return d, x, y
    d, x, y = asyncio.run(go())
    assert x is y and d.client.calls.count("userFills") == 1
    assert x["name"] == "Alpha" and x["rank"] == 1 and x["account"] == 1_500_000
    assert x["positions"][0]["stop"] == 90000.0 and x["positions"][0]["coin"] == "BTC"
    assert x["trades"]["closed"] == 1 and x["trades"]["win_rate"] == 100.0
    assert x["worst_drop_30d"] == {"usd": 1000.0, "pct": 0.1}
    assert x["fills"][0]["dir"] == "Close Long" and x["results"]["pnl_30d"] == 800_000


def test_follow_is_capped_and_expires(monkeypatch):
    d = TraderDesk(client=None)
    d.board = [{"addr": A1, "rank": 1}]
    d.follow([A2, "nope", A1])
    assert d.watched() == [A1, A2]
    monkeypatch.setattr(hl.time, "time", lambda: 10 ** 10)
    assert d.watched() == [A1]


async def test_api_gating(tmp_path, monkeypatch):
    monkeypatch.setenv("PAYMENTS_ENABLED", "1")
    monkeypatch.setenv("LICENSE_SECRET", "test-secret-for-top-traders")
    c = Settings()
    c.enable_spot = c.enable_futures = False
    c.web_dist = str(tmp_path)
    c.bot_data_dir = str(tmp_path / "bot")
    app = build_app(c)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    api = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
    try:
        fr = app[FR_KEY]
        fr.traders = TraderDesk(FakeHL())
        await fr.traders.refresh_board()
        fr.traders.board += [{**fr.traders.board[1], "addr": "0x" + f"{i:040x}", "rank": i} for i in range(3, 9)]
        rank8 = fr.traders.board[-1]["addr"]
        async with aiohttp.ClientSession() as s:
            j = await (await s.get(api + "/api/traders")).json()
            assert j["enabled"] and len(j["rows"]) == 8 and j["free_ranks"] == 5 and j["follow_limit"] == 1 and not j["all_open"]
            assert j["read_at"] == 0  # nothing read yet
            r = await s.get(api + f"/api/traders/{A1}")
            assert r.status == 200 and (await r.json())["positions"][0]["coin"] == "BTC"
            assert (await s.get(api + f"/api/traders/{rank8}")).status == 402
            assert (await s.get(api + "/api/traders/0x123")).status == 400
            j = await (await s.get(api + f"/api/traders/moves?addrs={A1},{A2},{rank8}&since=0")).json()
        assert j["watching"] == [A1] and j["limit"] == 1  # free: one trader, and only one whose card is open
        assert A1 in fr.traders.followed
    finally:
        await runner.cleanup()


class BusyHL(FakeHL):
    """Answers the first `ok` position reads, then says "too many requests"."""

    def __init__(self, ok):
        super().__init__()
        self.ok = ok
        self.tries = 0
        self.asked = []

    async def info(self, body):
        if body["type"] == "clearinghouseState":
            self.tries += 1
            self.asked.append(body["user"])
            if self.ok <= 0:
                raise hl.HLBusy("Hyperliquid is busy (too many requests); trying again shortly")
            self.ok -= 1
        return await super().info(body)


def test_reads_are_spaced_and_stop_at_too_many_requests():
    async def go():
        d = TraderDesk(BusyHL(ok=1))
        d.board = [{"addr": a, "rank": i} for i, a in enumerate((A1, A2, A3), 1)]
        try:
            await d.check_all(gap=0)
        except hl.HLBusy:
            return d, True
        return d, False
    d, stopped = asyncio.run(go())
    assert stopped and d.client.tries == 2  # no third read after the refusal
    assert d.read_at > 0 and not d.stale()  # the first read still counts: its positions stay on the page
    assert [d.busy_wait() for _ in range(5)] == [60, 120, 300, 600, 600]


def test_a_round_stopped_by_too_many_requests_resumes_where_it_stopped(monkeypatch):
    async def go():
        d = TraderDesk(BusyHL(ok=1))
        d.board = [{"addr": a, "rank": i} for i, a in enumerate((A1, A2, A3), 1)]
        for _ in range(3):
            d.client.ok = 1
            try:
                await d.check_all(gap=0)
            except hl.HLBusy:
                pass
        return d
    d = asyncio.run(go())
    # each round reads one account, then is refused; the next round starts at the refused one
    assert d.client.asked == [A1, A2, A2, A3, A3, A1]
    assert set(d.pos) == {A1, A2, A3}  # every account got read


def test_read_at_is_the_oldest_read_so_unread_accounts_age_it(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(hl.time, "time", lambda: clock[0])

    async def go():
        d = TraderDesk(BusyHL(ok=2))
        d.board = [{"addr": A1, "rank": 1}, {"addr": A2, "rank": 2}]
        await d.check_all(gap=0)  # both read at t=1000
        clock[0] = 1000.0 + hl.STALE_SEC + 5
        d.client.ok = 1
        try:
            await d.check_all(gap=0)  # A1 read again, A2 refused
        except hl.HLBusy:
            pass
        return d
    d = asyncio.run(go())
    assert d.read_at == 1000 * 1000 and d.stale()  # A2's positions are old, so the page says so


def test_an_error_shows_only_once_nothing_could_be_read_for_a_while():
    class Bad(FakeHL):
        def __init__(self, bad):
            super().__init__()
            self.bad = bad

        async def info(self, body):
            if body.get("user") in self.bad:
                raise hl.HLError("Hyperliquid answered HTTP 500")
            return await super().info(body)

    async def go():
        d = TraderDesk(Bad({A2}))
        d.board = [{"addr": A1, "rank": 1}, {"addr": A2, "rank": 2}]
        await d.check_all(gap=0)
        one_bad = d.error
        d.client.bad = {A1, A2}
        await d.check_all(gap=0)
        recent = d.error  # positions read moments ago are still current enough
        d.read_at = 0
        await d.check_all(gap=0)
        return one_bad, recent, d.error
    one_bad, recent, old = asyncio.run(go())
    assert one_bad == "" and recent == "" and old == "Hyperliquid answered HTTP 500"


def test_traders_api_says_when_positions_were_read(monkeypatch):
    d = TraderDesk(FakeHL())
    asyncio.run(d.check_all(gap=0))
    assert d.read_at == 0  # no board yet: nothing to read
    d.board = [{"addr": A1, "rank": 1}]
    asyncio.run(d.check_all(gap=0))
    assert d.read_at > 0 and not d.stale()
    monkeypatch.setattr(hl.time, "time", lambda: d.read_at / 1000 + hl.STALE_SEC + 1)
    assert d.stale()
