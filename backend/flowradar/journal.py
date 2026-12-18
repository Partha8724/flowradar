"""Trade journal built from your own Binance fills, with plain-language mistake flags.

Fills come from the key connected in this browser (demo or real): every futures fill of the last days, and spot
fills for the coins you hold plus the biggest coins. Fills are grouped into round trips per coin: a trip opens
when the position leaves zero and closes when it is back at zero (a flip closes one trip and opens the next).
In hedge mode the long and the short side of a coin are kept apart. A position already open when the window starts
(read from the account) is not a trip: fills that close it are skipped, because its entry price is unknown.
Profit uses the average entry price of the trip, minus the fees Binance charged. Nothing here is estimated.

Flags (each says what happened, not what you should do):
  revenge      opened within 15 minutes after a losing trip closed
  added_loser  added to a position while it was losing
  oversized    the biggest size of the trip was over twice your usual (median) size
  held_loser   a losing trip was held over twice as long as your usual winner
  fees         fees took more than half of the profit, or turned a small win into a loss
  busy_day     more than 15 trips opened that UTC day
"""
from __future__ import annotations

import statistics
from datetime import datetime, timezone

EPS = 1e-9
REVENGE_MS = 15 * 60_000

FLAG_TEXT = {
    "revenge": "Opened within 15 minutes of a losing trade",
    "added_loser": "Added to a losing position",
    "oversized": "Over twice your usual size",
    "held_loser": "Held a loser over twice as long as your usual winner",
    "fees": "Fees took most of the profit",
    "busy_day": "More than 15 trades that day",
}


def fee_usd(f: dict, prices: dict[str, float]) -> float:
    c = float(f.get("commission") or 0)
    a = str(f.get("commissionAsset") or "USDT").upper()
    if a in ("USDT", "USDC", "FDUSD", "BUSD"):
        return c
    base = f["symbol"].removesuffix("USDT")
    if a == base:
        return c * float(f["price"])
    return c * prices.get(a + "USDT", 0.0)


def _closes_older(f: dict, market: str) -> bool:
    """A fill that closes a position opened before the window we can read (skipped, its entry is unknown)."""
    if market == "spot":
        return not is_buy(f)
    return abs(float(f.get("realizedPnl") or 0)) > 0


def is_buy(f: dict) -> bool:
    if "isBuyer" in f:
        return bool(f["isBuyer"])
    if "buyer" in f:
        return bool(f["buyer"])
    return str(f.get("side", "")).upper() == "BUY"


def pos_key(f: dict) -> str:
    """The position a fill belongs to: the coin, or the coin and side in futures hedge mode."""
    ps = str(f.get("positionSide") or "").upper()
    return f"{f['symbol']}|{ps}" if ps in ("LONG", "SHORT") else f["symbol"]


def start_positions(fills: list[dict], now_pos: dict[str, float], market: str = "futures") -> dict[str, float]:
    """Each position when the window started: what it is now minus what the fills in the window changed.
    now_pos: signed amount now per pos_key (spot: coins held per symbol). A spot fee paid in the coin itself
    also lowers what you hold."""
    change: dict[str, float] = {}
    for f in fills:
        k = pos_key(f)
        q = float(f["qty"]) * (1 if is_buy(f) else -1)
        if market == "spot" and str(f.get("commissionAsset") or "").upper() == f["symbol"].removesuffix("USDT"):
            q -= float(f.get("commission") or 0)
        change[k] = change.get(k, 0.0) + q
    out = {}
    for k in set(change) | set(now_pos):
        v = float(now_pos.get(k, 0.0)) - change.get(k, 0.0)
        if market == "spot" or k.endswith("|LONG"):
            v = max(0.0, v)  # holdings can't go below zero; deposits or transfers can make the sum look like it
        elif k.endswith("|SHORT"):
            v = min(0.0, v)
        out[k] = 0.0 if abs(v) <= EPS * max(1.0, abs(float(now_pos.get(k, 0.0)))) else v
    return out


def build_trips(fills: list[dict], prices: dict[str, float] | None = None, market: str = "futures",
                start: dict[str, float] | None = None) -> list[dict]:
    """fills: Binance fills (symbol, isBuyer or side, price, qty, commission, commissionAsset, time), any order.
    start: the signed position per pos_key when the window started, if known (see start_positions)."""
    prices = prices or {}
    trips: list[dict] = []
    by_key: dict[str, list[dict]] = {}
    for f in fills:
        by_key.setdefault(pos_key(f), []).append(f)
    for key, fs in by_key.items():
        sym = fs[0]["symbol"]
        fs.sort(key=lambda f: (int(f["time"]), int(f.get("id") or 0)))
        if start is None:  # unknown: skip leading fills that look like they close an older position
            while fs and _closes_older(fs[0], market):
                fs = fs[1:]
        pre = float((start or {}).get(key, 0.0))  # the part of the position opened before the window
        pos = 0.0
        cur: dict | None = None
        for f in fs:
            buy = is_buy(f)
            px, qty, t = float(f["price"]), float(f["qty"]), int(f["time"])
            fee = fee_usd(f, prices)
            signed = qty if buy else -qty
            if abs(pre) > EPS and cur is None:
                if signed * pre < 0:  # closes some of the older position: no known entry, so no trip
                    q = min(abs(signed), abs(pre))
                    fee *= 1 - q / abs(signed)
                    pre += q if pre < 0 else -q
                    signed += q if signed < 0 else -q
                else:  # adds to the older position: still part of it
                    pre += signed
                    signed = 0.0
            while abs(signed) > EPS:
                if cur is None:
                    if market == "spot" and signed < 0:
                        break  # selling coins bought before the window: spot can't open a short
                    cur = {"symbol": sym, "side": "LONG" if signed > 0 else "SHORT", "opened": t, "closed": None,
                           "avg": px, "qty": 0.0, "max_usd": 0.0, "gross": 0.0, "fees": 0.0, "fills": 0, "added_loser": False}
                    trips.append(cur)
                d = 1 if cur["side"] == "LONG" else -1
                if signed * d > 0:  # opening or adding
                    if cur["qty"] > EPS and (px - cur["avg"]) * d < 0:
                        cur["added_loser"] = True
                    cur["avg"] = (cur["avg"] * cur["qty"] + px * abs(signed)) / (cur["qty"] + abs(signed))
                    cur["qty"] += abs(signed)
                    pos += signed
                    cur["max_usd"] = max(cur["max_usd"], cur["qty"] * cur["avg"])
                    cur["fees"] += fee
                    cur["fills"] += 1
                    fee, signed = 0.0, 0.0
                else:  # reducing: close what is open, a flip carries the rest into a new trip
                    q = min(abs(signed), cur["qty"])
                    cur["gross"] += (px - cur["avg"]) * q * d
                    part = q / abs(signed)
                    cur["fees"] += fee * part
                    fee *= 1 - part
                    cur["qty"] -= q
                    cur["fills"] += 1
                    pos += q * (1 if signed > 0 else -1)
                    signed -= q * (1 if signed > 0 else -1)
                    if cur["qty"] <= EPS * max(1.0, abs(pos)):
                        cur["closed"] = t
                        cur["exit"] = px
                        cur = None
                        pos = 0.0
    for tr in trips:
        tr["net"] = round(tr["gross"] - tr["fees"], 4)
        tr["gross"], tr["fees"] = round(tr["gross"], 4), round(tr["fees"], 4)
    trips.sort(key=lambda x: x["opened"])
    return trips


def flag(trips: list[dict]) -> list[dict]:
    closed = [t for t in trips if t["closed"]]
    sizes = [t["max_usd"] for t in trips if t["max_usd"] > 0]
    med_size = statistics.median(sizes) if len(sizes) >= 5 else None
    win_held = [t["closed"] - t["opened"] for t in closed if t["net"] > 0]
    med_win = statistics.median(win_held) if len(win_held) >= 3 else None
    per_day: dict[str, int] = {}
    for t in trips:
        per_day[_day(t["opened"])] = per_day.get(_day(t["opened"]), 0) + 1
    losses_closed = sorted((t["closed"] for t in closed if t["net"] < 0))
    for t in trips:
        f = []
        if any(0 <= t["opened"] - c <= REVENGE_MS for c in losses_closed):
            f.append("revenge")
        if t["added_loser"]:
            f.append("added_loser")
        if med_size and t["max_usd"] > 2 * med_size:
            f.append("oversized")
        if med_win and t["closed"] and t["net"] < 0 and t["closed"] - t["opened"] > 2 * med_win:
            f.append("held_loser")
        if t["closed"] and t["gross"] > 0 and (t["fees"] > 0.5 * t["gross"]):
            f.append("fees")
        if per_day[_day(t["opened"])] > 15:
            f.append("busy_day")
        t["flags"] = f
    return trips


def _day(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%d")


def summary(trips: list[dict]) -> dict:
    closed = [t for t in trips if t["closed"]]
    wins = [t for t in closed if t["net"] > 0]
    losses = [t for t in closed if t["net"] <= 0]
    counts: dict[str, int] = {}
    for t in trips:
        for k in t.get("flags", []):
            counts[k] = counts.get(k, 0) + 1
    flagged_net = sum(t["net"] for t in closed if t.get("flags"))
    return {
        "trips": len(trips), "closed": len(closed), "open": len(trips) - len(closed), "wins": len(wins), "losses": len(losses),
        "win_rate": round(len(wins) / len(closed), 3) if closed else None,
        "net_usd": round(sum(t["net"] for t in closed), 2), "fees_usd": round(sum(t["fees"] for t in trips), 2),
        "avg_win": round(sum(t["net"] for t in wins) / len(wins), 2) if wins else None,
        "avg_loss": round(sum(t["net"] for t in losses) / len(losses), 2) if losses else None,
        "flags": [{"key": k, "text": FLAG_TEXT[k], "count": n} for k, n in sorted(counts.items(), key=lambda x: -x[1])],
        "flagged_net_usd": round(flagged_net, 2),
    }


def journal(fills: list[dict], prices: dict[str, float] | None = None, market: str = "futures",
            start: dict[str, float] | None = None) -> dict:
    trips = flag(build_trips(fills, prices, market, start))
    out = [{**{k: t[k] for k in ("symbol", "side", "opened", "closed", "fills", "flags")},
            "entry": round(t["avg"], 8), "exit": t.get("exit"), "max_usd": round(t["max_usd"], 2),
            "gross": t["gross"], "fees": t["fees"], "net": t["net"]} for t in reversed(trips)]
    return {"summary": summary(trips), "trips": out[:300], "flag_text": FLAG_TEXT}
