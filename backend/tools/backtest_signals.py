"""Backtest of the Signals page rules on real past prices, with a held-out period.

Downloads one year of closed 1-hour candles (with taker buy volume) for the 30 busiest Binance USDT coins, replays
the SAME rules the live page uses (flowradar.signals.detect, one signal per side per coin every 6 hours), and scores
each signal like the public record does: target 1 before the stop within 48 hours, else the close after 48 hours,
with 0.15% costs on entry and on exit.

To avoid fitting rules to the past:
  - development period: the first 8 months. Only these results are used to pick a rule change.
  - held-out period:    the last 4 months. Looked at only to check the change picked on development data.
A change is worth making only if it is better than today's rules on the held-out months, after costs.

Usage:  python tools/backtest_signals.py [--days 365] [--coins 30]
Writes reports/signal-backtest.md (also shown on the GitHub Actions run page) and reports/signal-backtest.json.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from flowradar.record import decide, returns  # noqa: E402
from flowradar.signals import COST, atr_list, detect, ema_list, structures  # noqa: E402
from flowradar.universe import STABLE_BASES  # noqa: E402

API = "https://data-api.binance.vision"
H = 3_600_000
DEV_SHARE = 8 / 12


def get(path: str, params: dict) -> object:
    url = f"{API}{path}?{urllib.parse.urlencode(params)}"
    for i in range(5):
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                return json.loads(r.read())
        except Exception as e:  # noqa: BLE001
            if i == 4:
                raise
            print(f"retry {url}: {e}", flush=True)
            time.sleep(2 + 3 * i)
    raise RuntimeError("unreachable")


def top_coins(n: int) -> list[str]:
    rows = get("/api/v3/ticker/24hr", {"type": "MINI"})
    out = []
    for r in sorted(rows, key=lambda r: -float(r.get("quoteVolume") or 0)):
        s = r["symbol"]
        if not s.endswith("USDT"):
            continue
        base = s[:-4]
        if base in STABLE_BASES or base.endswith(("UP", "DOWN", "BULL", "BEAR")):
            continue
        out.append(s)
        if len(out) >= n:
            break
    return out


def candles(sym: str, start: int, end: int) -> list[list[float]]:
    """[t, o, h, l, c, quote vol, taker buy quote], closed candles only, like the live engine."""
    out: list[list[float]] = []
    t = start
    while t < end:
        rows = get("/api/v3/klines", {"symbol": sym, "interval": "1h", "startTime": t, "limit": 1000})
        if not rows:
            break
        for r in rows:
            if int(r[0]) + H <= end:
                out.append([int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[7]), float(r[10])])
        t = int(rows[-1][0]) + H
        time.sleep(0.1)
    return out


# ---------------------------------------------------------------- rule variants (picked BEFORE looking at results)
def keep_all(s, cs, ctx) -> bool:  # today's rules
    return True


def longs_only(s, cs, ctx) -> bool:  # what a spot-only user can act on
    return s.side == "LONG"


def ema200(s, cs, ctx) -> bool:  # also trade with the longer trend (200-hour average)
    e = ctx["ema200"][s.t]
    return s.entry > e if s.side == "LONG" else s.entry < e


def rr2(s, cs, ctx) -> bool:  # only when target 1 pays at least 2x the risk
    return abs(s.tp1 - s.entry) >= 2 * abs(s.entry - s.sl)


def wide_risk(s, cs, ctx) -> bool:  # stop at least 0.6% away: costs eat tight-stop trades
    return abs(s.entry - s.sl) / s.entry >= 0.006


VARIANTS = {
    "today": keep_all,
    "longs only": longs_only,
    "with 200h trend": ema200,
    "target 1 >= 2R": rr2,
    "stop >= 0.6% away": wide_risk,
}


def setups(cs: list[list[float]]) -> list:
    """Every setup the live rules find, candle by candle (before the one-per-6-hours rule). Slow part: run once."""
    h, l, o, c = [x[2] for x in cs], [x[3] for x in cs], [x[1] for x in cs], [x[4] for x in cs]
    a = atr_list(h, l, c)
    st = structures(h, l, o, c, a)
    ema = ema_list(c, 50)
    out = []
    for t in range(250, len(cs)):  # 250: the 200-hour average needs a warm-up, for every variant alike
        out += detect(cs, st, a, t, ema)
    return out


def score(cs: list[list[float]], found: list, keep) -> list[dict]:
    """The variant's filter, then one signal per side every 6 hours (as live), then the record's scoring."""
    ctx = {"ema200": ema_list([x[4] for x in cs], 200)}
    out, last = [], {}
    for s in found:
        t = s.t
        if not keep(s, cs, ctx):
            continue
        if t - last.get(s.side, -99) < 6:
            continue
        last[s.side] = t
        d = decide(cs, t, s.side, s.entry, s.sl, s.tp1)
        if d is None:
            continue  # not decided by the end of the data
        res, k, px = d
        pct, r = returns(s.side, s.entry, s.sl, px)
        out.append({"time": cs[t][0], "exit_time": cs[k][0], "side": s.side, "kind": s.kind, "result": res, "pct": pct, "r": r,
                    "risk_pct": round(abs(s.entry - s.sl) / s.entry * 100, 3)})
    return out


def replay(cs: list[list[float]], keep) -> list[dict]:
    return score(cs, setups(cs), keep)


def _one(item):
    sym, cs = item
    found = setups(cs)
    return sym, {name: [{**x, "symbol": sym} for x in score(cs, found, keep)] for name, keep in VARIANTS.items()}


def stats(rows: list[dict]) -> dict:
    n = len(rows)
    if not n:
        return {"n": 0}
    rs = [x["r"] for x in rows]
    pcts = [x["pct"] for x in rows]
    mean = sum(rs) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in rs) / (n - 1)) if n > 1 else 0.0
    se = sd / math.sqrt(n) if n > 1 else 0.0
    wins = sum(1 for x in rows if x["result"] == "win")
    return {"n": n, "wins": wins, "win_rate": round(100 * wins / n, 1),
            "expired": sum(1 for x in rows if x["result"] == "expired"),
            "avg_r": round(mean, 3), "ci95": [round(mean - 1.96 * se, 3), round(mean + 1.96 * se, 3)],
            "t": round(mean / se, 2) if se else None, "total_r": round(sum(rs), 1),
            "avg_pct": round(sum(pcts) / n, 3), "avg_pct_gross": round(sum(pcts) / n + 200 * COST, 3)}


def table(title: str, groups: dict[str, dict]) -> list[str]:
    out = [f"### {title}", "", "| Rules | Trades | Won (TP1) | Expired | Avg % per trade after costs | Before costs | Avg R after costs | 95% range of R |",
           "|---|---:|---:|---:|---:|---:|---:|---|"]
    for k, s in groups.items():
        if not s.get("n"):
            out.append(f"| {k} | 0 | | | | | | |")
            continue
        out.append(f"| {k} | {s['n']} | {s['win_rate']}% | {s['expired']} | {s['avg_pct']:+.3f}% | {s['avg_pct_gross']:+.3f}% | "
                   f"{s['avg_r']:+.3f} | {s['ci95'][0]:+.3f} to {s['ci95'][1]:+.3f} |")
    return out + [""]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=365)
    ap.add_argument("--coins", type=int, default=30)
    args = ap.parse_args()
    end = int(time.time() * 1000) // H * H
    start = end - args.days * 24 * H
    split = start + int((end - start) * DEV_SHARE)
    coins = top_coins(args.coins)
    print("coins:", ", ".join(coins), flush=True)
    data = {}
    for s in coins:
        cs = candles(s, start, end)
        print(f"{s}: {len(cs)} candles", flush=True)
        if len(cs) >= 24 * 60:
            data[s] = cs
    trades: dict[str, list[dict]] = {name: [] for name in VARIANTS}
    with ProcessPoolExecutor() as pool:
        for sym, per in pool.map(_one, data.items()):
            for name, rows in per.items():
                trades[name] += rows
            print(f"{sym}: {len(per['today'])} signals with today's rules", flush=True)

    # a development trade must also be decided before the split, so no held-out candle shapes the pick;
    # trades opened just before the split and decided after it are left out of both periods
    in_dev = lambda x: x["exit_time"] < split  # noqa: E731
    in_held = lambda x: x["time"] >= split  # noqa: E731
    dev = {k: stats([x for x in v if in_dev(x)]) for k, v in trades.items()}
    held = {k: stats([x for x in v if in_held(x)]) for k, v in trades.items()}
    base = trades["today"]
    kinds = sorted({x["kind"] for x in base})
    by_kind_dev = {k: stats([x for x in base if x["kind"] == k and in_dev(x)]) for k in kinds}
    by_kind_held = {k: stats([x for x in base if x["kind"] == k and in_held(x)]) for k in kinds}

    # pick on development data only: the best average % per trade after costs (money, not R: R swings wildly when a
    # stop is very close, because the costs are then many R) among variants with enough trades
    cands = {k: s for k, s in dev.items() if s.get("n", 0) >= 100}
    pick = max(cands, key=lambda k: cands[k]["avg_pct"]) if cands else "today"
    better = pick != "today" and held[pick].get("avg_pct", -99) > held["today"].get("avg_pct", -99)
    profitable = held[pick].get("avg_pct", -99) > 0
    verdict = ("Keep today's rules: no change picked on development data did better on the held-out months."
               if not better else
               f"'{pick}' also did better on the held-out months" + ("." if profitable else
               ", but it still lost money after costs, so it is not an edge either."))
    fmt = lambda ms: time.strftime("%Y-%m-%d", time.gmtime(ms / 1000))  # noqa: E731
    lines = [
        "# Signal rules backtest", "",
        f"{len(data)} coins (the busiest Binance USDT pairs today), 1-hour candles from {fmt(start)} to {fmt(end)}.",
        f"Development period: {fmt(start)} to {fmt(split)}. Held-out period: {fmt(split)} to {fmt(end)}. "
        "Signals opened before the split but decided after it count in neither period.",
        "Scored like the public record: target 1 before the stop within 48 hours, otherwise the close after 48 hours; "
        "0.1% fee + 0.05% slippage on entry and on exit. R = result divided by the distance to the stop.", "",
        *table("Development period (used to pick)", dev),
        *table("Held-out period (check only)", held),
        *table("Today's rules by setup, development", by_kind_dev),
        *table("Today's rules by setup, held-out", by_kind_held),
        f"Picked on development data: **{pick}** ({dev[pick].get('avg_pct')}% per trade after costs).",
        f"Held-out: {held[pick].get('avg_pct')}% per trade vs today's rules {held['today'].get('avg_pct')}%.", "",
        f"**{verdict}**", "",
        "Caveats: coins are today's busiest, so coins that faded during the year are missing (this flatters longs). "
        "Signals on different coins at the same hour move together, so the 95% ranges are too narrow.",
    ]
    report = "\n".join(lines)
    print(report, flush=True)
    out = ROOT.parent / "reports"
    out.mkdir(exist_ok=True)
    (out / "signal-backtest.md").write_text(report)
    (out / "signal-backtest.json").write_text(json.dumps({"coins": list(data), "start": start, "split": split, "end": end,
                                                          "dev": dev, "held": held, "by_kind_dev": by_kind_dev,
                                                          "by_kind_held": by_kind_held, "pick": pick,
                                                          "verdict": verdict}, indent=1))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(report + "\n")


if __name__ == "__main__":
    main()
