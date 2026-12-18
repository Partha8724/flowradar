"""Download real Binance USDT-M futures history from data.binance.vision (free, no key).

For each coin it saves one compressed file with:
  - 15-minute candles (open, high, low, close, volume, taker buy volume)
  - 5-minute "metrics": open interest, top-trader long/short ratios (accounts and positions),
    all-account long/short ratio
  - funding rate history (every settlement)

Usage: python fetch_data.py --out data --start 2025-01 --end 2026-11
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import io
import json
import time
import urllib.error
import urllib.request
import zipfile

import numpy as np
import pandas as pd

BASE = "https://data.binance.vision/data/futures/um"

# Top coins by futures volume with 2+ years of history, plus gold.
COINS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT", "BNBUSDT", "ADAUSDT", "LINKUSDT",
         "AVAXUSDT", "SUIUSDT", "LTCUSDT", "1000PEPEUSDT", "BCHUSDT", "DOTUSDT", "TRXUSDT"]
GOLD = ["XAUUSDT", "PAXGUSDT"]  # first one that has data is used


def get_zip_csv(url: str, tries: int = 4) -> pd.DataFrame | None:
    for t in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                raw = r.read()
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                name = z.namelist()[0]
                txt = z.read(name).decode()
            first = txt.split("\n", 1)[0]
            header = 0 if any(c.isalpha() for c in first.split(",")[0]) else None
            return pd.read_csv(io.StringIO(txt), header=header)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            time.sleep(1 + 2 * t)
        except Exception:
            time.sleep(1 + 2 * t)
    return None


def months(start: str, end: str) -> list[str]:
    s = pd.Period(start, "M")
    e = pd.Period(end, "M")
    return [str(p) for p in pd.period_range(s, e, freq="M")]


def days(start: str, end: str) -> list[str]:
    s = pd.Period(start, "M").start_time
    e = pd.Period(end, "M").end_time
    return [d.strftime("%Y-%m-%d") for d in pd.date_range(s, e.normalize(), freq="D")]


def to_ms(x: pd.Series) -> pd.Series:
    x = pd.to_numeric(x)
    return np.where(x > 1e14, x // 1000, x).astype("int64")  # some files use microseconds


def fetch_symbol(sym: str, start: str, end: str, pool: cf.ThreadPoolExecutor) -> dict | None:
    kl_urls = [f"{BASE}/monthly/klines/{sym}/15m/{sym}-15m-{m}.zip" for m in months(start, end)]
    fr_urls = [f"{BASE}/monthly/fundingRate/{sym}/{sym}-fundingRate-{m}.zip" for m in months(start, end)]
    mt_urls = [f"{BASE}/daily/metrics/{sym}/{sym}-metrics-{d}.zip" for d in days(start, end)]
    kl = [x for x in pool.map(get_zip_csv, kl_urls) if x is not None and len(x)]
    if not kl:
        return None
    k = pd.concat(kl, ignore_index=True)
    k = k.iloc[:, [0, 1, 2, 3, 4, 5, 9]]
    k.columns = ["t", "o", "h", "l", "c", "v", "tbv"]
    k["t"] = to_ms(k["t"])
    k = k.drop_duplicates("t").sort_values("t")
    fr = [x for x in pool.map(get_zip_csv, fr_urls) if x is not None and len(x)]
    if fr:
        f = pd.concat(fr, ignore_index=True)
        f = f.iloc[:, [0, 2]]
        f.columns = ["t", "rate"]
        f["t"] = to_ms(f["t"])
        f = f.drop_duplicates("t").sort_values("t")
    else:
        f = pd.DataFrame({"t": [], "rate": []})
    mt = [x for x in pool.map(get_zip_csv, mt_urls) if x is not None and len(x)]
    if mt:
        m = pd.concat(mt, ignore_index=True)
        m = m.rename(columns=str.strip)
        m["t"] = ((pd.to_datetime(m["create_time"]) - pd.Timestamp("1970-01-01")) // pd.Timedelta(milliseconds=1)).astype("int64")
        m = m[["t", "sum_open_interest_value", "count_toptrader_long_short_ratio",
               "sum_toptrader_long_short_ratio", "count_long_short_ratio"]]
        m.columns = ["t", "oi", "top_acct", "top_pos", "glob"]
        m = m.drop_duplicates("t").sort_values("t")
    else:
        m = pd.DataFrame({"t": [], "oi": [], "top_acct": [], "top_pos": [], "glob": []})
    return {"k": k, "f": f, "m": m, "n_metric_days": len(mt), "n_metric_days_wanted": len(mt_urls)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data")
    ap.add_argument("--start", default="2025-01")
    ap.add_argument("--end", default="2026-11")
    a = ap.parse_args()
    import os
    os.makedirs(a.out, exist_ok=True)
    log = {}
    with cf.ThreadPoolExecutor(24) as pool:
        for sym in COINS + GOLD:
            if sym in GOLD and any(g in log and log[g].get("ok") for g in GOLD):
                continue
            path = os.path.join(a.out, f"{sym}.npz")
            if os.path.exists(path):
                log[sym] = {"ok": True, "cached": True}
                continue
            t0 = time.time()
            d = fetch_symbol(sym, a.start, a.end, pool)
            if d is None:
                log[sym] = {"ok": False}
                print(sym, "no data", flush=True)
                continue
            np.savez_compressed(path, **{f"{p}_{c}": d[p][c].to_numpy() for p in "kfm" for c in d[p].columns})
            k = d["k"]
            log[sym] = {"ok": True, "candles": len(k), "first": str(pd.to_datetime(k.t.iloc[0], unit="ms")),
                        "last": str(pd.to_datetime(k.t.iloc[-1], unit="ms")), "funding": len(d["f"]),
                        "metric_days": f"{d['n_metric_days']}/{d['n_metric_days_wanted']}",
                        "secs": round(time.time() - t0)}
            print(sym, json.dumps(log[sym]), flush=True)
    with open(os.path.join(a.out, "fetch_log.json"), "w") as fh:
        json.dump(log, fh, indent=1)


if __name__ == "__main__":
    main()
