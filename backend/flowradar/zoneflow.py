"""How much is trading inside a price zone right now.

The server already remembers every second of the last hour for each tracked coin (first, highest and lowest price, money bought and
sold, number of trades). A second's trades are counted in a zone by the share of that second's price range that lies inside it, so a
second on the edge is split and never counted twice. Futures prices are shifted to the spot price first, because the two markets
trade a little apart and a zone is drawn on the spot chart.

Exchanges publish trades, not people: one person can make many trades, so this never claims a number of traders."""
from __future__ import annotations

import re
import time
from typing import Any

WINDOWS = {"1m": 60, "5m": 300, "1h": 3600}
BARS, BAR_SEC = 30, 120  # the small history chart: the last hour in 2-minute steps
MAX_ZONES = 16
NEW_VISIT_SEC = 60  # away for a minute = the next touch is a new visit


def parse_zones(raw: str) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for part in (raw or "").split(",")[:MAX_ZONES]:
        m = re.fullmatch(r"(\d{1,12}(?:\.\d{1,12})?)-(\d{1,12}(?:\.\d{1,12})?)", part.strip())
        if not m:
            raise ValueError("Bad zone.")
        lo, hi = float(m[1]), float(m[2])
        if not 0 < lo < hi:
            raise ValueError("Bad zone.")
        out.append((lo, hi))
    if not out:
        raise ValueError("No zones.")
    return out


def _share(lo: float, hi: float, a: float, b: float) -> float:
    """How much of the price range a..b lies inside lo..hi (0 to 1)."""
    if b <= a:
        return 1.0 if lo <= a <= hi else 0.0
    return max(0.0, min(hi, b) - max(lo, a)) / (b - a)


def zone_stats(flow: Any, zones: list[tuple[float, float]], now: int, scale: float = 1.0) -> list[dict]:
    """flow = a SymbolFlow. scale turns this market's prices into the zone's prices."""
    out = [{"win": {k: [0.0, 0.0, 0.0, 0.0, 0.0] for k in WINDOWS}, "bars": [[0.0, 0.0] for _ in range(BARS)], "whales": 0.0, "visits": 0, "seconds": 0, "last": 0}
           for _ in zones]
    first = now - 3600
    edge_lo, edge_hi = min(z[0] for z in zones), max(z[1] for z in zones)
    for b in list(flow.windows["1h"].buckets):  # seconds since the start, and minutes from Binance before it
        sec, n = b.sec, b.trades
        if sec <= first or n <= 0 or b.high <= 0:
            continue
        lo, hi = b.low * scale, b.high * scale
        if hi < edge_lo or lo > edge_hi:
            continue
        age, buy, sell, whales = now - sec, b.buy_q, b.sell_q, b.whale_buys + b.whale_sells
        bar = min(BARS - 1, max(0, BARS - 1 - age // BAR_SEC))
        for (zlo, zhi), o in zip(zones, out):
            s = _share(zlo, zhi, lo, hi)
            if s <= 0:
                continue
            for k, w in WINDOWS.items():
                if age < w:
                    t = o["win"][k]
                    t[0] += n * s
                    t[1] += buy * s
                    t[2] += sell * s
                    t[3 if b.buys >= 0 else 4] += (b.buys if b.buys >= 0 else n) * s
            o["bars"][bar][0] += buy * s
            o["bars"][bar][1] += sell * s
            o["whales"] += whales * s
            if sec - o["last"] > NEW_VISIT_SEC:
                o["visits"] += 1
            o["last"] = sec
            o["seconds"] += 1
    return out


def waiting(book: Any, zones: list[tuple[float, float]], scale: float = 1.0) -> list[list[float] | None]:
    """Money in buy and sell orders waiting inside each zone; None where the order book we hold does not reach that far."""
    if book is None or not book.synced or not book.bids or not book.asks:
        return [None] * len(zones)
    lo, hi = min(book.bids) * scale, max(book.asks) * scale
    out: list[list[float] | None] = []
    for a, b in zones:
        if a < lo or b > hi:
            out.append(None)
            continue
        out.append([sum(p * q for p, q in book.bids.items() if a <= p * scale <= b), sum(p * q for p, q in book.asks.items() if a <= p * scale <= b)])
    return out


def build(collectors: dict, symbol: str, zones: list[tuple[float, float]], now: int | None = None) -> dict | None:
    """Spot and futures together, with each market's part. None when the coin is not tracked."""
    now = int(time.time()) if now is None else now
    flows = {m: c.flows.get(symbol) for m, c in collectors.items()}
    flows = {m: f for m, f in flows.items() if f is not None and f.last_price > 0}
    if not flows:
        return None
    ref = flows.get("spot") or next(iter(flows.values()))
    total = [{"win": {k: {"trades": 0, "buys": 0, "unknown": 0, "buy": 0, "sell": 0} for k in WINDOWS}, "bars": [[0, 0] for _ in range(BARS)], "whales": 0, "visits": 0,
              "last": None, "markets": {}, "wait": None} for _ in zones]
    for m, f in flows.items():
        scale = ref.last_price / f.last_price
        if not 0.97 < scale < 1.03:
            scale = 1.0  # one price is old: never shift by a wrong amount
        stats = zone_stats(f, zones, now, scale)
        books = getattr(collectors[m], "books", None)
        rest = waiting(books.books.get(symbol) if books else None, zones, scale)
        for t, s, w in zip(total, stats, rest):
            for k, (n, buy, sell, buys, unknown) in s["win"].items():
                x = t["win"][k]
                x["trades"], x["buy"], x["sell"] = round(x["trades"] + n), round(x["buy"] + buy), round(x["sell"] + sell)
                x["buys"], x["unknown"] = x["buys"] + buys, x["unknown"] + unknown
            for i, (buy, sell) in enumerate(s["bars"]):
                t["bars"][i] = [round(t["bars"][i][0] + buy), round(t["bars"][i][1] + sell)]
            t["whales"] = round(t["whales"] + s["whales"])
            t["markets"][m] = round(sum(s["win"]["1h"][1:3]))
            if f is ref:
                t["visits"] = s["visits"]
            if s["last"]:
                t["last"] = max(t["last"] or 0, s["last"])
            if w is not None:
                t["wait"] = [round((t["wait"] or [0, 0])[0] + w[0]), round((t["wait"] or [0, 0])[1] + w[1])]
    for t in total:
        for x in t["win"].values():  # buys and sells only when every trade in the window is known
            known = x.pop("unknown") < 0.5
            buys = min(x["trades"], round(x.pop("buys")))
            x["buys"], x["sells"] = (buys, x["trades"] - buys) if known else (None, None)
    since = max(now - 3600, int(min(f.data_since for f in flows.values())))
    return {"symbol": symbol, "price": ref.last_price, "minutes": max(1, min(60, round((now - since) / 60))), "now": now * 1000,
            "zones": [{"lo": a, "hi": b, "inside": a <= ref.last_price <= b, **t} for (a, b), t in zip(zones, total)]}
