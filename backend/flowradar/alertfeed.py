"""What the browser's alert rules need, for only the coins that have a rule: the live price, the 5-minute order-flow
signal, and the big trades and liquidations since the last check. The rules themselves live in the visitor's browser
(saved there, like the rest of the alert settings), which polls this every few seconds while FlowRadar is open."""
from __future__ import annotations

import re
from typing import Any, Callable, Iterable

MAX_SYMBOLS = 20
SYMBOL = re.compile(r"[A-Z0-9]{2,15}USDT")


def parse_symbols(raw: str) -> list[str]:
    out: list[str] = []
    for s in (raw or "").upper().split(","):
        s = s.strip()
        if s and not s.endswith("USDT"):
            s += "USDT"
        if SYMBOL.fullmatch(s) and s not in out:
            out.append(s)
    return out[:MAX_SYMBOLS]


def build_feed(symbols: list[str], since: int, now: int, prices: Callable[[str], dict], whales: Iterable[dict],
               liqs: Callable[[str, int], list[dict]]) -> dict:
    """prices(sym) -> {"price": float|None, "signal": str|None, "market": str|None};
    whales = recent whale trades (any coin); liqs(sym, since) -> real liquidations since then."""
    want = set(symbols)
    out: dict[str, Any] = {}
    for sym in symbols:
        p = prices(sym)
        out[sym] = {"price": p.get("price"), "signal": p.get("signal"), "market": p.get("market"), "whales": [], "liqs": []}
        if p.get("confirm"):
            out[sym]["confirm"] = p["confirm"]
    for w in whales:
        sym = w.get("symbol")
        if sym in want and int(w.get("time") or 0) > since:
            out[sym]["whales"].append({"time": w["time"], "side": w.get("side"), "usd": w.get("usd"), "price": w.get("price"),
                                       "market": w.get("market")})
    for sym in symbols:
        out[sym]["liqs"] = sorted(liqs(sym, since), key=lambda e: e["time"])[-50:]
        out[sym]["whales"] = out[sym]["whales"][-50:]
    return {"coins": out, "now": now}
