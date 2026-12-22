"""Signal audit: why do the Signals page setups lose, and which ones (if any) hold up after a clean-up?

Replays the live rules (flowradar.signals.detect, one signal per side per coin every 6 hours) on real Binance
1-hour candles of the busiest USDT coins, the same way the live server picks them (stablecoins in STABLE_BASES are
left out, nothing else), and scores each signal like the public record (target 1 before the stop within 48 hours,
else the close after 48 hours; 0.1% fee + 0.05% slippage on entry and on exit).

Rule sets, fixed BEFORE looking at any result:
  today        - the live rules as they are
  clean coins  - also skip coins that are pegged to a price (stablecoins the list misses) and tokenized stocks
  clean + room - also skip signals whose stop is so close that the round-trip costs are more than 25% of the risk
                 (stop at least 1.2% away)

Decision rule, also fixed in advance: a setup stays live only if, under "clean + room", its average % per trade
after costs is above zero in BOTH the development months and the held-out months, with at least 30 held-out trades.
Every other setup is paused (its past record stays public).

With --record FILE (the JSON of /api/signals/record) it also splits the live record the same way and checks the hash
chain for forks.

Usage: python tools/signal_audit.py [--days 540] [--coins 30] [--record live-record.json]
Writes reports/signal-audit.md and reports/signal-audit.json.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from backtest_signals import candles, get, setups, stats, table  # noqa: E402
from flowradar.record import chain_hash, decide, returns  # noqa: E402
from flowradar.signals import COST, SETUP_NAMES, MIN_RISK, is_pegged  # noqa: E402
from flowradar.universe import STABLE_BASES, is_stock_token  # noqa: E402

H = 3_600_000


def busiest(n: int) -> tuple[list[str], dict[str, str]]:
    """The live server's spot pick: busiest USDT pairs, only STABLE_BASES and leveraged tokens left out."""
    rows = get("/api/v3/ticker/24hr", {"type": "MINI"})
    out = []
    for r in sorted(rows, key=lambda r: -float(r.get("quoteVolume") or 0)):
        s = r["symbol"]
        if not s.endswith("USDT"):
            continue
        base = s[:-4]
        if base in STABLE_BASES or (base.endswith(("UP", "DOWN", "BULL", "BEAR")) and len(base) > 4):
            continue
        out.append(s)
        if len(out) >= n:
            break
    return out, {s: s[:-4] for s in out}


def info_fields(syms: list[str]) -> dict[str, dict]:
    """exchangeInfo for the chosen coins minus the filters (to see how Binance marks tokenized stocks)."""
    try:
        d = get("/api/v3/exchangeInfo", {"symbols": json.dumps(syms, separators=(",", ":"))})
        return {s["symbol"]: {k: v for k, v in s.items() if k not in ("filters", "orderTypes")} for s in d.get("symbols", [])}
    except Exception as e:  # noqa: BLE001
        return {"error": {"msg": str(e)[:200]}}


def clean_coin(sym: str, cs: list[list[float]], t: int) -> bool:
    return not is_stock_token(sym[:-4]) and not is_pegged(cs, t)


def roomy(s) -> bool:
    return abs(s.entry - s.sl) / s.entry >= MIN_RISK


VARIANTS = {
    "today": lambda sym, cs, s: True,
    "clean coins": lambda sym, cs, s: clean_coin(sym, cs, s.t),
    "clean + room": lambda sym, cs, s: clean_coin(sym, cs, s.t) and roomy(s),
}


def score(sym: str, cs: list[list[float]], found: list, keep) -> list[dict]:
    out, last = [], {}
    for s in found:
        if not keep(sym, cs, s):
            continue
        if s.t - last.get(s.side, -99) < 6:
            continue
        last[s.side] = s.t
        d = decide(cs, s.t, s.side, s.entry, s.sl, s.tp1)
        if d is None:
            continue
        res, k, px = d
        pct, r = returns(s.side, s.entry, s.sl, px)
        out.append({"symbol": sym, "time": cs[s.t][0], "exit_time": cs[k][0], "side": s.side, "kind": s.kind, "result": res,
                    "pct": pct, "r": r, "risk_pct": round(abs(s.entry - s.sl) / s.entry * 100, 3)})
    return out


def _one(item):
    sym, cs = item
    found = setups(cs)
    return sym, {name: score(sym, cs, found, keep) for name, keep in VARIANTS.items()}


# ---------------------------------------------------------------- the live record
def record_audit(path: str) -> tuple[list[str], dict]:
    d = json.loads(Path(path).read_text())
    rows = sorted(d.get("rows", []), key=lambda r: r["published"])
    lines = ["## The live public record", "",
             f"Read from the live site: {d.get('total')} signals since {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime(d['since'] / 1000))}, "
             f"{d.get('closed')} closed. The site's own check says the hash chain is {'intact' if d.get('chain_ok') else 'BROKEN'}.", ""]
    # forks: rows that point to the same previous hash, or to a hash that is not the row before them
    by_prev: dict[str, list[dict]] = {}
    for r in rows:
        by_prev.setdefault(r["prev_hash"], []).append(r)
    forks = {p: rs for p, rs in by_prev.items() if len(rs) > 1}
    bad_hash = [r["key"] for r in rows if chain_hash(r["prev_hash"], r) != r["hash"]]
    keys: dict[str, int] = {}
    for r in rows:
        keys[r["key"]] = keys.get(r["key"], 0) + 1
    dupes = {k: n for k, n in keys.items() if n > 1}
    lines += [f"- Rows whose own hash does not match their content: {len(bad_hash)}.",
              f"- Places where two rows claim the same previous row (the chain forks): {len(forks)}, "
              f"involving {sum(len(v) for v in forks.values())} rows.",
              f"- The same signal written twice: {len(dupes)}.", ""]
    if forks:
        lines += ["Fork times (UTC): " + ", ".join(sorted({time.strftime('%d %b %H:%M', time.gmtime(min(r['published'] for r in v) / 1000))
                                                         for v in forks.values()})), ""]
    closed = [r for r in rows if r["result"] in ("win", "loss", "expired")]

    def grp(r: dict) -> str:
        base = r["symbol"][:-4]
        if base in STABLE_BASES or base in ("U",):
            return "pegged"
        if is_stock_token(base):
            return "stock token"
        if abs(r["entry"] - r["sl"]) / r["entry"] < MIN_RISK:
            return "stop under 1.2%"
        return "kept"

    groups: dict[str, list[dict]] = {}
    for r in closed:
        groups.setdefault(grp(r), []).append(r)

    def st(rs: list[dict]) -> dict:
        n = len(rs)
        if not n:
            return {"n": 0}
        return {"n": n, "wins": sum(r["result"] == "win" for r in rs),
                "avg_pct": round(sum(r["ret_pct"] for r in rs) / n, 3), "avg_r": round(sum(r["r"] for r in rs) / n, 3),
                "median_pct": round(sorted(r["ret_pct"] for r in rs)[n // 2], 3)}

    lines += ["| Group | Closed | Won | Avg % after costs | Median % | Avg R |", "|---|---:|---:|---:|---:|---:|"]
    out = {"forks": len(forks), "bad_hash": len(bad_hash), "dupes": len(dupes), "groups": {}}
    for g in ("pegged", "stock token", "stop under 1.2%", "kept"):
        s = st(groups.get(g, []))
        out["groups"][g] = s
        if s["n"]:
            lines.append(f"| {g} | {s['n']} | {s['wins']} | {s['avg_pct']:+.3f}% | {s['median_pct']:+.3f}% | {s['avg_r']:+.3f} |")
    kept = groups.get("kept", [])
    lines += ["", "Kept group by setup:", "", "| Setup | Closed | Won | Avg % | Median % | Avg R |", "|---|---:|---:|---:|---:|---:|"]
    for k, name in SETUP_NAMES.items():
        s = st([r for r in kept if r["kind"] == k])
        out["groups"]["kept " + k] = s
        if s["n"]:
            lines.append(f"| {name} | {s['n']} | {s['wins']} | {s['avg_pct']:+.3f}% | {s['median_pct']:+.3f}% | {s['avg_r']:+.3f} |")
    syms = sorted({r["symbol"] for r in closed})
    per = {s: st([r for r in closed if r["symbol"] == s]) for s in syms}
    lines += ["", "By coin (closed, avg %): " + ", ".join(f"{s} {v['n']} {v['avg_pct']:+.2f}%" for s, v in
                                                       sorted(per.items(), key=lambda x: -x[1]['n'])), ""]
    out["per_coin"] = per
    return lines, out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=540)
    ap.add_argument("--coins", type=int, default=30)
    ap.add_argument("--dev-share", type=float, default=2 / 3)
    ap.add_argument("--record", default="")
    args = ap.parse_args()
    end = int(time.time() * 1000) // H * H
    start = end - args.days * 24 * H
    split = start + int((end - start) * args.dev_share)
    coins, _ = busiest(args.coins)
    print("coins:", ", ".join(coins), flush=True)
    info = info_fields(coins)
    data = {}
    for s in coins:
        cs = candles(s, start, end)
        print(f"{s}: {len(cs)} candles{' (stock token)' if is_stock_token(s[:-4]) else ''}", flush=True)
        if len(cs) >= 24 * 60:
            data[s] = cs
    trades: dict[str, list[dict]] = {name: [] for name in VARIANTS}
    with ProcessPoolExecutor() as pool:
        for sym, per in pool.map(_one, data.items()):
            for name, rows in per.items():
                trades[name] += rows
            print(f"{sym}: {len(per['today'])} today / {len(per['clean + room'])} clean + room", flush=True)

    in_dev = lambda x: x["exit_time"] < split  # noqa: E731
    in_held = lambda x: x["time"] >= split  # noqa: E731
    dev = {k: stats([x for x in v if in_dev(x)]) for k, v in trades.items()}
    held = {k: stats([x for x in v if in_held(x)]) for k, v in trades.items()}
    kinds = list(SETUP_NAMES)
    per_kind = {}
    for v in VARIANTS:
        per_kind[v] = {"dev": {k: stats([x for x in trades[v] if x["kind"] == k and in_dev(x)]) for k in kinds},
                       "held": {k: stats([x for x in trades[v] if x["kind"] == k and in_held(x)]) for k in kinds}}
    keep = []
    for k in kinds:
        d, h = per_kind["clean + room"]["dev"][k], per_kind["clean + room"]["held"][k]
        if d.get("n", 0) and h.get("n", 0) >= 30 and d["avg_pct"] > 0 and h["avg_pct"] > 0:
            keep.append(k)
    # what the excluded coins and tight stops did (today's rules), to see where the losses come from
    today = trades["today"]
    parts = {
        "pegged coins": [x for x in today if x["symbol"][:-4] in STABLE_BASES or x["symbol"] == "UUSDT"],
        "stock tokens": [x for x in today if is_stock_token(x["symbol"][:-4])],
        "stop under 1.2%": [x for x in today if x["risk_pct"] < MIN_RISK * 100],
        "stop 1.2% or more": [x for x in today if x["risk_pct"] >= MIN_RISK * 100],
    }
    fmt = lambda ms: time.strftime("%Y-%m-%d", time.gmtime(ms / 1000))  # noqa: E731
    stock_like = {s: v for s, v in info.items() if is_stock_token(s[:-4]) or s in ("UUSDT",)}
    lines = [
        "# Signal audit", "",
        f"{len(data)} of the {len(coins)} busiest Binance USDT coins today had 60+ days of 1-hour candles, "
        f"{fmt(start)} to {fmt(end)}. Development: to {fmt(split)}. Held-out: from {fmt(split)}.",
        "Costs: 0.1% fee + 0.05% slippage on entry and on exit. R = result / distance to the stop.",
        f"Coins: {', '.join(coins)}", "",
        *table("All setups, development", dev),
        *table("All setups, held-out", held),
        *table("Today's rules: where the results come from (whole period)", {k: stats(v) for k, v in parts.items()}),
    ]
    for v in VARIANTS:
        lines += table(f"{v}: by setup, development", {SETUP_NAMES[k]: s for k, s in per_kind[v]["dev"].items()})
        lines += table(f"{v}: by setup, held-out", {SETUP_NAMES[k]: s for k, s in per_kind[v]["held"].items()})
    lines += [f"**Setups that pass the decision rule (clean + room, above zero after costs in both periods, 30+ held-out "
              f"trades): {', '.join(SETUP_NAMES[k] for k in keep) or 'none'}.**", ""]
    rec_out = None
    if args.record and Path(args.record).exists():
        try:
            rl, rec_out = record_audit(args.record)
            lines += rl
        except Exception as e:  # noqa: BLE001
            lines += [f"(live record could not be read: {e})", ""]
    lines += ["## exchangeInfo of stock-like coins", "", "```", json.dumps(stock_like, indent=1)[:4000], "```", "",
              "Caveats: coins are today's busiest, so coins that faded are missing. Signals on different coins at the same "
              "hour move together, so the 95% ranges are too narrow. Several rule sets were compared, so a narrow pass "
              "can still be luck."]
    report = "\n".join(lines)
    print(report, flush=True)
    out = ROOT.parent / "reports"
    out.mkdir(exist_ok=True)
    (out / "signal-audit.md").write_text(report)
    (out / "signal-audit.json").write_text(json.dumps({"coins": coins, "start": start, "split": split, "end": end, "dev": dev,
                                                       "held": held, "per_kind": per_kind, "keep": keep, "record": rec_out,
                                                       "info": info}, indent=1, default=str))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(report + "\n")


if __name__ == "__main__":
    main()
