"""A lively FAKE Binance (random-walk prices, order books, trades) + FlowRadar on top of it, for browser tests.
Run: python tools/fake_market.py   -> FlowRadar on http://127.0.0.1:8090 with fake data (no internet needed)."""
import asyncio, random, sys, time, math
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))
import aiohttp
from aiohttp import web
from flowradar.config import Settings
from flowradar.server import build_app
from flowradar.util import dumps, loads

P = {"BTCUSDT": 97250.0, "ETHUSDT": 3610.0, "SOLUSDT": 218.4, "XRPUSDT": 2.41, "BNBUSDT": 712.0, "DOGEUSDT": 0.392,
     "ADAUSDT": 1.04, "AVAXUSDT": 46.2, "LINKUSDT": 24.8, "DOTUSDT": 8.9, "TRXUSDT": 0.27, "PAXGUSDT": 2650.0,
     "SUIUSDT": 4.6, "LTCUSDT": 118.0, "NEARUSDT": 6.8, "PEPEUSDT": 0.0000213}
VOL = {s: v for s, v in zip(P, [9e9, 5e9, 2.5e9, 2e9, 1.2e9, 1e9, 7e8, 5e8, 4e8, 3e8, 3e8, 1e8, 6e8, 3e8, 2e8, 9e8])}
OPEN = dict(P)
def tick(s):
    p = P[s]
    return 10 ** math.floor(math.log10(p) - 4)
def fmt(x, s):
    t = tick(s); d = max(0, -int(math.floor(math.log10(t))))
    return f"{round(x / t) * t:.{d}f}"
def info(fut=False):
    return {"symbols": [{"symbol": s, "baseAsset": s[:-4], "quoteAsset": "USDT", "status": "TRADING", "contractType": "PERPETUAL",
            "filters": [{"filterType": "PRICE_FILTER", "tickSize": f"{tick(s):.10f}"}, {"filterType": "LOT_SIZE", "stepSize": "0.001", "minQty": "0.001"}]} for s in P]}
def tickers(fut=False):
    return [{"symbol": s, "quoteVolume": str(VOL[s]), "lastPrice": fmt(P[s], s), "priceChangePercent": f"{(P[s]/OPEN[s]-1)*100:.2f}"} for s in P]
def book(s):
    p = P[s]; t = tick(s) * 10
    bids = [[fmt(p - t * (i + 1), s), f"{random.expovariate(1) * (40 if i % 9 == 0 else 3) * 1000 / p * 50:.3f}"] for i in range(400)]
    asks = [[fmt(p + t * (i + 1), s), f"{random.expovariate(1) * (40 if i % 11 == 0 else 3) * 1000 / p * 50:.3f}"] for i in range(400)]
    return bids, asks

async def fake():
    async def j(d): return web.json_response(d)
    async def depth(r):
        s = r.query["symbol"]; b, a = book(s); return web.json_response({"lastUpdateId": 1000, "bids": b, "asks": a})
    async def klines(r):
        s = r.query["symbol"]; n = int(r.query.get("limit", "500")); iv = r.query.get("interval", "1m")
        sec = {"1m": 60, "5m": 300, "15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}.get(iv, 60)
        end = int(r.query["endTime"]) // 1000 if "endTime" in r.query else int(time.time())  # bar replay asks for past candles
        now = min(end, int(time.time())) // sec * sec; out = []
        rnd = random.Random(hash(s + iv)); steps = [rnd.gauss(0.00006, 0.0025 * math.sqrt(sec / 60) ** 0.5) for _ in range(n)]
        p = P[s] / math.prod(1 + x for x in steps)
        for i in range(n):
            o = p; p *= 1 + steps[i]; h = max(o, p) * (1 + abs(rnd.gauss(0, 0.001))); l = min(o, p) * (1 - abs(rnd.gauss(0, 0.001)))
            v = rnd.uniform(50, 400) * 1e5 / P[s]; bv = v * rnd.uniform(0.35, 0.65)
            out.append([(now - (n - 1 - i) * sec) * 1000, fmt(o, s), fmt(h, s), fmt(l, s), fmt(p, s), f"{v:.3f}", 0, f"{v*p:.2f}", 100, f"{bv:.3f}", f"{bv*p:.2f}", "0"])
        return web.json_response(out)
    async def ws(r):
        w = web.WebSocketResponse(); await w.prepare(r)
        streams = set((r.query.get("streams") or "").split("/")) - {""}
        async def pump():
            uid = 1001; seq = {}
            while not w.closed:
                for s in list(streams):
                    sym = s.split("@")[0].upper()
                    if sym not in P and s != "!miniTicker@arr": continue
                    if s.endswith("@aggTrade"):
                        P[sym] *= 1 + random.gauss(0, 0.0002)
                        usd = random.expovariate(1 / 4000) * (60 if random.random() < 0.01 else 1)
                        await w.send_str(dumps({"stream": s, "data": {"e": "aggTrade", "s": sym, "p": fmt(P[sym], sym), "q": f"{usd / P[sym]:.5f}", "T": int(time.time() * 1000), "m": random.random() < 0.48}}))
                    elif "@depth20" in s:
                        b, a = book(sym); await w.send_str(dumps({"stream": s, "data": {"lastUpdateId": uid, "bids": b[:20], "asks": a[:20]}}))
                    elif "@depth@" in s:
                        q = seq.get(s, 1000); seq[s] = q + 2; b, a = book(sym)
                        await w.send_str(dumps({"stream": s, "data": {"e": "depthUpdate", "E": 1, "s": sym, "U": q + 1, "u": q + 2, "pu": q, "b": b[:30], "a": a[:30]}}))
                    elif "@kline" in s:
                        pass
                    elif s == "!miniTicker@arr":
                        await w.send_str(dumps({"stream": s, "data": [{"s": x, "c": fmt(P[x], x), "o": fmt(OPEN[x], x), "q": str(VOL[x])} for x in P]}))
                await asyncio.sleep(0.12)
        async def ctl():
            async for m in w:
                if m.type == aiohttp.WSMsgType.TEXT:
                    d = loads(m.data); await w.send_str(dumps({"result": None, "id": d.get("id")}))
                    if d.get("method") == "SUBSCRIBE": streams.update(d["params"])
        await asyncio.gather(pump(), ctl()); return w
    app = web.Application()
    for pre in ("/api/v3", "/fapi/v1"):
        app.router.add_get(pre + "/exchangeInfo", lambda r: j(info()))
        app.router.add_get(pre + "/ticker/24hr", lambda r: j(tickers()))
        app.router.add_get(pre + "/depth", depth)
        app.router.add_get(pre + "/klines", klines)
    OI: dict = {}
    async def oi(r):  # FAKE open interest (random walk), so longs and shorts have something to show locally
        s = r.query["symbol"]
        OI[s] = OI.get(s, 50_000_000 / MID.get(s.removesuffix("USDT"), 100)) * (1 + random.gauss(0, 0.002))
        return web.json_response({"symbol": s, "openInterest": str(OI[s]), "time": int(time.time() * 1000)})
    app.router.add_get("/fapi/v1/openInterest", oi)
    async def ratio(r):  # FAKE top-trader / all-trader long share (random walk), Binance's shape, 5-minute points
        s = r.query["symbol"]; n = int(r.query.get("limit", "30")); now = int(time.time() * 1000) // 300_000 * 300_000
        rnd = random.Random(hash((s, r.path))); v = rnd.uniform(0.42, 0.62); out = []
        for i in range(n):
            v = min(0.8, max(0.2, v + rnd.gauss(0, 0.004)))
            out.append({"symbol": s, "longAccount": f"{v:.4f}", "shortAccount": f"{1 - v:.4f}", "longShortRatio": f"{v / (1 - v):.4f}", "timestamp": now - (n - 1 - i) * 300_000})
        return web.json_response(out)
    for path in ("/futures/data/topLongShortPositionRatio", "/futures/data/topLongShortAccountRatio", "/futures/data/globalLongShortAccountRatio"):
        app.router.add_get(path, ratio)
    # FAKE Hyperliquid: leaderboard + accounts whose positions change at random (shape of Hyperliquid's answers)
    HL = {f"0x{i:040x}": {} for i in range(1, 41)}
    def hl_tick():
        for a, ps in HL.items():
            if random.random() < 0.15:
                coin = random.choice(["BTC", "ETH", "SOL", "XRP", "kPEPE", "DOGE"])
                ps[coin] = 0 if coin in ps and random.random() < 0.4 else ps.get(coin, 0) + random.choice([-1, 1]) * random.uniform(0.5, 3)
                if not ps[coin]: del ps[coin]
    async def hl_board(r):
        rows = []
        for i, a in enumerate(HL):
            m = 2_000_000 / (i + 1); rnd = random.Random(i)
            rows.append({"ethAddress": a, "accountValue": str(rnd.uniform(3e5, 2e7)), "displayName": f"Fake trader {i + 1}" if i % 3 == 0 else None, "prize": 0,
                         "windowPerformances": [["day", {"pnl": str(m / 30), "roi": "0.004", "vlm": "1e6"}], ["week", {"pnl": str(m / 4), "roi": "0.03", "vlm": "5e6"}],
                                                ["month", {"pnl": str(m), "roi": str(0.1 + rnd.random()), "vlm": "2e7"}], ["allTime", {"pnl": str(m * 6), "roi": "2.1", "vlm": "9e8"}]]})
        return web.json_response({"leaderboardRows": rows})
    MID = {"BTC": 97000.0, "ETH": 3500.0, "SOL": 210.0, "XRP": 2.4, "kPEPE": 0.02, "DOGE": 0.4}
    async def hl_info(r):
        d = await r.json(); t = d["type"]; a = d.get("user", ""); ps = HL.get(a, {})
        if t == "clearinghouseState":
            hl_tick()
            return web.json_response({"assetPositions": [{"type": "oneWay", "position": {"coin": c, "szi": str(sz * 10 / MID[c] * 1000 if c != "BTC" else sz), "entryPx": str(MID[c] * 0.99),
                "positionValue": str(abs(sz * 10 / MID[c] * 1000 if c != "BTC" else sz) * MID[c]), "unrealizedPnl": "1234.5", "returnOnEquity": "0.08", "liquidationPx": str(MID[c] * (0.8 if sz > 0 else 1.2)),
                "leverage": {"type": "cross", "value": 10}, "marginUsed": "1000"}} for c, sz in ps.items()], "marginSummary": {"accountValue": "2500000"}, "time": 1})
        if t == "frontendOpenOrders":
            return web.json_response([{"coin": c, "isTrigger": True, "reduceOnly": True, "triggerPx": str(MID[c] * (0.95 if sz > 0 else 1.05)), "orderType": "Stop Market"} for c, sz in ps.items()])
        if t == "userFills":
            now = int(time.time() * 1000); out = []
            for k in range(40):
                c = ["BTC", "ETH", "SOL"][k % 3]; closing = k % 2 == 0
                out.append({"coin": c, "px": str(MID[c]), "sz": "1", "side": "A" if closing else "B", "time": now - k * 3_600_000, "startPosition": "1" if closing else "0",
                            "dir": "Close Long" if closing else "Open Long", "closedPnl": str(random.choice([1, -1]) * 500) if closing else "0", "fee": "2"})
            return web.json_response(out)
        if t == "portfolio":
            now = int(time.time() * 1000)
            return web.json_response([["month", {"accountValueHistory": [[now - i * 86_400_000, str(2e6 + i * 1e4)] for i in range(30, -1, -1)],
                                                 "pnlHistory": [[now - i * 86_400_000, str(math.sin(i / 4) * 1e5 + (30 - i) * 2e4)] for i in range(30, -1, -1)]}]])
        return web.json_response({})
    app.router.add_get("/hl/leaderboard", hl_board)
    app.router.add_post("/hl/info", hl_info)
    for p in ("/stream", "/public/stream", "/market/stream"):
        app.router.add_get(p, ws)
    rn = web.AppRunner(app); await rn.setup(); await web.TCPSite(rn, "127.0.0.1", 9911).start()

async def main():
    await fake()
    b, wsb = "http://127.0.0.1:9911", "ws://127.0.0.1:9911"
    cfg = Settings()
    cfg.spot_rest = cfg.futures_rest = b; cfg.spot_ws = wsb
    cfg.futures_ws_public = wsb + "/public"; cfg.futures_ws_market = wsb + "/market"
    cfg.web_dist = str(__import__("pathlib").Path(__file__).resolve().parents[2] / "web" / "dist"); cfg.whale_min_usd = 50_000; cfg.whale_max_usd = 100_000
    cfg.focus_spot = ["BTCUSDT"]; cfg.big_traders_enabled = True; cfg.top_traders_enabled = True; cfg.hl_info_url = b + "/hl/info"; cfg.hl_board_url = b + "/hl/leaderboard"; cfg.app_password = "owner-password-123"; cfg.public_view = True; cfg.payments_enabled = True; cfg.license_secret = "x"*32; cfg.usdt_trc20_address = "TRQhbd2HEz1JBSDq8Lj7h62EvdNoZTwhzn"; cfg.bot_data_dir = __import__("tempfile").mkdtemp(prefix="fr-fake-") + "/bot"
    for k in ("trading_enabled",):
        if hasattr(cfg, k): setattr(cfg, k, False)
    app = build_app(cfg); rn = web.AppRunner(app); await rn.setup(); await web.TCPSite(rn, "127.0.0.1", 8090).start()
    print("ready", flush=True)
    await asyncio.Event().wait()
asyncio.run(main())
