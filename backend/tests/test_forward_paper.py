import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from flowradar.arena import Arena, PaperPos, Signal, NF
from flowradar.engine import SymbolFlow
from flowradar.forward import screen, Comparison
from flowradar.volume_trial import VolumeTrial


class ForwardTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.json"
        self.flow = SymbolFlow("spot", "ABCUSDT")
        self.sym = self.flow.symbol
        self.flows = {self.sym: self.flow}
        self.tick(100, 100)
        self.row = dict(symbol=self.sym, base="ABC", collecting={}, price=100, chg24h=1,
                        volume_usd=200000, trades=500, spike=3, buy_usd=150000, sell_usd=50000)

    def tick(self, t, price):
        self.flow.add_trade(t * 1000, price, 1, True, 50000)
        self.flow.set_book(dict(bid=price, ask=price*1.0001, bid_usd=50000, ask_usd=50000), t)
        self.flow.today = dict(volume_usd=600000, net_usd=10000)

    def arena(self):
        return Arena(self.path, SimpleNamespace(features={self.sym: [0.]*NF}), lambda: self.flows,
                     lambda _: None, lambda _: 1, lambda _: 1)

    def test_screen(self):
        def decide(t=100, side="LONG", slow=.1, vol=12):
            return screen(self.flow, t, "trend", side, 45, 25, 6, 10, .4, vol, 5, .1, slow)
        self.assertEqual(decide(), "Pass")
        self.assertEqual(decide(106), "Missing or stale data")
        self.assertEqual(decide(side="SHORT"), "Trend unconfirmed")
        self.assertEqual(decide(slow=-.1), "Flow disagreement")
        self.assertEqual(decide(vol=90), "Volatility outside range")
        self.flow.book["ask"] = 110
        self.assertEqual(decide(), "Wide spread")

    def test_comparison_counts_skips(self):
        c = Comparison()
        c.add("Pass", 8, "TP")
        c.add("Stale", -20, "Stop")
        c.add("Pass", -4, "Stop")
        self.assertEqual((c.net,c.kept_net,c.drawdown,c.wins,c.kept), (-16,4,4,1,2))

    def test_maker_time_order(self):
        a = self.arena()
        key = ("trend", self.sym)
        p = PaperPos(*key,"LONG",101,100,50,25,100,.5,"test",[0.]*NF,True,pending=True,deadline=110)
        a.open[key] = p
        a.step(101, [])
        self.assertTrue(p.pending)
        self.tick(102,100.9)
        a.step(103, [])
        self.assertFalse(p.pending)
        p.pending = True
        self.tick(111, 99)
        a.step(111, [])
        self.assertNotIn(key,a.open)
        self.assertEqual(a.stats["trend"].unfilled,1)

    def test_fee_fallback_and_restart(self):
        a = self.arena()
        key = ("trend", self.sym)
        p = PaperPos(*key,"LONG",100,100,50,25,100,.5,"test",[0.]*NF,True,maker_entry=False,decision="Pass")
        a.open[key] = p
        a.save()
        a = self.arena()
        a._manage(key,a.open[key],101,110)
        a.save()
        restored = self.arena()
        self.assertAlmostEqual(restored.comparison["trend"].kept_net, 42.99)
        self.assertEqual(restored.stats["trend"].trades,1)

    def test_losing_bot_keeps_testing_without_copying(self):
        a = self.arena()
        for i in range(20):
            a.stats["trend"].add(-1,False,i)
        bot = a.by_key["trend"]
        with patch("flowradar.arena.STRATEGIES",[bot]), patch.object(bot,"signal",return_value=Signal("LONG",.8,"x",45,25,300)):
            self.assertEqual(a.step(100,[self.sym]),[])
        self.assertTrue(a.open[("trend",self.sym)].taken)
        self.assertTrue(a.copy_paused("trend"))
        a.stats["trend"].add(50,True,21)
        self.assertFalse(a.copy_paused("trend"))
        a.history["trend"].extend([{"net_bps":-1}]*20)
        self.assertTrue(a.copy_paused("trend"))

    def start(self):
        trial = VolumeTrial(self.path)
        for t in range(100,141,5):
            self.row["price"] = 100+(t-100)*.005
            self.tick(t,self.row["price"])
            trial.step(t,[self.row],self.flows)
            if t < 135:
                self.assertIsNone(trial.state["position"])
        self.assertIsNotNone(trial.state["position"])
        return trial

    def test_volume_restart_and_gap(self):
        trial = self.start()
        trial.save()
        trial = VolumeTrial(self.path)
        trial.step(151,[self.row],self.flows)
        self.assertFalse(trial.view()["trades"])
        self.tick(153,99)
        trial.step(153,[self.row],self.flows)
        self.assertEqual(trial.view()["history"][0]["reason"],"Data gap")
        self.assertLess(trial.state["balance"],10)
        self.assertEqual(trial.state["cooldown"],453)

    def test_volume_target_after_costs(self):
        trial = self.start()
        self.tick(145,105)
        trial.step(145,[self.row],self.flows)
        trade = trial.view()["history"][0]
        self.assertEqual(trade["reason"],"Target")
        expected = 5 * 105 * .9995 * .999 / (100.175*1.0001*1.0005*1.001) - 5
        self.assertAlmostEqual(trade["pnl"],expected)
        self.assertEqual(trial.view()["wins"],1)

    def test_daily_limits(self):
        trial = VolumeTrial(self.path)
        trial.step(100,[],{})
        trial.state["balance"] = 9.6
        trial.step(105,[],{})
        self.assertEqual(trial.status,"Daily limit reached")
        trial.step(86410,[],{})
        self.assertEqual(trial.status,"Scanning")
        trial.state["count"] = 10
        trial.step(86415,[],{})
        self.assertEqual(trial.status,"Daily limit reached")

    def test_no_entry_without_daily_refresh(self):
        trial = VolumeTrial(self.path)
        day = self.flow.today
        for t in range(100,161,5):
            self.tick(t,100+(t-100)*.01)
            self.flow.today = day
            self.row["price"] = self.flow.last_price
            trial.step(t,[self.row],self.flows)
        self.assertFalse(trial.watch)
        self.assertIsNone(trial.state["position"])

    def test_stop_after_costs(self):
        trial = self.start()
        self.tick(145,98.4)
        trial.step(145,[self.row],self.flows)
        self.assertEqual(trial.view()["history"][0]["reason"],"Stop")
        self.assertGreater(trial.state["drawdown"],.01)

    def test_legacy_paper_trade_excluded_from_forward_test(self):
        a = self.arena()
        key = ("trend",self.sym)
        a.open[key] = PaperPos(*key,"SHORT",100,100,50,25,100,.5,"test",[0.]*NF,True)
        a._manage(key,a.open[key],99,110)
        self.assertEqual(a.comparison["trend"].total,0)
        self.assertEqual(a.stats["trend"].trades,1)
