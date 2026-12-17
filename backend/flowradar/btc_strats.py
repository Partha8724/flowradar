"""Ten BTC strategies (long only), calculated on closed candles only.

Shared rules
- SMA(n): average close of the last n candles including this one.
- HighestHigh(n) / LowestLow(n): of the n candles BEFORE this one (this one not included).
- Buy at the close of the signal candle, sell at the close of the exit candle. One position, 100% of the amount.
- Fresh signal: buy only when the entry condition is true on this candle and false on the previous one. After
  an exit, no new buy until the entry condition has been false at least once (on the exit candle or later).
- Costs: 0.1% fee + 0.05% slippage on every buy and every sell.
- profit (for the exit rules) = close / entry_price - 1, entry_price = the close of the buy candle.

Types
- A "Trend + Target"      FAST, SLOW, TP, SL
- B "Breakout + Target"   LOOK, TREND, TP, SL
- C "Trend + Lock + Trail" FAST, SLOW, TP, LOCK, TRAIL, SL
- D "Donchian Breakout"   ENTRY, EXIT
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field

FEE, SLIP = 0.001, 0.0005
COST = FEE + SLIP  # per side

# allowed ranges for editable settings
RANGES = {"FAST": (2, 400), "SLOW": (3, 800), "LOOK": (2, 400), "TREND": (2, 800), "ENTRY": (2, 1000), "EXIT": (2, 1000),
          "TP": (0.002, 2.0), "SL": (0.005, 0.9), "LOCK": (0.0, 1.0), "TRAIL": (0.005, 0.9)}

STRATEGIES: list[dict] = [
    {"key": "b1", "name": "Trend 20/200, TP 4%, SL 15%", "group": "High win rate", "tf": "1d", "type": "A", "params": {"FAST": 20, "SLOW": 200, "TP": 0.04, "SL": 0.15}},
    {"key": "b2", "name": "Breakout 20 / MA200, TP 4%, SL 15%", "group": "High win rate", "tf": "1d", "type": "B", "params": {"LOOK": 20, "TREND": 200, "TP": 0.04, "SL": 0.15}},
    {"key": "b3", "name": "Trend 20/200, TP 6%, SL 15%", "group": "High win rate", "tf": "1d", "type": "A", "params": {"FAST": 20, "SLOW": 200, "TP": 0.06, "SL": 0.15}},
    {"key": "b4", "name": "Trend 20/50, TP 2%, SL 15%", "group": "High win rate", "tf": "1d", "type": "A", "params": {"FAST": 20, "SLOW": 50, "TP": 0.02, "SL": 0.15}},
    {"key": "b5", "name": "Breakout 20 / MA100, TP 2%, SL 15%", "group": "High win rate", "tf": "1d", "type": "B", "params": {"LOOK": 20, "TREND": 100, "TP": 0.02, "SL": 0.15}},
    {"key": "b6", "name": "Trend 20/200, TP 4%, SL 10%", "group": "High win rate", "tf": "1d", "type": "A", "params": {"FAST": 20, "SLOW": 200, "TP": 0.04, "SL": 0.10}},
    {"key": "b7", "name": "Trend 20/200, Lock & Trail 20%", "group": "Balanced", "tf": "1d", "type": "C", "params": {"FAST": 20, "SLOW": 200, "TP": 0.04, "LOCK": 0.03, "TRAIL": 0.20, "SL": 0.15}},
    {"key": "b8", "name": "Trend 20/200, Lock & Trail 12%", "group": "Balanced", "tf": "1d", "type": "C", "params": {"FAST": 20, "SLOW": 200, "TP": 0.04, "LOCK": 0.03, "TRAIL": 0.12, "SL": 0.15}},
    {"key": "b9", "name": "4H Trend 20/200, Lock 2%, Trail 8%", "group": "Big profit", "tf": "4h", "type": "C", "params": {"FAST": 20, "SLOW": 200, "TP": 0.04, "LOCK": 0.02, "TRAIL": 0.08, "SL": 0.15}},
    {"key": "b10", "name": "4H Donchian 150/75", "group": "Big profit", "tf": "4h", "type": "D", "params": {"ENTRY": 150, "EXIT": 75}},
]
TYPE_NAMES = {"A": "Trend + Target", "B": "Breakout + Target", "C": "Trend + Lock + Trail", "D": "Donchian Breakout"}


def defaults() -> dict[str, dict]:
    return {s["key"]: copy.deepcopy(s) for s in STRATEGIES}


def clean_params(stype: str, new: dict, old: dict) -> dict:
    """Validate edited settings: same keys as the type, numbers inside RANGES, integer lengths, FAST < SLOW."""
    out = dict(old)
    for k, v in new.items():
        if k not in old:
            raise ValueError(f"Unknown setting {k}")
        lo, hi = RANGES[k]
        try:
            v = float(v)
        except (TypeError, ValueError):
            raise ValueError(f"{k} must be a number") from None
        if not lo <= v <= hi:
            raise ValueError(f"{k} must be between {lo} and {hi}")
        out[k] = int(v) if k in ("FAST", "SLOW", "LOOK", "TREND", "ENTRY", "EXIT") else v
    if stype in ("A", "C") and out["FAST"] >= out["SLOW"]:
        raise ValueError("FAST must be smaller than SLOW")
    return out


@dataclass
class Result:
    trades: list[dict] = field(default_factory=list)
    equity: list[tuple[int, float]] = field(default_factory=list)  # (time ms, $1 grows to)
    hold: list[tuple[int, float]] = field(default_factory=list)  # buy & hold, same period, same costs once
    events: list[dict] = field(default_factory=list)  # every buy / sell, newest last
    status: dict = field(default_factory=dict)


def _sma(close: list[float], i: int, n: int) -> float | None:
    if i + 1 < n:
        return None
    return sum(close[i - n + 1: i + 1]) / n


def _hh(high: list[float], i: int, n: int) -> float | None:
    return max(high[i - n: i]) if i >= n else None


def _ll(low: list[float], i: int, n: int) -> float | None:
    return min(low[i - n: i]) if i >= n else None


def run(candles: list[list[float]], s: dict) -> Result:
    """candles: CLOSED candles [open_time_ms, open, high, low, close, ...], oldest first."""
    t = s["type"]
    p = s["params"]
    T = [int(c[0]) for c in candles]
    H = [float(c[2]) for c in candles]
    L = [float(c[3]) for c in candles]
    C = [float(c[4]) for c in candles]
    n = len(C)

    # running sums make the SMAs fast enough for 20k 4-hour candles
    pref = [0.0]
    for x in C:
        pref.append(pref[-1] + x)

    def sma(i: int, k: int) -> float | None:
        return (pref[i + 1] - pref[i + 1 - k]) / k if i + 1 >= k else None

    def entry_cond(i: int) -> bool | None:
        if t in ("A", "C"):
            f, sl_, fp, sp = sma(i, p["FAST"]), sma(i, p["SLOW"]), sma(i - 1, p["FAST"]) if i else None, sma(i - 1, p["SLOW"]) if i else None
            hh = _hh(H, i, p["FAST"])
            if None in (f, sl_, fp, sp, hh):
                return None
            return (f > sl_ and fp <= sp) or (f > sl_ and C[i] > hh)
        if t == "B":
            hh, m = _hh(H, i, p["LOOK"]), sma(i, p["TREND"])
            if hh is None or m is None:
                return None
            return C[i] > hh and C[i] > m
        hh = _hh(H, i, p["ENTRY"])
        return None if hh is None else C[i] > hh

    res = Result()
    eq = 1.0  # cash when flat
    pos = None  # {"i", "price", "eq_in", "locked", "peak"}
    blocked = False  # after an exit: wait for the entry condition to be false once
    prev = None
    start_close = C[0] if n else 0.0
    for i in range(n):
        cond = entry_cond(i)
        exited = False
        if pos is not None:
            price = pos["price"]
            profit = C[i] / price - 1
            reason = None
            if t in ("A", "B"):
                if profit >= p["TP"]:
                    reason = "Take profit"
                elif profit <= -p["SL"]:
                    reason = "Stop loss"
                elif t == "A" and sma(i, p["FAST"]) < sma(i, p["SLOW"]):  # type: ignore[operator]
                    reason = "Trend exit"
                elif t == "B" and C[i] < sma(i, p["TREND"]):  # type: ignore[operator]
                    reason = "Trend exit"
            elif t == "C":
                if not pos["locked"] and profit >= p["TP"]:
                    pos["locked"], pos["peak"] = True, C[i]
                if pos["locked"]:
                    pos["peak"] = max(pos["peak"], C[i])
                    stop_level = max(price * (1 + p["LOCK"]), pos["peak"] * (1 - p["TRAIL"]))
                    pos["stop"] = stop_level
                    if C[i] <= stop_level:
                        reason = "Trailing stop"
                elif profit <= -p["SL"]:
                    reason = "Stop loss"
                if reason is None and sma(i, p["FAST"]) < sma(i, p["SLOW"]):  # type: ignore[operator]
                    reason = "Trend exit"
            else:  # D
                ll = _ll(L, i, p["EXIT"])
                if ll is not None and C[i] < ll:
                    reason = "Channel exit"
            if reason:
                gross = C[i] / price
                net = gross * (1 - COST) / (1 + COST)
                eq = pos["eq_in"] * net
                tr = {"entry_time": T[pos["i"]], "entry_price": price, "exit_time": T[i], "exit_price": C[i],
                      "profit": round(net - 1, 6), "reason": reason, "bars": i - pos["i"]}
                res.trades.append(tr)
                res.events.append({"time": T[i], "kind": "SELL", "reason": reason, "price": C[i]})
                pos, blocked, exited = None, True, True
        if pos is None and not exited:
            if blocked and cond is False:
                blocked = False
            elif not blocked and cond and prev is False:
                pos = {"i": i, "price": C[i], "eq_in": eq, "locked": False, "peak": C[i], "stop": None}
                res.events.append({"time": T[i], "kind": "BUY", "reason": "Buy", "price": C[i]})
        elif exited and cond is False:
            blocked = False
        # mark to market: a position is worth what selling it now would bring
        v = pos["eq_in"] * C[i] / pos["price"] / (1 + COST) * (1 - COST) if pos else eq
        if pos and i == pos["i"]:
            v = pos["eq_in"] / (1 + COST) * (1 - COST)
        res.equity.append((T[i], v))
        res.hold.append((T[i], C[i] / start_close / (1 + COST) * (1 - COST) if start_close else 1.0))
        prev = cond

    # live status from the last closed candle
    st: dict = {"in_trade": pos is not None, "last_close": C[-1] if n else None, "last_time": T[-1] if n else None}
    if pos is not None:
        price = pos["price"]
        st.update(entry_time=T[pos["i"]], entry_price=price, profit=round(C[-1] / price - 1, 6))
        if t in ("A", "B"):
            st.update(take_profit=price * (1 + p["TP"]), stop_loss=price * (1 - p["SL"]))
        elif t == "C":
            if pos["locked"]:
                st.update(locked=True, lock_pct=p["LOCK"], stop_level=pos["stop"])
            else:
                st.update(locked=False, take_profit=price * (1 + p["TP"]), stop_loss=price * (1 - p["SL"]))
        else:
            ll = _ll(L, n, p["EXIT"]) if n > p["EXIT"] else None  # next candle's exit level (this candle included)
            st.update(channel_exit=ll)
    st["latest_signal"] = res.events[-1] if res.events else None
    res.status = st
    return res


def stats(r: Result) -> dict:
    tr = r.trades
    wins = [x for x in tr if x["profit"] > 0]
    gains = sum(x["profit"] for x in tr if x["profit"] > 0)
    losses = -sum(x["profit"] for x in tr if x["profit"] <= 0)

    def dd(curve: list[tuple[int, float]]) -> float:
        peak, m = 0.0, 0.0
        for _, v in curve:
            peak = max(peak, v)
            m = min(m, v / peak - 1 if peak else 0.0)
        return m

    return {
        "trades": len(tr),
        "win_rate": round(len(wins) / len(tr), 4) if tr else None,
        "dollar_became": round(r.equity[-1][1], 4) if r.equity else None,
        "max_drawdown": round(dd(r.equity), 4),
        "profit_factor": round(gains / losses, 3) if losses > 0 else None,
        "hold_became": round(r.hold[-1][1], 4) if r.hold else None,
        "hold_max_drawdown": round(dd(r.hold), 4),
        "from": r.equity[0][0] if r.equity else None,
        "to": r.equity[-1][0] if r.equity else None,
    }


def downsample(curve: list[tuple[int, float]], n: int = 600) -> list[list[float]]:
    if len(curve) <= n:
        return [[a, round(b, 6)] for a, b in curve]
    step = len(curve) / n
    out = [curve[int(k * step)] for k in range(n)] + [curve[-1]]
    return [[a, round(b, 6)] for a, b in out]


# ---------------------------------------------------------------------------------------------------------------
# Live service: BTCUSDT history from Binance, kept up to date, strategies recalculated when a candle closes.
# ---------------------------------------------------------------------------------------------------------------
import asyncio  # noqa: E402
import json  # noqa: E402
import logging  # noqa: E402
import time  # noqa: E402
from pathlib import Path  # noqa: E402

log = logging.getLogger("btc_strats")
TF_MS = {"1d": 86_400_000, "4h": 14_400_000}
HISTORY_START_MS = 1_483_228_800_000  # 2017-01-01 UTC (Binance BTCUSDT starts in August 2017)


class BTCStrategies:
    def __init__(self, rest, data_dir: str | Path, symbol: str = "BTCUSDT") -> None:  # type: ignore[no-untyped-def]
        self.rest = rest  # BinanceREST for spot
        self.dir = Path(data_dir)
        self.symbol = symbol
        self.candles: dict[str, list[list[float]]] = {"1d": [], "4h": []}
        self.strats = defaults()
        self.results: dict[str, Result] = {}
        self.summary: dict[str, dict] = {}
        self.error = ""
        self.updated = 0
        self._load()

    # ---------- settings ----------
    def _params_file(self) -> Path:
        return self.dir / "btc_strats_params.json"

    def _load(self) -> None:
        try:
            saved = json.loads(self._params_file().read_text())
            for k, p in saved.items():
                if k in self.strats:
                    self.strats[k]["params"] = clean_params(self.strats[k]["type"], p, self.strats[k]["params"])
        except (OSError, ValueError):
            pass
        for tf in TF_MS:
            try:
                self.candles[tf] = json.loads((self.dir / f"btc_{tf}.json").read_text())
            except (OSError, ValueError):
                pass

    def set_params(self, key: str, new: dict | None) -> dict:
        s = self.strats[key]
        default = next(x for x in STRATEGIES if x["key"] == key)["params"]
        s["params"] = dict(default) if new is None else clean_params(s["type"], new, s["params"])
        saved = {k: v["params"] for k, v in self.strats.items() if v["params"] != next(x for x in STRATEGIES if x["key"] == k)["params"]}
        self.dir.mkdir(parents=True, exist_ok=True)
        self._params_file().write_text(json.dumps(saved))
        self.compute(only=key)
        return s["params"]

    # ---------- data ----------
    async def _fetch(self, tf: str, start_ms: int) -> list[list[float]]:
        out: list[list[float]] = []
        now = time.time() * 1000
        t = start_ms
        while True:
            rows = await self.rest.get("/api/v3/klines", {"symbol": self.symbol, "interval": tf, "startTime": t, "limit": 1000}, retries=3)
            if not rows:
                break
            for r in rows:
                if int(r[0]) >= t and int(r[0]) + TF_MS[tf] <= now:  # closed candles only, nothing older than asked
                    out.append([int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5])])
            last = int(rows[-1][0])
            if len(rows) < 1000 or last + 1 <= t:  # the end, or a source that ignores startTime: stop, never loop
                break
            t = last + 1
            await asyncio.sleep(0.25)
        return out

    async def refresh(self) -> bool:
        """Download what is missing. Returns True when a new candle closed."""
        changed = False
        for tf in TF_MS:
            cs = self.candles[tf]
            start = cs[-1][0] + 1 if cs else HISTORY_START_MS
            new = await self._fetch(tf, start)
            if new:
                have = {c[0] for c in cs}
                cs.extend(c for c in new if c[0] not in have)
                cs.sort(key=lambda c: c[0])
                changed = True
                try:
                    self.dir.mkdir(parents=True, exist_ok=True)
                    (self.dir / f"btc_{tf}.json").write_text(json.dumps(cs))
                except OSError:
                    pass
        return changed

    def compute(self, only: str | None = None) -> None:
        for k, s in self.strats.items():
            if only and k != only:
                continue
            cs = self.candles[s["tf"]]
            if len(cs) < 50:
                continue
            r = run(cs, s)
            self.results[k] = r
            self.summary[k] = stats(r)
        self.updated = int(time.time() * 1000)

    async def loop(self) -> None:
        if self.candles["1d"] and self.candles["4h"]:
            self.compute()
        while True:
            try:
                if await self.refresh() or not self.results:
                    self.compute()
                self.error = ""
            except Exception as e:
                self.error = f"Binance price history is not reachable from this server right now ({str(e)[:120]})"
                log.warning("btc strategies: %s", e)
            await asyncio.sleep(300)

    # ---------- views ----------
    def _base(self, k: str) -> dict:
        s = self.strats[k]
        r = self.results.get(k)
        return {"key": k, "name": s["name"], "group": s["group"], "tf": s["tf"], "type": s["type"], "type_name": TYPE_NAMES[s["type"]],
                "params": s["params"], "stats": self.summary.get(k), "status": r.status if r else None}

    def view(self) -> dict:
        info = {tf: {"candles": len(cs), "from": cs[0][0] if cs else None, "to": cs[-1][0] if cs else None} for tf, cs in self.candles.items()}
        return {"symbol": self.symbol, "data": info, "error": self.error, "updated": self.updated, "costs": {"fee": FEE, "slippage": SLIP},
                "strategies": [self._base(k) for k in self.strats]}

    def detail(self, k: str) -> dict:
        r = self.results.get(k)
        d = self._base(k)
        d.update(ranges={p: RANGES[p] for p in self.strats[k]["params"]}, defaults=next(x for x in STRATEGIES if x["key"] == k)["params"],
                 equity=downsample(r.equity) if r else [], hold=downsample(r.hold) if r else [],
                 trades=list(reversed(r.trades)) if r else [], error=self.error)
        return d
