"""Compare the 10 BTC strategies with the expected table. Run it on your own PC (it downloads candles):

    cd backend
    python tools/btc_check.py --source bitstamp      # Bitstamp BTC/USD, 2017-01-01 to 2026-12-17 (the reference)
    python tools/btc_check.py --source binance       # Binance BTCUSDT (starts August 2017)
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from flowradar.btc_strats import STRATEGIES, run, stats  # noqa: E402

EXPECTED = {"b1": (0.89, 62, 17.4, -0.41), "b2": (0.81, 68, 16.7, -0.39), "b3": (0.83, 52, 14.9, -0.42), "b4": (0.76, 104, 14.3, -0.39),
            "b5": (0.73, 100, 14.2, -0.45), "b6": (0.82, 66, 10.6, -0.39), "b7": (0.85, 27, 32.7, -0.40), "b8": (0.77, 31, 41.7, -0.39),
            "b9": (0.56, 127, 131.0, -0.46), "b10": (0.53, 51, 284.0, -0.48)}


def get(url: str):  # type: ignore[no-untyped-def]
    for attempt in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "flowradar-check"}), timeout=30) as r:
                return json.loads(r.read())
        except Exception:
            if attempt == 4:
                raise
            time.sleep(2 + 3 * attempt)


def bitstamp(step: int, start: int, end: int) -> list[list[float]]:
    out, t = {}, start
    while t < end:
        rows = get(f"https://www.bitstamp.net/api/v2/ohlc/btcusd/?step={step}&limit=1000&start={t}")["data"]["ohlc"]
        if not rows:
            break
        for r in rows:
            ts = int(r["timestamp"])
            if start <= ts and ts + step <= end:
                out[ts] = [ts * 1000, float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"]), float(r["volume"])]
        nxt = int(rows[-1]["timestamp"]) + step
        if nxt <= t:
            break
        t = nxt
        time.sleep(0.3)
    return [out[k] for k in sorted(out)]


def binance(interval: str, start: int, end: int) -> list[list[float]]:
    out, t = {}, start * 1000
    while t < end * 1000:
        rows = get(f"https://data-api.binance.vision/api/v3/klines?symbol=BTCUSDT&interval={interval}&startTime={t}&limit=1000")
        if not rows:
            break
        for r in rows:
            if int(r[6]) < end * 1000:
                out[int(r[0])] = [int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5])]
        if int(rows[-1][0]) + 1 <= t:
            break
        t = int(rows[-1][0]) + 1
        time.sleep(0.2)
    return [out[k] for k in sorted(out)]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="bitstamp", choices=["bitstamp", "binance"])
    ap.add_argument("--start", default="2017-01-01")
    ap.add_argument("--end", default="2026-12-17")
    a = ap.parse_args()
    s = int(datetime.fromisoformat(a.start).replace(tzinfo=timezone.utc).timestamp())
    e = int(datetime.fromisoformat(a.end).replace(tzinfo=timezone.utc).timestamp()) + 86400
    data = {tf: (bitstamp(86400 if tf == "1d" else 14400, s, e) if a.source == "bitstamp" else binance(tf, s, e)) for tf in ("1d", "4h")}
    for tf, cs in data.items():
        print(f"{a.source} {tf}: {len(cs)} candles")
    print(f"\n{'#':<4}{'win':>7}{'exp':>6}{'trades':>8}{'exp':>6}{'$1 ->':>9}{'exp':>8}{'maxDD':>8}{'exp':>7}")
    bad, hold = [], None
    for st in STRATEGIES:
        r = stats(run(data[st["tf"]], st))
        w, n, d, m = EXPECTED[st["key"]]
        hold = hold or (r["hold_became"], r["hold_max_drawdown"])
        print(f"{st['key']:<4}{r['win_rate'] * 100:6.1f}%{w * 100:5.0f}%{r['trades']:>8}{n:>6}{r['dollar_became']:>9.1f}{d:>8.1f}{r['max_drawdown'] * 100:7.0f}%{m * 100:6.0f}%")
        if abs(r["win_rate"] - w) > 0.06 or abs(r["trades"] - n) > max(5, 0.15 * n) or abs(r["max_drawdown"] - m) > 0.06:
            bad.append(st["key"])
    print(f"\nBuy & hold: $1 -> {hold[0]:.1f} (expected ~45), max drawdown {hold[1] * 100:.0f}% (expected ~-84%)")
    print("FAR OFF: " + ", ".join(bad) if bad else "All close to the expected numbers.")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
