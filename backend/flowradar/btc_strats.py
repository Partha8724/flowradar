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

    loss_tr = [x["profit"] for x in tr if x["profit"] <= 0]
    out = {
        "trades": len(tr),
        "win_rate": round(len(wins) / len(tr), 4) if tr else None,
        # a high win rate means little if the losses are much bigger than the wins: show both sides
        "avg_win": round(gains / len(wins), 4) if wins else None,
        "avg_loss": round(-sum(loss_tr) / len(loss_tr), 4) if loss_tr else None,
        "avg_trade": round(sum(x["profit"] for x in tr) / len(tr), 4) if tr else None,
        "dollar_became": round(r.equity[-1][1], 4) if r.equity else None,
        "max_drawdown": round(dd(r.equity), 4),
        "profit_factor": round(gains / losses, 3) if losses > 0 else None,
        "hold_became": round(r.hold[-1][1], 4) if r.hold else None,
        "hold_max_drawdown": round(dd(r.hold), 4),
        "from": r.equity[0][0] if r.equity else None,
        "to": r.equity[-1][0] if r.equity else None,
    }
    out["split"] = split(r)
    return out


RECENT_DAYS = 730  # "last 2 years"


def _at(curve: list[tuple[int, float]], t: int) -> float | None:
    """Value of a curve at the last point at or before time t."""
    v = None
    for a, b in curve:
        if a > t:
            break
        v = b
    return v


def split(r: Result) -> dict | None:
    """The same test cut in two: the older years, and the last 2 years. The settings were chosen by looking at the whole
    history, so the recent part shows whether the strategy still worked lately, not only long ago."""
    if not r.equity or not r.hold:
        return None
    end = r.equity[-1][0]
    cut = end - RECENT_DAYS * 86_400_000
    if r.equity[0][0] >= cut:
        return None  # less than 2 years of data: nothing to split
    out = {"cut": cut}
    for name, t0, t1 in (("older", r.equity[0][0], cut), ("recent", cut, end)):
        trs = [x for x in r.trades if t0 <= x["entry_time"] < t1] if name == "older" else [x for x in r.trades if x["entry_time"] >= t0]
        e0, e1 = _at(r.equity, t0), _at(r.equity, t1)
        h0, h1 = _at(r.hold, t0), _at(r.hold, t1)
        w = [x for x in trs if x["profit"] > 0]
        out[name] = {
            "trades": len(trs), "win_rate": round(len(w) / len(trs), 4) if trs else None,
            "avg_trade": round(sum(x["profit"] for x in trs) / len(trs), 4) if trs else None,
            "change": round(e1 / e0 - 1, 4) if e0 and e1 else None,  # what the strategy's money did in this part
            "hold_change": round(h1 / h0 - 1, 4) if h0 and h1 else None,  # what just holding did in the same time
        }
    return out


def downsample(curve: list[tuple[int, float]], n: int = 600) -> list[list[float]]:
    if len(curve) <= n:
        return [[a, round(b, 6)] for a, b in curve]
    step = len(curve) / n
    out = [curve[int(k * step)] for k in range(n)] + [curve[-1]]
    return [[a, round(b, 6)] for a, b in out]


# ---------------------------------------------------------------------------------------------------------------
# Live service: the same 10 strategies on ANY spot coin (USDT pairs).
# - The board: the top coins by volume (plus BTC) are kept up to date all the time.
# - Any other coin is calculated the first time someone opens it, then kept fresh while people look at it.
# - History is saved per coin on disk; only recently used coins keep their candles in memory (small servers).
# ---------------------------------------------------------------------------------------------------------------
import asyncio  # noqa: E402
import json  # noqa: E402
import logging  # noqa: E402
import re  # noqa: E402
import time  # noqa: E402
from pathlib import Path  # noqa: E402
from .candles import CandleFeed

log = logging.getLogger("strategies")
TF_MS = {"1d": 86_400_000, "4h": 14_400_000}
HISTORY_START_MS = 1_483_228_800_000  # 2017-01-01 UTC (each coin's history starts when Binance listed it)
BOARD_SIZE = 20  # top coins by 24h volume kept fresh for the board
FORGET_AFTER_SEC = 3600  # coins off the board that nobody opened for an hour are removed from memory completely
KEEP_IN_MEMORY_SEC = 900  # candles of a coin nobody looked at for 15 minutes are dropped from memory (kept on disk)
SYMBOL_RE = re.compile(r"^[A-Z0-9]{2,20}USDT$")


class Coin:
    def __init__(self, symbol: str) -> None:
        self.symbol = symbol
        self.candles: dict[str, list[list[float]]] | None = None
        self.results: dict[str, Result] = {}
        self.summary: dict[str, dict] = {}
        self.updated = 0
        self.used = 0.0
        self.error = ""
        self.lock = asyncio.Lock()
        self.info: dict[str, dict] = {}
        self.source = ""  # where the newest candles came from: binance / okx / gate / coinbase


class StrategyHub:
    def __init__(self, rest, data_dir: str | Path, symbols_fn=None, feed=None) -> None:  # type: ignore[no-untyped-def]
        self.rest = rest  # BinanceREST for spot
        self.feed = feed or CandleFeed(rest)  # Binance, then OKX and Gate.io when Binance says no
        self.source = ""
        self.dir = Path(data_dir)
        self.cdir = self.dir / "candles"
        self.symbols_fn = symbols_fn or (lambda: {})  # () -> {symbol: SymbolInfo} of the live spot list
        self.strats = defaults()
        self.coins: dict[str, Coin] = {}
        self.error = ""
        self._load_params()

    # ---------- settings (shared by every coin) ----------
    def _params_file(self) -> Path:
        return self.dir / "btc_strats_params.json"

    def _load_params(self) -> None:
        try:
            saved = json.loads(self._params_file().read_text())
            for k, p in saved.items():
                if k in self.strats:
                    self.strats[k]["params"] = clean_params(self.strats[k]["type"], p, self.strats[k]["params"])
        except (OSError, ValueError):
            pass

    def set_params(self, key: str, new: dict | None) -> dict:
        s = self.strats[key]
        default = next(x for x in STRATEGIES if x["key"] == key)["params"]
        s["params"] = dict(default) if new is None else clean_params(s["type"], new, s["params"])
        saved = {k: v["params"] for k, v in self.strats.items() if v["params"] != next(x for x in STRATEGIES if x["key"] == k)["params"]}
        self.dir.mkdir(parents=True, exist_ok=True)
        self._params_file().write_text(json.dumps(saved))
        for c in self.coins.values():  # recalculated on the next look / refresh
            c.updated = 0
            c.results.pop(key, None)
            c.summary.pop(key, None)
        return s["params"]

    # ---------- which coins ----------
    def valid(self, symbol: str) -> bool:
        syms = self.symbols_fn() or {}
        return bool(SYMBOL_RE.match(symbol)) and (not syms or symbol in syms)

    def board_symbols(self) -> list[str]:
        syms = self.symbols_fn() or {}
        top = sorted((s for s in syms if s.endswith("USDT")), key=lambda s: -float(getattr(syms[s], "quote_volume_24h", 0) or 0))
        out = ["BTCUSDT"] + [s for s in top if s != "BTCUSDT"]
        return out[:BOARD_SIZE]

    def coin_list(self) -> list[dict]:
        syms = self.symbols_fn() or {}
        rows = sorted((s for s in syms if s.endswith("USDT")), key=lambda s: -float(getattr(syms[s], "quote_volume_24h", 0) or 0))
        return [{"symbol": s, "base": getattr(syms[s], "base", s[:-4])} for s in rows]

    # ---------- data ----------
    def _file(self, symbol: str, tf: str) -> Path:
        return self.cdir / f"{symbol}_{tf}.json"

    async def _fetch(self, symbol: str, tf: str, start_ms: int) -> list[list[float]]:
        """Closed candles since start_ms: [t, o, h, l, c, base volume]. Binance first, then the backup exchanges."""
        if start_ms + TF_MS[tf] > time.time() * 1000 - TF_MS[tf]:
            return []  # nothing new can have closed yet
        rows = await self.feed.klines(symbol, tf, start_ms=start_ms)
        self.source = self.feed.last_source
        return [[int(r[0]), r[1], r[2], r[3], r[4], r[5]] for r in rows]

    def _load_candles(self, c: Coin) -> None:
        if c.candles is None:
            c.candles = {}
            for tf in TF_MS:
                try:
                    c.candles[tf] = json.loads(self._file(c.symbol, tf).read_text())
                except (OSError, ValueError):
                    c.candles[tf] = []

    async def _refresh_coin(self, c: Coin) -> bool:
        """Download what is missing for one coin. True when a new candle closed."""
        self._load_candles(c)
        assert c.candles is not None
        changed = False
        for tf in TF_MS:
            cs = c.candles[tf]
            new = await self._fetch(c.symbol, tf, cs[-1][0] + 1 if cs else HISTORY_START_MS)
            if new:
                c.source = self.feed.last_source
                have = {x[0] for x in cs}
                cs.extend(x for x in new if x[0] not in have)
                cs.sort(key=lambda x: x[0])
                changed = True
                try:
                    self.cdir.mkdir(parents=True, exist_ok=True)
                    self._file(c.symbol, tf).write_text(json.dumps(cs))
                except OSError:
                    pass
        return changed

    def _compute(self, c: Coin) -> None:
        assert c.candles is not None
        for k, s in self.strats.items():
            cs = c.candles[s["tf"]]
            if len(cs) < 3:
                continue
            r = run(cs, s)
            c.summary[k] = stats(r)
            # keep only what the pages show: the curves at chart size and the latest signal (full curves of every
            # coin would not fit a 512 MB server)
            r.equity = [tuple(x) for x in downsample(r.equity)]
            r.hold = [tuple(x) for x in downsample(r.hold)]
            r.events = r.events[-1:]
            c.results[k] = r
        c.info = {tf: {"candles": len(cs), "from": cs[0][0] if cs else None, "to": cs[-1][0] if cs else None} for tf, cs in c.candles.items()}
        c.updated = int(time.time() * 1000)

    async def ensure(self, symbol: str, touch: bool = True) -> Coin:
        """Make sure a coin is downloaded and calculated (first look can take a few seconds)."""
        c = self.coins.get(symbol)
        if c is None:
            c = self.coins[symbol] = Coin(symbol)
        if touch:
            c.used = time.time()
        async with c.lock:
            try:
                if await self._refresh_coin(c) or not c.updated or not c.results:
                    self._compute(c)
                c.error = ""
                self.error = ""
            except Exception as e:
                c.error = f"Price history is not reachable right now from Binance or the backup exchanges ({str(e)[:120]})"
                self.error = c.error
                log.warning("strategies %s: %s", symbol, e)
            if time.time() - c.used > KEEP_IN_MEMORY_SEC:
                c.candles = None  # results stay; candles are on disk
        return c

    async def candles_for(self, symbol: str, tf: str) -> list[list[float]] | None:
        """The coin's closed candles for a visitor's own test, or None while they are still downloading."""
        c = self.start_loading(symbol)
        if not c.updated:
            return None
        async with c.lock:
            from_disk = c.candles is None
            if from_disk:
                await asyncio.to_thread(self._load_candles, c)
            assert c.candles is not None
            rows = list(c.candles[tf])
            if from_disk:
                c.candles = None  # not kept: many visitors on many coins must not fill a small server
        if not rows:  # the saved file is gone: download again
            c.updated = 0
            self.start_loading(symbol)
            return None
        return rows

    def start_loading(self, symbol: str) -> Coin:
        c = self.coins.get(symbol)
        if c is None:
            c = self.coins[symbol] = Coin(symbol)
        c.used = time.time()
        if not c.updated and not c.lock.locked():
            asyncio.get_running_loop().create_task(self.ensure(symbol))
        return c

    async def loop(self) -> None:
        await asyncio.sleep(5)
        while True:
            want = list(dict.fromkeys(self.board_symbols() + [s for s, c in self.coins.items() if time.time() - c.used < KEEP_IN_MEMORY_SEC]))
            for sym in want or ["BTCUSDT"]:
                await self.ensure(sym, touch=False)  # Binance busy: the backup exchanges are used
                await asyncio.sleep(3)
            board = set(self.board_symbols())
            for sym, c in list(self.coins.items()):  # free memory of coins nobody is looking at
                if c.lock.locked():
                    continue
                if c.candles is not None and time.time() - c.used > KEEP_IN_MEMORY_SEC:
                    c.candles = None
                if sym not in board and time.time() - c.used > FORGET_AFTER_SEC:
                    del self.coins[sym]  # opened once long ago: rebuilt from the saved candles if someone opens it again
            await asyncio.sleep(300)

    # ---------- views ----------
    def _base(self, c: Coin, k: str) -> dict:
        s = self.strats[k]
        r = c.results.get(k)
        return {"key": k, "name": s["name"], "group": s["group"], "tf": s["tf"], "type": s["type"], "type_name": TYPE_NAMES[s["type"]],
                "params": s["params"], "stats": c.summary.get(k), "status": r.status if r else None}

    def view(self, symbol: str) -> dict:
        c = self.coins.get(symbol) or Coin(symbol)
        return {"symbol": symbol, "loading": not c.updated, "data": c.info, "error": c.error, "updated": c.updated, "source": c.source,
                "costs": {"fee": FEE, "slippage": SLIP}, "strategies": [self._base(c, k) for k in self.strats]}

    def detail(self, symbol: str, k: str) -> dict:
        c = self.coins.get(symbol) or Coin(symbol)
        r = c.results.get(k)
        d = self._base(c, k)
        d.update(symbol=symbol, loading=not c.updated, ranges={p: RANGES[p] for p in self.strats[k]["params"]},
                 defaults=next(x for x in STRATEGIES if x["key"] == k)["params"],
                 equity=downsample(r.equity) if r else [], hold=downsample(r.hold) if r else [],
                 trades=list(reversed(r.trades)) if r else [], error=c.error)
        return d

    def board(self) -> dict:
        """Every board coin: each strategy's status (in trade / flat, profit) and its backtest summary."""
        rows = []
        for sym in self.board_symbols():
            c = self.coins.get(sym)
            if not c or not c.updated:
                rows.append({"symbol": sym, "loading": True})
                continue
            cells = {}
            for k in self.strats:
                r, st = c.results.get(k), c.summary.get(k)
                if not r:
                    continue
                cells[k] = {"in_trade": r.status.get("in_trade"), "profit": r.status.get("profit"), "signal": r.status.get("latest_signal"),
                            "win_rate": st["win_rate"] if st else None, "became": st["dollar_became"] if st else None, "trades": st["trades"] if st else 0}
            rows.append({"symbol": sym, "loading": False, "cells": cells, "since": (c.info.get("1d") or {}).get("from")})
        # the settings were picked on Bitcoin: how many of the board coins does each strategy make money on?
        reach: dict[str, dict] = {}
        for k in self.strats:
            done = [c.summary.get(k) for c in (self.coins.get(sym) for sym in self.board_symbols()) if c and c.updated and c.summary.get(k)]
            reach[k] = {"coins": len(done), "profit": sum(1 for st in done if (st["dollar_became"] or 0) > 1),
                        "beat_hold": sum(1 for st in done if (st["dollar_became"] or 0) > (st["hold_became"] or 0))}
        return {"strategies": [{"key": k, "name": s["name"], "group": s["group"], "tf": s["tf"], "reach": reach[k]} for k, s in self.strats.items()],
                "coins": rows, "error": self.error}


# kept for older imports
BTCStrategies = StrategyHub
