import asyncio
import random
import time

from flowradar.bot import NF, Bot, OnlineModel, build_features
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
    bot.brain.model.b = 5.0  # pretend the model is sure the price goes up
    r.settings.symbols = ["BTCUSDT"]
    r.start()
    await bot.step()
    assert "BTCUSDT" in r.open and sent[0]["side"] == "BUY" and r.open["BTCUSDT"].side == "LONG"
    # price falls 0.5% -> stop loss -> closed, counted as a mistake and learned
    f.last_price = 99_500.0
    w_before = list(bot.brain.model.w)
    await bot.step()
    assert "BTCUSDT" not in r.open
    assert sent[-1]["side"] == "SELL" and sent[-1]["reduce_only"] is True
    t = r.trades[-1]
    assert t["reason"] == "Stop loss" and not t["win"] and t["pnl"] < 0 and t["lesson"].startswith("Mistake")
    assert bot.brain.model.w != w_before and bot.brain.learned_trades == 1
    st = r.view()
    assert st["stats"]["trades"] == 1 and st["mode"] == "demo"
    # a second account trades with its own key and history, sharing the brain
    r2 = bot.add_runner("visitor1", "k2", "s2")
    assert r2.trader.accounts["futures"].key == "k2" and not r2.trades
    # state survives a restart
    bot.save()
    bot2 = Bot(cfg, None, "futures", lambda: flows, lambda s: None, lambda s: None, lambda s: None,
               lambda m: info, lambda m, s: f.last_price)
    assert len(bot2.owner.trades) == 1 and bot2.brain.model.count == bot.brain.model.count
    await asyncio.sleep(0)
