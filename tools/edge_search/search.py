"""Big-money footprint rule search, with a hard guard against luck.

What it does
  1. Builds 15m, 1h and 4h candles for each coin and adds "footprint" data known at each bar close:
     open interest, funding, top-trader and all-account long/short ratios, taker buying (order flow).
  2. Tests every rule = timeframe x direction x trigger x confirmation x filter x exit (~245,000 rules).
     Every rule is run on all coins at once (one rule for all coins, no per-coin tuning).
  3. Trades: enter at the NEXT bar's open, take-profit / stop-loss in ATR units, time exit.
     Both TP and SL inside one bar = counted as a loss. Gaps past a level fill at the open.
     Costs per round trip: 2 x (0.05% taker fee + 0.03% slippage) = 0.16%, plus real funding paid/received.
     One trade at a time per coin per rule.
  4. Picks finalists using the TRAIN period only (pre-set rules below), then judges them once on the
     unseen TEST period, with a correction for testing many finalists.

Usage: python search.py --data data --out reports
"""
from __future__ import annotations

import argparse
import itertools
import json
import math
import os
import time

import numpy as np
import pandas as pd
from numba import njit

FEE = 0.0005
SLIP = 0.0003
COST = 2 * (FEE + SLIP)
TRAIN_END = pd.Timestamp("2026-06-01")  # train: start .. May 2026; test: Jun .. Nov 2026 (never used to pick)
TFS = {"15m": 15, "1h": 60, "4h": 240}
WIN = {"15m": 2880, "1h": 720, "4h": 180}  # ~30 days of bars for "normal" levels
TPS = [0.5, 1.0, 2.0, 4.0]
SLS = [0.75, 1.5, 3.0]
HOLDS = [8, 24]
EXITS = list(itertools.product(TPS, SLS, HOLDS))  # per direction


# ---------------------------------------------------------------- data

def load(path: str) -> dict:
    z = np.load(path, allow_pickle=False)
    k = pd.DataFrame({c: z[f"k_{c}"] for c in ["t", "o", "h", "l", "c", "v", "tbv"]}).astype(float)
    f = pd.DataFrame({c: z[f"f_{c}"] for c in ["t", "rate"]}).astype(float)
    m = pd.DataFrame({c: z[f"m_{c}"] for c in ["t", "oi", "top_acct", "top_pos", "glob"]}).astype(float)
    return {"k": k, "f": f, "m": m}


def resample(k: pd.DataFrame, minutes: int) -> pd.DataFrame:
    ms = minutes * 60_000
    g = (k.t // ms).astype("int64")
    agg = k.groupby(g).agg(o=("o", "first"), h=("h", "max"), l=("l", "min"), c=("c", "last"),
                           v=("v", "sum"), tbv=("tbv", "sum"), n=("o", "size"))
    agg = agg[agg.n == minutes // 15].drop(columns="n")
    agg["t"] = agg.index.to_numpy() * ms       # bar open time
    agg["T"] = agg.t + ms                      # bar close time (when the signal is known)
    return agg.reset_index(drop=True)


def asof(times: np.ndarray, src_t: np.ndarray, src_v: np.ndarray, lag_ms: int, max_age_ms: int) -> np.ndarray:
    if len(src_t) == 0:
        return np.full(len(times), np.nan)
    j = np.searchsorted(src_t, times - lag_ms, side="right") - 1
    out = np.where(j >= 0, src_v[np.clip(j, 0, None)], np.nan)
    age = times - lag_ms - src_t[np.clip(j, 0, None)]
    return np.where((j >= 0) & (age <= max_age_ms), out, np.nan)


def zs(x: pd.Series, w: int) -> pd.Series:
    r = x.rolling(w, min_periods=w // 2)
    return (x - r.mean()) / r.std()


def features(d: dict, tf: str, trend4: pd.DataFrame) -> pd.DataFrame:
    b = resample(d["k"], TFS[tf])
    w = WIN[tf]
    T = b["T"].to_numpy()
    m, f = d["m"], d["f"]
    # metrics: use the snapshot 5 minutes before the close (never the future), ignore if > 1h old
    for col in ["oi", "top_acct", "top_pos", "glob"]:
        b[col] = asof(T, m.t.to_numpy(), m[col].to_numpy(), 300_000, 3_600_000)
    ft, fr = f.t.to_numpy(), f.rate.to_numpy()
    b["fund"] = asof(T, ft, fr, 0, 9 * 3_600_000)
    cum = np.concatenate([[0.0], np.cumsum(fr)])
    b["cumF"] = cum[np.searchsorted(ft, T, side="right")]

    c = b.c
    ret = np.log(c / c.shift(1))
    b["ret_z"] = ret / ret.rolling(w, min_periods=w // 2).std()
    tr = pd.concat([b.h - b.l, (b.h - c.shift(1)).abs(), (b.l - c.shift(1)).abs()], axis=1).max(axis=1)
    b["atr"] = tr.rolling(14).mean()
    oi = np.log(b.oi)
    b["oi_z"] = zs(oi.diff(), w)
    b["oi4_z"] = zs(oi.diff(4), w)
    b["fund_z"] = zs(b.fund, w)
    tp = np.log(b.top_pos)
    b["top_chg_z"] = zs(tp.diff(4), w)
    b["top_lvl_z"] = zs(tp, w)
    b["glob_lvl_z"] = zs(np.log(b.glob), w)
    share = (2 * b.tbv / b.v.replace(0, np.nan) - 1)       # -1 all selling .. +1 all buying
    b["d_z"] = zs(share, w)
    cvd = (share * b.v).cumsum()
    b["cvd_z"] = zs(cvd.diff(12), w)
    b["p12_z"] = zs(np.log(c).diff(12), w)
    b["vol_z"] = zs(np.log(b.v.replace(0, np.nan)), w)
    b["brk_up"] = c > b.h.rolling(20).max().shift(1)
    b["brk_dn"] = c < b.l.rolling(20).min().shift(1)
    rng = (b.h - b.l).replace(0, np.nan)
    b["pos_in_bar"] = (c - b.l) / rng
    chg = (c - c.shift(20)).abs()
    path = c.diff().abs().rolling(20).sum()
    b["er"] = chg / path
    natr = b.atr / c
    b["natr_rel"] = natr / natr.rolling(w, min_periods=w // 2).median()
    # 4h trend (close above its 50-bar EMA), from the last 4h bar that had closed
    b["trend4"] = asof(T, trend4["T"].to_numpy(), trend4["up"].to_numpy(), 0, 5 * 3_600_000)
    b["valid"] = (np.arange(len(b)) >= w) & np.isfinite(b.atr) & (b.atr > 0)
    return b


def trend_4h(d: dict) -> pd.DataFrame:
    b = resample(d["k"], 240)
    b["up"] = (b.c > b.c.ewm(span=50, adjust=False).mean()).astype(float)
    b.loc[b.index < 50, "up"] = np.nan
    return b[["T", "up"]]


# ---------------------------------------------------------------- rule parts (all known at the bar close)

TRIGGERS = {
    "any bar (no trigger)": lambda b: np.ones(len(b), bool),
    "OI surge": lambda b: b.oi_z > 2,
    "OI flush": lambda b: b.oi_z < -2,
    "OI surge 4 bars": lambda b: b.oi4_z > 2,
    "OI flush 4 bars": lambda b: b.oi4_z < -2,
    "funding very high": lambda b: b.fund_z > 2,
    "funding very low": lambda b: b.fund_z < -2,
    "funding > 0.03%": lambda b: b.fund > 0.0003,
    "funding negative": lambda b: b.fund < 0,
    "top traders turn long": lambda b: b.top_chg_z > 2,
    "top traders turn short": lambda b: b.top_chg_z < -2,
    "top traders very long": lambda b: b.top_lvl_z > 2,
    "top traders very short": lambda b: b.top_lvl_z < -2,
    "crowd very long": lambda b: b.glob_lvl_z > 2,
    "crowd very short": lambda b: b.glob_lvl_z < -2,
    "heavy taker buying": lambda b: b.d_z > 2,
    "heavy taker selling": lambda b: b.d_z < -2,
    "volume spike": lambda b: b.vol_z > 3,
    "long liquidation wave": lambda b: (b.oi_z < -2) & (b.ret_z < -2),
    "short squeeze wave": lambda b: (b.oi_z < -2) & (b.ret_z > 2),
    "bullish CVD divergence": lambda b: (b.p12_z < -1) & (b.cvd_z > 1),
    "bearish CVD divergence": lambda b: (b.p12_z > 1) & (b.cvd_z < -1),
    "top long, crowd short": lambda b: (b.top_lvl_z > 1) & (b.glob_lvl_z < -1),
    "top short, crowd long": lambda b: (b.top_lvl_z < -1) & (b.glob_lvl_z > 1),
    "new longs (OI up, price up)": lambda b: (b.oi_z > 1.5) & (b.ret_z > 1.5),
    "new shorts (OI up, price down)": lambda b: (b.oi_z > 1.5) & (b.ret_z < -1.5),
    "OI up, price flat (build-up)": lambda b: (b.oi4_z > 1.5) & (b.ret_z.abs() < 0.5),
}
CONFIRMS = {
    "-": lambda b: np.ones(len(b), bool),
    "20-bar breakout up": lambda b: b.brk_up,
    "20-bar breakdown": lambda b: b.brk_dn,
    "strong up bar": lambda b: b.ret_z > 1,
    "strong down bar": lambda b: b.ret_z < -1,
    "buyers lead": lambda b: b.d_z > 0.5,
    "sellers lead": lambda b: b.d_z < -0.5,
    "close near bar high": lambda b: b.pos_in_bar > 0.75,
    "close near bar low": lambda b: b.pos_in_bar < 0.25,
}
FILTERS = {
    "-": lambda b: np.ones(len(b), bool),
    "4h trend up": lambda b: b.trend4 == 1,
    "4h trend down": lambda b: b.trend4 == 0,
    "trending (not choppy)": lambda b: b.er > 0.35,
    "choppy": lambda b: b.er < 0.2,
    "high volatility": lambda b: b.natr_rel > 1.3,
    "low volatility": lambda b: b.natr_rel < 0.8,
}


# ---------------------------------------------------------------- fast trade engine

@njit(cache=True)
def trade_table(o, h, l, c, atr, cumF, tps, sls, holds, dirs, cost):
    E = len(tps)
    n = len(o)
    R = np.full((E, n), np.nan, np.float32)
    X = np.zeros((E, n), np.int32)
    for e in range(E):
        tp = tps[e]; sl = sls[e]; hold = holds[e]; d = dirs[e]
        for i in range(n - 1):
            a = atr[i]
            if not (a > 0):
                continue
            ent = o[i + 1]
            if d == 1:
                tpp = ent + tp * a; slp = ent - sl * a
            else:
                tpp = ent - tp * a; slp = ent + sl * a
            last = min(i + hold, n - 1)
            px = c[last]; kx = last
            for k in range(i + 1, last + 1):
                hit = False
                if d == 1:
                    if k > i + 1 and o[k] <= slp:
                        px = o[k]; hit = True
                    elif k > i + 1 and o[k] >= tpp:
                        px = o[k]; hit = True
                    elif l[k] <= slp:
                        px = slp; hit = True
                    elif h[k] >= tpp:
                        px = tpp; hit = True
                else:
                    if k > i + 1 and o[k] >= slp:
                        px = o[k]; hit = True
                    elif k > i + 1 and o[k] <= tpp:
                        px = o[k]; hit = True
                    elif h[k] >= slp:
                        px = slp; hit = True
                    elif l[k] <= tpp:
                        px = tpp; hit = True
                if hit:
                    kx = k
                    break
            fund = cumF[kx] - cumF[i]
            if not np.isfinite(fund):
                fund = 0.0
            R[e, i] = d * (px / ent - 1.0) - cost - d * fund
            X[e, i] = kx
    return R, X


@njit(cache=True)
def run_rule(idx, R, X, eids, split, out):
    # out[j, bucket, stat]: n, sum, sumsq, wins, gross win, gross loss
    for j in range(len(eids)):
        e = eids[j]
        nf = -1
        for i in idx:
            if i <= nf:
                continue
            r = R[e, i]
            if not np.isfinite(r):
                continue
            x = X[e, i]
            nf = x
            if x < split:
                bk = 0
            elif i + 1 >= split:
                bk = 1
            else:
                continue  # straddles the split: dropped so train never sees test prices
            out[j, bk, 0] += 1
            out[j, bk, 1] += r
            out[j, bk, 2] += r * r
            if r > 0:
                out[j, bk, 3] += 1
                out[j, bk, 4] += r
            else:
                out[j, bk, 5] += r


# ---------------------------------------------------------------- search

def stats_from(a: np.ndarray) -> dict:
    n, s, ss, w, gp, gl = a
    mean = s / n if n else np.nan
    var = (ss / n - mean * mean) * n / (n - 1) if n > 1 else np.nan
    sd = math.sqrt(var) if var and var > 0 else np.nan
    return {"n": int(n), "mean": mean, "win": w / n if n else np.nan,
            "pf": gp / -gl if gl < 0 else (np.inf if gp > 0 else np.nan),
            "t": mean / (sd / math.sqrt(n)) if n > 1 and sd and sd > 0 else np.nan}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data")
    ap.add_argument("--out", default="reports")
    ap.add_argument("--finalists", type=int, default=30)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    t0 = time.time()
    syms = sorted(p[:-4] for p in os.listdir(a.data) if p.endswith(".npz"))
    raw = {s: load(os.path.join(a.data, s + ".npz")) for s in syms}
    print("coins:", syms, flush=True)

    dirs_all = np.array([1] * len(EXITS) + [-1] * len(EXITS), np.int64)
    tps = np.array([e[0] for e in EXITS] * 2); sls = np.array([e[1] for e in EXITS] * 2)
    holds = np.array([e[2] for e in EXITS] * 2, np.int64)
    eids = {1: np.arange(len(EXITS), dtype=np.int64), -1: np.arange(len(EXITS), 2 * len(EXITS), dtype=np.int64)}
    sets = list(itertools.product(TRIGGERS, CONFIRMS, FILTERS))
    nE = len(EXITS)
    rows = []
    frames = {}
    for tf in TFS:
        res = np.zeros((len(sets), 2, nE, len(syms), 2, 6))
        for ci, s in enumerate(syms):
            b = features(raw[s], tf, trend_4h(raw[s]))
            split = int(np.searchsorted(b["t"].to_numpy(), TRAIN_END.value // 10**6))
            frames[(tf, s)] = (b, split)
            R, X = trade_table(*(b[x].to_numpy(np.float64) for x in ["o", "h", "l", "c", "atr", "cumF"]),
                               tps, sls, holds, dirs_all, COST)
            frames[(tf, s)] = (b, split, R, X)
            valid = b.valid.to_numpy()
            T = {k: np.asarray(f(b), bool) & valid for k, f in TRIGGERS.items()}
            C = {k: np.asarray(f(b), bool) for k, f in CONFIRMS.items()}
            F = {k: np.asarray(f(b), bool) for k, f in FILTERS.items()}
            si = 0
            for tk in TRIGGERS:
                for ck in CONFIRMS:
                    tc = T[tk] & C[ck]
                    if not tc.any():
                        si += len(FILTERS)
                        continue
                    for fk in FILTERS:
                        idx = np.flatnonzero(tc & F[fk]).astype(np.int64)
                        if len(idx):
                            for di, dsign in enumerate((1, -1)):
                                run_rule(idx, R, X, eids[dsign], split, res[si, di, :, ci])
                        si += 1
            cov = {k: round(float(np.isfinite(b[k]).mean()), 2) for k in ["oi_z", "top_lvl_z", "glob_lvl_z", "fund_z", "d_z"]}
            print(f"{tf} {s} bars={len(b)} filled={cov} done {time.time()-t0:.0f}s", flush=True)
        # pool across coins
        pooled = res.sum(axis=3)  # sets, dir, exit, bucket, stat
        n = pooled[..., 0]
        mean = np.divide(pooled[..., 1], n, out=np.full_like(n, np.nan), where=n > 0)
        var = np.divide(pooled[..., 2], n, out=np.full_like(n, np.nan), where=n > 0) - mean ** 2
        sd = np.sqrt(np.clip(var * n / np.maximum(n - 1, 1), 0, None))
        with np.errstate(divide="ignore", invalid="ignore"):
            tstat = mean / (sd / np.sqrt(np.maximum(n, 1)))
        win = np.divide(pooled[..., 3], n, out=np.full_like(n, np.nan), where=n > 0)
        pf = np.divide(pooled[..., 4], -pooled[..., 5], out=np.full_like(n, np.nan), where=pooled[..., 5] < 0)
        cn = res[..., 0]
        cmean = np.divide(res[..., 1], cn, out=np.full_like(cn, np.nan), where=cn > 0)
        active = (cn >= 5).sum(axis=3)  # sets, dir, exit, bucket
        cpos = ((cn >= 5) & (cmean > 0)).sum(axis=3)
        for si, (tk, ck, fk) in enumerate(sets):
            for di, dname in enumerate(("long", "short")):
                for ei, (tp, sl, hd) in enumerate(EXITS):
                    if n[si, di, ei, 0] == 0 and n[si, di, ei, 1] == 0:
                        continue
                    rows.append((tf, dname, tk, ck, fk, tp, sl, hd,
                                 *(v[si, di, ei, bk] for bk in (0, 1)
                                   for v in (n, mean, win, pf, tstat, active, cpos, sd / np.sqrt(np.maximum(n, 1))))))
        print(f"{tf} pooled, rules so far {len(rows)}", flush=True)

    cols = ["tf", "dir", "trigger", "confirm", "filter", "tp_atr", "sl_atr", "hold_bars"]
    for bk in ("tr", "te"):
        cols += [f"{x}_{bk}" for x in ("n", "mean", "win", "pf", "t", "coins_active", "coins_pos", "se")]
    df = pd.DataFrame(rows, columns=cols)
    n_tested = len(sets) * 2 * nE * len(TFS)
    print("rules tested:", n_tested, "with trades:", len(df), flush=True)

    # ---------------- baseline: same timeframe, direction and exit, but entering on every bar.
    # The market fell a lot in some months, so plain shorts look good; an edge must beat this baseline.
    bkey = ["tf", "dir", "tp_atr", "sl_atr", "hold_bars"]
    base = df[(df.trigger == "any bar (no trigger)") & (df.confirm == "-") & (df["filter"] == "-")]
    df = df.merge(base[bkey + ["mean_tr", "mean_te"]].rename(columns={"mean_tr": "base_tr", "mean_te": "base_te"}),
                  on=bkey, how="left")
    df["edge_tr"] = df.mean_tr - df.base_tr
    df["edge_te"] = df.mean_te - df.base_te
    df["edge_t_tr"] = df.edge_tr / df.se_tr
    df.to_csv(os.path.join(a.out, "all_rules.csv.gz"), index=False, float_format="%.6g")

    # ---------------- pre-set selection on TRAIN only
    min_coins = min(8, math.ceil(0.5 * len(syms)))
    elig = df[(df.n_tr >= 150) & (df.coins_active_tr >= min_coins) & (df.mean_tr > 0) & (df.pf_tr > 1.1)
              & (df.coins_pos_tr >= 0.6 * df.coins_active_tr)].copy()
    elig = elig[(elig.edge_tr > 0) & (elig.trigger != "any bar (no trigger)")]
    elig = elig.sort_values("edge_t_tr", ascending=False)
    fin = elig.drop_duplicates(["tf", "dir", "trigger", "confirm", "filter"]).head(a.finalists)
    # high win-rate list (also train-only pick)
    hw = elig[elig.win_tr >= 0.6].sort_values(["win_tr", "edge_t_tr"], ascending=False)
    hw = hw.drop_duplicates(["tf", "dir", "trigger", "confirm", "filter"]).head(15)

    # ---------------- luck check over all rules: does train rank predict test?
    both = df[(df.n_tr >= 100) & (df.n_te >= 30)]
    rank_corr = float(both.edge_tr.rank().corr(both.edge_te.rank())) if len(both) > 10 else float("nan")
    top1 = both[both.edge_t_tr >= both.edge_t_tr.quantile(0.99)]
    luck = {"rules_with_trades_in_both": int(len(both)), "rank_corr_train_vs_test": rank_corr,
            "share_profitable_test_all": float((both.mean_te > 0).mean()),
            "share_profitable_test_top1pct_train": float((top1.mean_te > 0).mean()),
            "median_test_mean_top1pct_train": float(top1.mean_te.median()),
            "median_test_mean_all": float(both.mean_te.median()),
            "share_beat_baseline_test_top1pct_train": float((top1.edge_te > 0).mean()),
            "share_beat_baseline_test_all": float((both.edge_te > 0).mean())}

    # ---------------- detailed test check for finalists
    def detail(r, sel_set):
        eidx = EXITS.index((r.tp_atr, r.sl_atr, r.hold_bars)) + (0 if r.dir == "long" else nE)
        trades = []
        for s in syms:
            b, split, R, X = frames[(r.tf, s)]
            sig = (np.asarray(TRIGGERS[r.trigger](b), bool) & np.asarray(CONFIRMS[r.confirm](b), bool)
                   & np.asarray(FILTERS[r["filter"]](b), bool) & b.valid.to_numpy())
            nf = -1
            for i in np.flatnonzero(sig):
                if i <= nf or not np.isfinite(R[eidx, i]):
                    continue
                nf = X[eidx, i]
                if i + 1 >= split:
                    trades.append((s, int(b.t.iloc[i + 1]), int(b["T"].iloc[X[eidx, i]]), float(R[eidx, i])))
        t = pd.DataFrame(trades, columns=["coin", "entry", "exit", "r"])
        out = {"n": len(t)}
        if len(t) == 0:
            return out, t
        t["day"] = pd.to_datetime(t.entry, unit="ms").dt.floor("D")
        t["month"] = pd.to_datetime(t.entry, unit="ms").dt.to_period("M").astype(str)
        t["x"] = t.r - r.base_te  # return above the every-bar baseline
        days = pd.date_range(TRAIN_END, t.day.max(), freq="D")
        xdaily = (t.groupby("day").x.sum() / len(syms)).reindex(days, fill_value=0.0)
        daily = (t.groupby("day").r.sum() / len(syms)).reindex(days, fill_value=0.0)
        eq = daily.cumsum()
        out.update({"mean": t.r.mean(), "win": (t.r > 0).mean(),
                    "pf": t.r[t.r > 0].sum() / -t.r[t.r <= 0].sum() if (t.r <= 0).any() else np.inf,
                    "t_daily": daily.mean() / daily.std() * math.sqrt(len(daily)) if daily.std() > 0 else np.nan,
                    "edge": t.x.mean(),
                    "t_edge_daily": xdaily.mean() / xdaily.std() * math.sqrt(len(xdaily)) if xdaily.std() > 0 else np.nan,
                    "account_return": float(eq.iloc[-1]), "max_dd": float((eq - eq.cummax()).min()),
                    "months_pos": f"{int((t.groupby('month').r.sum() > 0).sum())}/{t.month.nunique()}",
                    "coins_pos": f"{int((t.groupby('coin').r.mean() > 0).sum())}/{t.coin.nunique()}"})
        return out, t

    det = []
    for _, r in pd.concat([fin.assign(list="best by train edge"), hw.assign(list="best train win rate")]).iterrows():
        o, _ = detail(r, None)
        det.append({**{k: r[k] for k in ["list", "tf", "dir", "trigger", "confirm", "filter", "tp_atr", "sl_atr",
                                         "hold_bars", "n_tr", "mean_tr", "win_tr", "pf_tr", "t_tr",
                                         "base_tr", "edge_tr", "edge_t_tr", "base_te"]},
                    **{f"test_{k}": v for k, v in o.items()}})
    det = pd.DataFrame(det)
    for col in ["test_n", "test_mean", "test_pf", "test_t_daily", "test_edge", "test_t_edge_daily"]:
        if col not in det:
            det[col] = np.nan
    # Holm correction on daily-clustered one-sided p over the finalists of the main list
    from math import erf, sqrt
    p = det["test_t_edge_daily"].apply(lambda x: 0.5 * (1 - erf(x / sqrt(2))) if np.isfinite(x) else 1.0)
    det["test_p_one_sided"] = p
    m = len(det)
    order = np.argsort(p.to_numpy())
    holm = np.ones(m)
    run = 0.0
    for rank, j in enumerate(order):
        run = max(run, min(1.0, (m - rank) * p.iloc[j]))
        holm[j] = run
    det["test_p_holm"] = holm
    det["held_up"] = ((det.test_n >= 30) & (det.test_mean > 0) & (det.test_pf > 1) & (det.test_edge > 0)
                      & (det.test_p_holm < 0.05))
    det.to_csv(os.path.join(a.out, "finalists.csv"), index=False, float_format="%.6g")

    # buy & hold in test period, per coin
    bh = {}
    for s in syms:
        b, split, _, _ = frames[("1h", s)]
        if split < len(b) - 1:
            bh[s] = float(b.c.iloc[-1] / b.o.iloc[split] - 1)
    base = df[(df.trigger == "any bar (no trigger)") & (df.confirm == "-") & (df["filter"] == "-")]
    summary = {"coins": syms, "rules_tested": n_tested, "rules_with_trades": len(df),
               "train": f"start .. {TRAIN_END.date()}", "test": f"{TRAIN_END.date()} .. end",
               "cost_round_trip": COST, "eligible_on_train": int(len(elig)), "luck_check": luck,
               "buy_hold_test_avg": float(np.mean(list(bh.values()))) if bh else None, "buy_hold_test": bh,
               "random_entry_test_mean_best": float(base.mean_te.max()) if len(base) else None,
               "random_entry_test_mean_median": float(base.mean_te.median()) if len(base) else None,
               "held_up": int(det.held_up.sum()), "minutes": round((time.time() - t0) / 60, 1)}
    with open(os.path.join(a.out, "summary.json"), "w") as fh:
        json.dump(summary, fh, indent=1, default=str)
    print(json.dumps(summary, indent=1, default=str))
    with pd.option_context("display.width", 250, "display.max_columns", 40):
        print(det.to_string())


if __name__ == "__main__":
    main()
