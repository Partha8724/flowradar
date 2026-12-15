import asyncio
import random
import time

from flowradar.bot import NF, Bot, OnlineModel, build_features
from flowradar.ml import MLP, Calibration, Head, Hedge, PageHinkley
from flowradar.config import Settings
from flowradar.engine import SymbolFlow
from flowradar.universe import SymbolInfo


def test_model_learns_a_pattern():
    random.seed(1)
    m = OnlineModel()
    right = []
    for i in range(4000):
        x = [random.gauss(0, 1) for _ in range(NF)]
        y = 1 if x[5] + 0.5 * x[1] + random.gauss(0, 0.5) > 0 else 0  # flow60 + near book imbalance decide
        m.observe(x)
        if i > 3000:
            right.append((m.predict(x) >= 0.5) == bool(y))
        m.learn(x, y)
    assert sum(right) / len(right) > 0.8
    assert m.w[5] > m.w[0] and m.w[5] > 0.3  # it found the feature that matters
    m2 = OnlineModel.from_dict(m.to_dict())
    assert abs(m2.predict(x) - m.predict(x)) < 1e-12


def _flow(price: float) -> SymbolFlow:
    f = SymbolFlow("futures", "BTCUSDT", quote_volume_24h=2e9)
    f.book = {"imbalance": 0.3, "spread_pct": 0.001, "bid_wall": {"usd": 5e6}, "ask_wall": {"usd": 1e6}}
    now = int(time.time())
    for k in range(300, 0, -1):
        f.add_trade((now - k) * 1000, price, 0.5, k % 3 != 0, 1e12)
    return f


def test_features():
    f = _flow(100_000.0)
    x = build_features(f, ([[99_990, 5.0], [99_900, 1.0]], [[100_010, 1.0], [100_500, 1.0]]), None)
    assert x is not None and len(x) == NF
    assert x[1] > 0.5  # many more buy orders near the price
    assert x[5] > 0    # more market buying in the last minute


async def test_bot_trades_on_demo_and_learns_from_a_loss(tmp_path):
    cfg = Settings()
    cfg.bot_data_dir = str(tmp_path)
    cfg.bot_api_key, cfg.bot_api_secret = "k", "s"
    cfg.bot_min_samples = 0
    cfg.bot_fee_bps = 0
    f = _flow(100_000.0)
    flows = {"BTCUSDT": f}
    info = {"BTCUSDT": SymbolInfo("BTCUSDT", "BTC", "USDT", "futures", 0.1, 2e9, step_size=0.001, min_qty=0.001, market_step=0.001)}
    bot = Bot(cfg, None, "futures", lambda: flows, lambda s: None, lambda s: None, lambda s: None,
              lambda m: info, lambda m, s: f.last_price)
    r = bot.owner
    assert "demo" in r.trader.accounts["futures"].base  # never the live API
    sent = []

    async def fake_place(req):
        sent.append(req)
        return {"order": {"avgPrice": str(f.last_price)}, "sent": {"quantity": "0.001"}}

    async def fake_lev(sym, lev):
        return {"ok": True}

    r.trader.place = fake_place
    r.trader.set_leverage = fake_lev
    # pretend the brain is ready and sure a LONG wins (60bps target, 30bps stop)
    bot.brain.ready = lambda: (True, "")
    bot.brain.decide = lambda sym, min_p: ("LONG", 0.75, 20.0, 60.0, 30.0)
    cfg.bot_entry = "market"
    r.settings.symbols = ["BTCUSDT"]
    r.start()
    await bot.step()
    assert "BTCUSDT" in r.open and sent[0]["side"] == "BUY" and r.open["BTCUSDT"].side == "LONG"
    # price falls 0.5% -> stop loss -> closed, counted as a mistake and learned
    f.last_price = 99_500.0
    learned_before = bot.brain.heads["long"].learned
    await bot.step()
    assert "BTCUSDT" not in r.open
    assert sent[-1]["side"] == "SELL" and sent[-1]["reduce_only"] is True
    t = r.trades[-1]
    assert t["reason"] == "Stop loss" and not t["win"] and t["pnl"] < 0 and t["lesson"].startswith("Mistake")
    assert bot.brain.heads["long"].learned > learned_before and bot.brain.learned_trades == 1
    st = r.view()
    assert st["stats"]["trades"] == 1 and st["mode"] == "demo"
    # a second account trades with its own key and history, sharing the brain
    r2 = bot.add_runner("visitor1", "k2", "s2")
    assert r2.trader.accounts["futures"].key == "k2" and not r2.trades
    # state survives a restart
    bot.save()
    bot2 = Bot(cfg, None, "futures", lambda: flows, lambda s: None, lambda s: None, lambda s: None,
               lambda m: info, lambda m, s: f.last_price)
    assert len(bot2.owner.trades) == 1 and bot2.brain.heads["long"].learned == bot.brain.heads["long"].learned
    await asyncio.sleep(0)


def test_arena_paper_trades_rank_and_learn(tmp_path):
    from flowradar.arena import Arena, WhaleFollow
    from flowradar.bot import Brain
    cfg = Settings()
    f = _flow(100_000.0)
    now = int(time.time())
    for i in range(3):  # whales buying hard in the last minute
        f.add_trade((now - 5 + i) * 1000, 100_000.0, 3.0, True, 100_000)
    flows = {"BTCUSDT": f}
    brain = Brain(cfg, tmp_path / "brain.json")
    brain.features["BTCUSDT"] = [0.0] * NF
    ar = Arena(tmp_path / "arena.json", brain, lambda: flows, lambda s: None, lambda f: 100_000.0, lambda f: 500_000.0)
    assert WhaleFollow().signal({"flow": f, "now": now, "whale_thr": 100_000.0}).side == "LONG"
    taken = ar.step(now, ["BTCUSDT"])
    assert any(p.strategy == "whale" and p.side == "LONG" and p.taken for p in taken)
    f.last_price = 100_600.0  # +60 bps -> take profit
    ar.step(now + 5, ["BTCUSDT"])
    b = {r["key"]: r for r in ar.board()}
    assert b["whale"]["trades"] == 1 and b["whale"]["win_rate"] == 1.0 and b["whale"]["pnl_bps"] > 0
    assert b["whale"]["rank"] == 1 and b["whale"]["learned_from"] == 1
    ar.save()
    ar2 = Arena(tmp_path / "arena.json", brain, lambda: flows, lambda s: None, lambda f: 1.0, lambda f: 1.0)
    assert ar2.stats["whale"].trades == 1


def test_neural_team_learns_nonlinear_and_checks_itself():
    random.seed(3)
    h = Head(4, seed=5)
    right = []
    for i in range(6000):
        x = [random.uniform(-1, 1) for _ in range(4)]
        y = 1 if x[0] * x[1] > 0 else 0  # XOR-like: a straight line can't learn this, a neural net can
        h.scaler.observe(x)
        if i > 5000:
            right.append((h.predict(x) >= 0.5) == bool(y))
        h.learn(x, y, i)
    assert sum(right) / len(right) > 0.8
    w = dict(zip(h.hedge.names, h.hedge.weights()))
    assert w["Neural network"] > w["Linear model"]  # the team trusts the model that predicts better
    assert h.calib.view()["brier"] < 0.25


def test_drift_detector_and_calibration():
    ph = PageHinkley(warmup=50, threshold=5)
    fired = [ph.update(0.3, i) for i in range(300)]
    assert not any(fired)
    assert any(ph.update(2.0, 300 + i) for i in range(50))  # errors jump -> market changed
    c = Calibration()
    for _ in range(100):
        c.add(0.75, 1)
    assert c.view()["buckets"][7]["actual"] == 1.0


async def test_maker_entry_waits_for_fill(tmp_path):
    cfg = Settings()
    cfg.bot_data_dir = str(tmp_path)
    cfg.bot_api_key, cfg.bot_api_secret = "k", "s"
    cfg.bot_entry = "maker"
    f = _flow(100_000.0)
    f.book = {**f.book, "bid": 99_999.0, "ask": 100_001.0}
    flows = {"BTCUSDT": f}
    info = {"BTCUSDT": SymbolInfo("BTCUSDT", "BTC", "USDT", "futures", 0.1, 2e9, step_size=0.001, min_qty=0.001, market_step=0.001)}
    bot = Bot(cfg, None, "futures", lambda: flows, lambda s: None, lambda s: None, lambda s: None, lambda m: info, lambda m, s: f.last_price)
    r = bot.owner
    sent, status = [], {"s": "NEW"}

    async def place(req):
        sent.append(req)
        return {"order": {"orderId": 9, "status": "NEW"}, "sent": {}}

    async def get_order(m, sym, oid):
        return {"orderId": oid, "status": status["s"], "executedQty": "0.001" if status["s"] == "FILLED" else "0", "avgPrice": "99999"}

    async def lev(sym, l):
        return {}
    r.trader.place, r.trader.get_order, r.trader.set_leverage = place, get_order, lev
    bot.brain.ready = lambda: (True, "")
    bot.brain.decide = lambda sym, min_p: ("LONG", 0.7, 15.0, 60.0, 30.0)
    r.settings.symbols = ["BTCUSDT"]
    r.start()
    await bot.step()
    assert sent[0]["type"] == "LIMIT" and sent[0]["post_only"] is True and sent[0]["price"] == 99_999.0
    assert "BTCUSDT" in r.pending and "BTCUSDT" not in r.open
    status["s"] = "FILLED"
    await bot.step()
    assert r.open["BTCUSDT"].maker is True and r.open["BTCUSDT"].entry == 99_999.0
