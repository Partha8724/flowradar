import asyncio
from collections import deque
from types import SimpleNamespace

from flowradar.bot import Brain, Pending, NF, Runner
from flowradar.config import Settings
from flowradar.engine import SymbolFlow
from flowradar.signals import H, Setup, confirmed, replay_net, comparison, scorecard
from flowradar.strategy_lab import entry_check, signal, TF_MS
from flowradar.volume_trial import continuous, qualifies


def test_entry_rules_use_no_future_data_and_require_flow():
    bars = [[i*H, 98, 101, 97, 99, 100, 52] for i in range(69)]
    bars[20] = [20*H, 99, 100, 98, 100, 150, 90]
    s = Setup(20, "LONG", "breakout", 100, 98, 103, 106)
    assert confirmed(bars[:21], s) and confirmed(bars, s)
    bars[20][6] = -1
    assert not confirmed(bars, s)
    bars[20][6] = 90
    bars[10][0] += H
    assert not confirmed(bars, s)


def test_same_horizon_costs_gaps_and_timeout():
    bars = [[i*H, 100, 101, 99, 100, 100, 55] for i in range(69)]
    s = Setup(20, "LONG", "breakout", 100, 98, 103, 106)
    assert replay_net(bars[:-1], s) is None
    assert abs(replay_net(bars, s) + .003) < 1e-10
    bars[22][2:4] = [105, 97]
    assert replay_net(bars, s) < -.02
    assert replay_net(bars[:-1], s) is None
    bars[22][1] = 97
    assert replay_net(bars, s) < -.03
    result = scorecard([comparison(bars, [(s, "win")])])
    assert result["all"]["trades"] == 1 and result["all"]["wins"] == 0
    assert result["filtered"]["avg"] is None
    bars[25][0] += 1
    assert replay_net(bars, s) is None


def test_short_pressure_and_gap_stop():
    bars = [[i*H, 101, 102, 99, 101, 100, 40] for i in range(69)]
    bars[20] = [20*H, 101, 102, 99, 100, 150, 60]
    bars[21] = [21*H, 100, 101, 96, 98, 100, 40]
    s = Setup(20, "SHORT", "breakdown", 100, 102, 97, 94)
    assert confirmed(bars, s) and replay_net(bars, s) > .02
    bars[21][2] = 103
    assert replay_net(bars, s) < -.02


def test_entry_stress_never_suppresses_exits():
    def check(profits):
        return entry_check([dict(profit=x, entry_time=i) for i,x in enumerate(profits)], 0)
    assert check([.01]*19)
    assert check([.7]+[-.01]*19)
    assert check([.02]*10 + [-.01]*10)
    assert not check([.01]*20)
    step = TF_MS["4h"]
    row = dict(tf="4h", closed=step, last=dict(kind="BUY", time=0), entry_block="test")
    assert signal(row, step) == "WAIT"
    row["last"]["kind"] = "SELL"
    assert signal(row, step) == "SELL"


def test_volume_requires_continuity_and_excludes_stock_tokens():
    f = SimpleNamespace(recent_trades=deque([(x*1000, 1) for x in range(70, 101)], maxlen=400))
    assert continuous(f, 100)
    assert not continuous(f, 103)
    f.recent_trades = deque([(70000, 1),(99000, 1),(100000, 1)],maxlen=400)
    assert not continuous(f, 100)
    assert not qualifies(dict(symbol="SOXSBUSDT", base="SOXSB"), {}, 1, 1)


def test_brain_uses_print_order_and_ignores_pre_entry_extremes(tmp_path):
    brain = Brain(Settings(),tmp_path/"brain.json")
    f = SymbolFlow("spot","BTCUSDT",quote_volume_24h=1e9)
    def tick(now):
        brain.step(now, ["BTCUSDT"], {"BTCUSDT":f}, lambda _:None, lambda _:None)
    f.add_trade(100010, 110., 1, True, 1e8)
    f.add_trade(100050, 100., 1, True, 1e8)
    tick(100.1)
    p = Pending(100.1,100.,[0.]*NF,50,30,.6)
    brain.samples["BTCUSDT"] = deque([p])
    tick(100.2)
    assert p.long_res == p.short_res == -1
    f.add_trade(100180,101.,1,True,1e8)
    f.add_trade(100280,99.,1,False,1e8)
    tick(100.3)
    assert (p.long_res,p.short_res) == (1,0)
    tick(106)
    assert not brain.samples["BTCUSDT"] and not brain.signals


def test_confidence_cannot_override_bad_execution(tmp_path):
    brain = Brain(Settings(),tmp_path/"brain.json")
    rec = dict(p_long=.9, p_short=.1, ev_long=20, ev_short=-20, tp=50, sl=30,
               checks={"LONG":"Thin book"})
    brain.signals["BTCUSDT"] = rec
    assert brain.decide("BTCUSDT",.6) is None
    rec["checks"]["LONG"] = "Pass"
    assert brain.decide("BTCUSDT",.6)[0] == "LONG"


def test_demo_copy_refuses_failed_screen():
    runner = SimpleNamespace(running=True, paused_until=0, settings=SimpleNamespace(symbols=["BTCUSDT"]),
                             bot=SimpleNamespace(arena=SimpleNamespace(by_key={"trend":SimpleNamespace(name="Trend")})),
                             _markets=lambda: ["spot"], _k=lambda sym,m: sym, diag={})
    trade = SimpleNamespace(symbol="BTCUSDT",strategy="trend",decision="Wide spread")
    asyncio.run(Runner.copy(runner,trade,100))
    assert "Wide spread" in runner.diag["BTCUSDT"]
