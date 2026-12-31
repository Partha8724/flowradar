import math
from types import SimpleNamespace
from flowradar.strategy_lab import (evaluate, history, quote, screen, sized, PaperBook,
                                    signal, variants, TF_MS, Result, EXTRA)


def candles(n):
    rows = []
    for i in range(n):
        x = 100 + i*.01 + 7*math.sin(i*.15)
        rows.append([i*TF_MS["4h"],x,x+2,x-2,x+1,1000+i%9])
    return rows


def test_all_models_and_no_lookahead():
    rows = candles(900)
    assert len(evaluate("BTCUSDT","4h",rows)) == 6
    assert len(evaluate("BTCUSDT","1d",[[i*TF_MS["1d"], *x[1:]] for i,x in enumerate(rows)])) == 9
    a, b = variants(rows[:700],EXTRA), variants(rows,EXTRA)
    for k in a:
        assert a[k].events == [x for x in b[k].events if x["time"] < rows[700][0]]
        assert a[k].equity == b[k].equity[:len(a[k].equity)]


def test_gaps_open_candles_stale_quotes():
    rows = candles(800)
    assert history(rows,"4h",rows[-1][0]) == rows[:-1]
    del rows[600]
    assert not history(rows,"4h",rows[-1][0])
    flow = SimpleNamespace(recent_trades=[(10000,50)])
    assert quote(flow,10001) == 50 and quote(flow,40001) is None


def test_virtual_budget_and_filter():
    m = sized(Result(equity=[(0,1),(1,.99),(2,1.2)],events=[dict(time=1,kind="BUY"),dict(time=2,kind="SELL")]))
    assert m["dollar_became"] == 1.02 and screen(m)
    m.update(trades=40,profit_factor=1.8,avg_trade=.001,win_rate=.65,
             split={"recent":dict(trades=15,change=.05,avg_trade=.001,win_rate=.65)})
    assert not screen(m)
    for field, value in [("avg_trade",-.01),("win_rate",.59),("max_drawdown",-.16),("trades",5)]:
        assert screen(dict(m,**{field:value}))


def test_forward_only_restart_isolation_pause_and_expiry(tmp_path):
    path = tmp_path/"book.db"
    p = PaperBook(path)
    step = TF_MS["4h"]
    k = "BTCUSDT:b9"
    m = dict(tf="4h",name="test",closed=step*2,last=dict(kind="BUY",time=step),
             state=dict(entry_time=step),excluded="")
    prices = {"BTCUSDT":100}
    p.toggle("a",k,True,0,step)
    p.toggle("b",k,True,0,step*2+1)
    p.toggle("c",k,True,1,step)
    p.tick({k:m},{},step*2+1)
    assert not p.items("a")[k]["fills"]
    p.tick({k:m},prices,step*2+2)
    p = PaperBook(path)
    p.tick({k:m},prices,step*2+3)
    assert not p.items("b")[k]["fills"] and not p.items("c")[k]["enabled"]
    assert len(p.items("a")[k]["fills"]) == 1 and p.items("a")[k]["cash"] == 900
    assert signal(m,step*3) == "STALE"
    p.tick({k:m},prices,step*3)
    assert p.items("a")[k]["units"]
    p.tick({k:dict(m,closed=step*3,state={},last=dict(kind="SELL",time=step*2))},prices,step*3)
    assert 999 < p.items("a")[k]["cash"] < 1000
    assert not p.items("a")[k]["units"]
    p.toggle("a",k,False,0,step*4)
    assert not p.items("a")[k]["enabled"]
    p.forget("a")
    assert p.items("a") == {}
