"""Test rules: the 3 rules that came closest in the big rule search, run live with pretend money only.

Background (December 2026): about 245,000 "big money footprint" rules were tested on 15 coins and gold, on 2025 to
May 2026 data, then checked on June to November 2026 data they had never seen. None held up after the check for
luck. These 3 did best on the unseen months, but too few trades to rule out luck. The only fair way to find out is
to watch them on new data, so here they run live with pretend money, nothing else:

- Each rule is checked on every newly closed candle of its timeframe, exactly as tested (same inputs, same exits).
- Every signal goes into a public record the moment it appears, linked by a SHA-256 hash chain, and its result
  after costs (0.05% fee + 0.03% slippage each side, plus funding paid or received) is filled in once known.
- A paper bot with pretend money takes the signals, with risk control: 1% of the account at risk per trade,
  at most 5 trades open, one per coin, a 3% daily loss limit, a pause after 3 losses in a row and a 15% drawdown stop.
- No real order is ever placed, and no one's exchange key is used.

Data: Binance USD-M futures (prices, open interest, top-trader positions, funding); when Binance refuses this server
(HTTP 451/403), OKX's USDT perpetual for the same coin. OKX's top-trader numbers are OKX's own traders, so they are
a stand-in; each signal says which exchange its data came from.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

import aiohttp

from .risk import GateLimits, RiskGate, position_size

log = logging.getLogger("flowradar.testrules")

H = 3_600_000
STEP = {"1h": H, "4h": 4 * H}
WIN = {"1h": 720, "4h": 180}  # bars in the "normal" window used for z-scores (~30 days), as in the search
COST = 2 * (0.0005 + 0.0003)  # round trip: 0.05% fee + 0.03% slippage on entry and on exit
COINS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT", "BNBUSDT", "ADAUSDT", "LINKUSDT", "AVAXUSDT",
         "SUIUSDT", "LTCUSDT", "1000PEPEUSDT", "BCHUSDT", "DOTUSDT", "TRXUSDT", "XAUUSDT"]
GENESIS = "0" * 64
PAPER_CAPITAL = 10_000.0
PAPER_RISK = 0.01  # share of the paper account lost if a trade hits its stop
PAPER_LIMITS = GateLimits(daily_loss=0.03, loss_streak=3, streak_pause_sec=24 * 3600, max_dd=0.15, max_open=5, max_per_coin=1)
BINANCE = "https://fapi.binance.com"
OKX = "https://www.okx.com"


def base(sym: str) -> str:
    return sym.removesuffix("USDT").removeprefix("1000")


def okx_inst(sym: str) -> str:
    return f"{base(sym)}-USDT-SWAP"


@dataclass(frozen=True)
class Rule:
    key: str
    name: str
    tf: str
    side: str
    about: str
    tp_atr: float = 0.5
    sl_atr: float = 3.0
    hold: int = 24  # bars
    tested: dict = field(default_factory=dict)  # result on the unseen months (June-November 2026)


RULES: list[Rule] = [
    Rule("r1", "Negative funding dip in an uptrend", "4h", "SHORT",
         "On a 4-hour candle: funding is negative, the candle falls hard (over 1 normal move down) and price is still "
         "above its 50-candle average. Sell, target 0.5 ATR, stop 3 ATR, out after 4 days.",
         tested={"trades": 46, "win_rate": 0.91, "avg_pct": 0.55, "pf": 2.87, "months": "5 of 6", "coins": "11 of 13", "luck_p": 0.55}),
    Rule("r2", "Top traders turn long into a breakdown", "1h", "LONG",
         "On a 1-hour candle: top traders' long positions jump (over 2 normal moves in 4 hours) while price closes "
         "below its 20-candle low in a clean trend. Buy, target 0.5 ATR, stop 3 ATR, out after 1 day.",
         tested={"trades": 70, "win_rate": 0.90, "avg_pct": 0.20, "pf": 1.74, "months": "4 of 6", "coins": "11 of 15", "luck_p": 0.25}),
    Rule("r3", "Open interest flush in an uptrend", "4h", "SHORT",
         "On 4-hour candles: open interest drops sharply over 16 hours (over 2 normal moves) while price is above its "
         "50-candle average. Sell, target 0.5 ATR, stop 3 ATR, out after 4 days.",
         tested={"trades": 84, "win_rate": 0.87, "avg_pct": 0.46, "pf": 1.73, "months": "4 of 5", "coins": "11 of 16", "luck_p": None}),
]
BY_KEY = {r.key: r for r in RULES}


# ---------------------------------------------------------------- pure maths (same formulas as the search)
def _window(x: list[float | None], i: int, w: int) -> list[float]:
    return [v for v in x[max(0, i - w + 1):i + 1] if v is not None and math.isfinite(v)]


def _std(v: list[float]) -> float | None:
    if len(v) < 2:
        return None
    m = sum(v) / len(v)
    return math.sqrt(sum((a - m) ** 2 for a in v) / (len(v) - 1))


def z_at(x: list[float | None], i: int, w: int) -> float | None:
    """(x[i] - mean) / sample std over the last w values, needing at least w // 2 of them (pandas rolling)."""
    if i < 0 or i >= len(x) or x[i] is None:
        return None
    v = _window(x, i, w)
    s = _std(v)
    if len(v) < w // 2 or not s:
        return None
    return (x[i] - sum(v) / len(v)) / s  # type: ignore[operator]


def ret_z_at(c: list[float], i: int, w: int) -> float | None:
    """This candle's log return divided by the std of the last w log returns."""
    ret: list[float | None] = [None] + [math.log(c[k] / c[k - 1]) if c[k - 1] > 0 and c[k] > 0 else None for k in range(1, len(c))]
    v = _window(ret, i, w)
    s = _std(v)
    if ret[i] is None or len(v) < w // 2 or not s:
        return None
    return ret[i] / s  # type: ignore[operator]


def atr_at(h: list[float], l: list[float], c: list[float], i: int, n: int = 14) -> float | None:
    """Simple 14-candle average of the true range ending at candle i."""
    if i < n - 1:
        return None
    trs = [h[k] - l[k] if k == 0 else max(h[k] - l[k], abs(h[k] - c[k - 1]), abs(l[k] - c[k - 1])) for k in range(i - n + 1, i + 1)]
    return sum(trs) / n


def ema_up(c: list[float], i: int, span: int = 50) -> bool | None:
    """Close above its 50-candle EMA (no adjust). None while fewer than 50 candles."""
    if i < span:
        return None
    a = 2 / (span + 1)
    e = c[0]
    for k in range(1, i + 1):
        e = a * c[k] + (1 - a) * e
    return c[i] > e


def efficiency(c: list[float], i: int, n: int = 20) -> float | None:
    """How clean the last 20 candles' move was: net move / path walked (1 = straight line)."""
    if i < n:
        return None
    path = sum(abs(c[k] - c[k - 1]) for k in range(i - n + 1, i + 1))
    return abs(c[i] - c[i - n]) / path if path > 0 else None


def asof(series: list[tuple[int, float]], t: int, max_age: int) -> float | None:
    """The newest value at or before time t, if it is at most max_age old."""
    best = None
    for ts, v in series:
        if ts <= t:
            best = (ts, v)
        else:
            break
    return best[1] if best and t - best[0] <= max_age else None


def sampled(series: list[tuple[int, float]], times: list[int], max_age: int = 2 * H) -> list[float | None]:
    return [asof(series, t, max_age) for t in times]


def check(rule: Rule, bars: list[list[float]], data: dict[str, list[tuple[int, float]]], i: int | None = None) -> dict | None:
    """Does the rule fire on candle i (default: the newest)? bars = [open_ms, o, h, l, c] closed, oldest first.
    Returns what it saw (for the record) or None. Missing data means no signal, never a guess."""
    n = len(bars)
    i = n - 1 if i is None else i
    if i < 21 or i >= n:
        return None
    step = STEP[rule.tf]
    o, h, l, c = ([b[k] for b in bars] for k in (1, 2, 3, 4))
    closes_at = [int(b[0]) + step for b in bars]
    T = closes_at[i]
    a = atr_at(h, l, c, i)
    if not a or a <= 0:
        return None
    w = WIN[rule.tf]
    seen: dict[str, Any] = {"atr": a}
    if rule.key == "r1":
        f = asof(data.get("funding", []), T, 9 * H)
        rz = ret_z_at(c, i, w)
        up = ema_up(c, i)
        if f is None or rz is None or up is None:
            return None
        seen.update(funding=f, ret_z=round(rz, 2), trend_up=up)
        return seen if f < 0 and rz < -1 and up else None
    if rule.key == "r3":
        oi = sampled(data.get("oi", []), closes_at)
        lo = [math.log(x) if x and x > 0 else None for x in oi]
        d4 = [lo[k] - lo[k - 4] if k >= 4 and lo[k] is not None and lo[k - 4] is not None else None for k in range(n)]
        z = z_at(d4, i, w)
        up = ema_up(c, i)
        if z is None or up is None:
            return None
        seen.update(oi4_z=round(z, 2), trend_up=up)
        return seen if z < -2 and up else None
    if rule.key == "r2":
        top = sampled(data.get("top", []), closes_at)
        lt = [math.log(x) if x and x > 0 else None for x in top]
        d4 = [lt[k] - lt[k - 4] if k >= 4 and lt[k] is not None and lt[k - 4] is not None else None for k in range(n)]
        z = z_at(d4, i, w)
        er = efficiency(c, i)
        if z is None or er is None:
            return None
        brk = c[i] < min(l[i - 20:i])
        seen.update(top_chg_z=round(z, 2), breakdown=brk, clean_trend=round(er, 2))
        return seen if z > 2 and brk and er > 0.35 else None
    return None


def simulate(rule: Rule, bars: list[list[float]], i: int, atr: float, funding: list[tuple[int, float]] | None = None) -> dict:
    """The trade a signal on candle i makes, exactly as tested: enter at the next candle's open, target and stop in
    ATRs from the entry, stop first when both are in one candle, a gap past a level fills at the open, out at the
    close of candle i + hold. Returns {"state": "waiting" | "open" | "closed", ...}."""
    n = len(bars)
    d = 1 if rule.side == "LONG" else -1
    if i + 1 >= n:
        return {"state": "waiting"}
    ent = bars[i + 1][1]
    tp, sl = ent + d * rule.tp_atr * atr, ent - d * rule.sl_atr * atr
    out = {"entry": ent, "tp": tp, "sl": sl}
    last = i + rule.hold
    for k in range(i + 1, min(last, n - 1) + 1):
        ok, hk, lk = bars[k][1], bars[k][2], bars[k][3]
        px = why = None
        if k > i + 1 and ((ok <= sl) if d == 1 else (ok >= sl)):
            px, why = ok, "stop"
        elif k > i + 1 and ((ok >= tp) if d == 1 else (ok <= tp)):
            px, why = ok, "target"
        elif (lk <= sl) if d == 1 else (hk >= sl):
            px, why = sl, "stop"
        elif (hk >= tp) if d == 1 else (lk <= tp):
            px, why = tp, "target"
        if px is not None:
            return {**out, **_result(rule, bars, i, k, px, why, funding)}
    if last <= n - 1:
        return {**out, **_result(rule, bars, i, last, bars[last][4], "time", funding)}
    return {**out, "state": "open", "price": bars[-1][4]}


def _result(rule: Rule, bars: list[list[float]], i: int, k: int, px: float, why: str, funding: list[tuple[int, float]] | None) -> dict:
    step = STEP[rule.tf]
    d = 1 if rule.side == "LONG" else -1
    ent = bars[i + 1][1]
    t0, t1 = int(bars[i][0]) + step, int(bars[k][0]) + step
    fund = sum(r for t, r in (funding or []) if t0 < t <= t1)
    ret = d * (px / ent - 1) - COST - d * fund
    return {"state": "closed", "exit": px, "why": why, "closed": t1, "funding": fund, "ret": ret}


def chain_hash(prev: str, row: dict) -> str:
    body = "|".join([prev, row["key"], str(int(row["published"])), str(row["rule"]), str(row["symbol"]), str(row["side"]),
                     str(int(row["candle"])), f"{float(row['atr']):.10g}", json.dumps(row["seen"], sort_keys=True)])
    return hashlib.sha256(body.encode()).hexdigest()


# ---------------------------------------------------------------- data (Binance first, then OKX)
class FuturesData:
    def __init__(self, session: aiohttp.ClientSession | None, binance: str = BINANCE, okx: str = OKX) -> None:
        self.session, self.binance, self.okx = session, binance.rstrip("/"), okx.rstrip("/")
        self.binance_blocked_until = 0.0

    async def _get(self, url: str, params: dict) -> Any:
        assert self.session is not None
        async with self.session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=15)) as r:
            if r.status != 200:
                raise RuntimeError(f"HTTP {r.status}")
            return await r.json(content_type=None)

    async def fetch(self, sym: str, tf: str) -> tuple[list[list[float]], dict[str, list[tuple[int, float]]], str]:
        """Closed candles plus the extra data the rules of this timeframe need, and where it came from."""
        errors = []
        if time.time() >= self.binance_blocked_until:
            try:
                return (*(await self._binance(sym, tf)), "Binance")
            except asyncio.CancelledError:
                raise
            except Exception as e:
                errors.append(f"Binance: {e}")
                if "451" in str(e) or "403" in str(e):
                    self.binance_blocked_until = time.time() + 3600
        try:
            return (*(await self._okx(sym, tf)), "OKX")
        except asyncio.CancelledError:
            raise
        except Exception as e:
            errors.append(f"OKX: {e}")
        raise RuntimeError("; ".join(errors))

    async def _binance(self, sym: str, tf: str) -> tuple[list[list[float]], dict]:
        now = time.time() * 1000
        step = STEP[tf]
        k = await self._get(self.binance + "/fapi/v1/klines", {"symbol": sym, "interval": tf, "limit": 300 if tf == "4h" else 500})
        bars = [[int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4])] for r in k if int(r[0]) + step <= now]
        f = await self._get(self.binance + "/fapi/v1/fundingRate", {"symbol": sym, "limit": 60})
        data: dict[str, list[tuple[int, float]]] = {"funding": sorted((int(x["fundingTime"]), float(x["fundingRate"])) for x in f)}
        if tf == "4h":
            oi = await self._get(self.binance + "/futures/data/openInterestHist", {"symbol": sym, "period": "1h", "limit": 500})
            data["oi"] = sorted((int(x["timestamp"]), float(x["sumOpenInterestValue"])) for x in oi)
        else:
            tp = await self._get(self.binance + "/futures/data/topLongShortPositionRatio", {"symbol": sym, "period": "1h", "limit": 500})
            data["top"] = sorted((int(x["timestamp"]), float(x["longShortRatio"])) for x in tp)
        return bars, data

    async def _okx_pages(self, path: str, params: dict, pages: int, older: str = "after") -> list[list]:
        """OKX answers newest first, up to 100 rows a page; walk back in time with `after` (candles) or `end` (stats)."""
        out: list[list] = []
        cursor = None
        for _ in range(pages):
            p = dict(params, **({older: cursor} if cursor else {}))
            d = await self._get(self.okx + path, p)
            rows = d.get("data") or []
            if not rows:
                break
            out += rows
            cursor = str(int(rows[-1][0]) - (1 if older == "end" else 0))
            if len(rows) < 100:
                break
        return out

    async def _okx(self, sym: str, tf: str) -> tuple[list[list[float]], dict]:
        now = time.time() * 1000
        step = STEP[tf]
        inst = okx_inst(sym)
        k = await self._okx_pages("/api/v5/market/history-candles", {"instId": inst, "bar": "4H" if tf == "4h" else "1H", "limit": 100},
                                  3 if tf == "4h" else 5)
        bars = sorted([[int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4])] for r in k if int(r[0]) + step <= now])
        f = await self._get(self.okx + "/api/v5/public/funding-rate-history", {"instId": inst, "limit": 100})
        data: dict[str, list[tuple[int, float]]] = {
            "funding": sorted((int(x["fundingTime"]), float(x.get("realizedRate") or x["fundingRate"])) for x in f.get("data") or [])}
        if tf == "4h":
            oi = await self._okx_pages("/api/v5/rubik/stat/contracts/open-interest-history", {"instId": inst, "period": "1H", "limit": 100}, 5, "end")
            data["oi"] = sorted((int(r[0]), float(r[3])) for r in oi if len(r) > 3)
        else:
            tp = await self._okx_pages("/api/v5/rubik/stat/contracts/long-short-position-ratio-contract-top-trader",
                                       {"instId": inst, "period": "1H", "limit": 100}, 5, "end")
            data["top"] = sorted((int(r[0]), float(r[1])) for r in tp)
        return bars, data


# ---------------------------------------------------------------- the engine
class PaperRules:
    """Checks the 3 rules on every new candle, keeps the public record and runs the pretend-money paper bot."""

    def __init__(self, fetch: Callable[[str, str], Awaitable[tuple[list, dict, str]]], db: Any = None,
                 coins: list[str] | None = None) -> None:
        self.fetch = fetch
        self.db = db  # TradeDB: record and paper account are kept in its kv table (survive restarts with DATABASE_URL)
        self.coins = coins or COINS
        self.rows: list[dict] = []
        self.done_bar: dict[str, int] = {}  # tf -> open time of the newest candle already checked
        self.errors: dict[str, str] = {}
        self.sources: dict[str, str] = {}
        self.updated = 0
        self.equity = PAPER_CAPITAL
        self.gate = RiskGate(PAPER_LIMITS)
        self.gate.peak = PAPER_CAPITAL
        self.dirty = False

    # ---------- persistence ----------
    def load(self) -> None:
        if self.db is None or not getattr(self.db, "ok", False):
            return
        try:
            raw = self.db.get("testrules")
            if raw:
                d = json.loads(raw)
                self.rows = d.get("rows", [])
                self.done_bar = {k: int(v) for k, v in (d.get("done_bar") or {}).items()}
                self.equity = float(d.get("equity", PAPER_CAPITAL))
                self.gate.load(d.get("gate") or {})
        except Exception as e:
            log.warning("test rules: could not load (%s) - starting fresh", e)

    def save(self) -> None:
        if not self.dirty or self.db is None or not getattr(self.db, "ok", False):
            return
        d = {"rows": self.rows, "done_bar": self.done_bar, "equity": self.equity, "gate": self.gate.to_dict()}
        try:
            self.db.put("testrules", json.dumps(d))
            self.dirty = False
        except Exception as e:
            log.warning("test rules: could not save (%s)", e)

    @property
    def last_hash(self) -> str:
        return self.rows[-1]["hash"] if self.rows else GENESIS

    def verify(self) -> bool:
        prev = GENESIS
        for r in self.rows:
            if r["prev_hash"] != prev or chain_hash(prev, r) != r["hash"]:
                return False
            prev = r["hash"]
        return True

    # ---------- one pass ----------
    async def step(self, now: float | None = None) -> int:
        """Checks every timeframe whose newest candle closed since the last pass. Returns new signals."""
        now = time.time() if now is None else now
        added = 0
        for tf in ("1h", "4h"):
            step = STEP[tf]
            last_open = int(now * 1000) // step * step - step  # newest closed candle
            if self.done_bar.get(tf, 0) >= last_open or now * 1000 < last_open + step + 120_000:
                continue  # already checked, or give the exchanges 2 minutes to publish the closing data
            rules = [r for r in RULES if r.tf == tf]
            for sym in self.coins:
                try:
                    bars, data, src = await self.fetch(sym, tf)
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    self.errors[f"{sym} {tf}"] = str(e)[:200]
                    continue
                self.errors.pop(f"{sym} {tf}", None)
                self.sources[sym] = src
                added += self.observe(sym, tf, rules, bars, data, src, now)
                self.update(sym, tf, bars, data.get("funding"), now)
                await asyncio.sleep(0.2)
            self.done_bar[tf] = last_open
            self.dirty = True
        self.updated = int(now * 1000)
        return added

    def observe(self, sym: str, tf: str, rules: list[Rule], bars: list[list[float]], data: dict, src: str, now: float) -> int:
        """Writes down a signal only on the newest closed candle, and only while it is fresh (never after the fact)."""
        if not bars:
            return 0
        i = len(bars) - 1
        if now * 1000 - (bars[i][0] + STEP[tf]) > STEP[tf]:
            return 0  # the data source lagged: too late to call it live
        n = 0
        for r in rules:
            seen = check(r, bars, data, i)
            if not seen:
                continue
            key = f"{r.key}|{sym}|{int(bars[i][0])}"
            if any(x["key"] == key for x in self.rows[-200:]):
                continue
            row = {"key": key, "published": int(now * 1000), "rule": r.key, "symbol": sym, "side": r.side, "tf": tf,
                   "candle": int(bars[i][0]), "atr": seen.pop("atr"), "seen": seen, "source": src, "prev_hash": self.last_hash,
                   "state": "waiting", "entry": None, "tp": None, "sl": None, "exit": None, "why": None, "closed": None,
                   "ret_pct": None, "funding_pct": None, "paper": None}
            row["hash"] = chain_hash(row["prev_hash"], row)
            self.rows.append(row)
            n += 1
        return n

    def update(self, sym: str, tf: str, bars: list[list[float]], funding: list[tuple[int, float]] | None, now: float) -> None:
        """Moves this coin's signals on: entry at the next open, then the result once the target, stop or time is hit."""
        idx = {int(b[0]): k for k, b in enumerate(bars)}
        for row in self.rows:
            if row["symbol"] != sym or row["tf"] != tf or row["state"] == "closed":
                continue
            rule = BY_KEY[row["rule"]]
            i = idx.get(int(row["candle"]))
            if i is None:
                if now * 1000 - row["candle"] > (rule.hold + 30) * STEP[tf]:
                    row.update(state="closed", why="no_data", closed=int(now * 1000))
                    self._paper_close(row, now)
                continue
            res = simulate(rule, bars, i, row["atr"], funding)
            if res["state"] == "waiting":
                continue
            if row["entry"] is None:
                row.update(entry=res["entry"], tp=res["tp"], sl=res["sl"], state="open")
                self._paper_open(row, now)
            if res["state"] == "closed":
                row.update(state="closed", exit=res["exit"], why=res["why"], closed=res["closed"],
                           ret_pct=round(res["ret"] * 100, 3), funding_pct=round(res["funding"] * 100, 4))
                self._paper_close(row, now)
            else:
                row["price"] = res["price"]
            self.dirty = True

    # ---------- the pretend-money bot ----------
    def _open_rows(self) -> list[dict]:
        return [r for r in self.rows if r.get("paper") and r["paper"].get("taken") and r["state"] != "closed"]

    def _paper_open(self, row: dict, now: float) -> None:
        opened = self._open_rows()
        ok = self.gate.allow(now, equity=self.equity, open_total=len(opened),
                             open_coin=sum(1 for r in opened if r["symbol"] == row["symbol"]))
        if not ok:
            row["paper"] = {"taken": False, "skipped": self.gate.last_reason}
            return
        qty = position_size(self.equity, PAPER_RISK, row["entry"], row["sl"], max_notional_frac=1.0)
        row["paper"] = {"taken": qty > 0, "qty": qty, "notional": round(qty * row["entry"], 2),
                        "risk_usd": round(qty * abs(row["entry"] - row["sl"]), 2)}

    def _paper_close(self, row: dict, now: float) -> None:
        p = row.get("paper")
        if not p or not p.get("taken") or "pnl" in p:
            return
        pnl = p["notional"] * (row["ret_pct"] or 0) / 100 if row["why"] != "no_data" else 0.0
        self.equity += pnl
        p["pnl"] = round(pnl, 2)
        self.gate.on_close(pnl, now, self.equity)

    # ---------- loop and view ----------
    async def loop(self, every: float = 60.0) -> None:
        self.load()
        while True:
            try:
                await self.step()
                await asyncio.to_thread(self.save)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("test rules pass failed")
            await asyncio.sleep(every)

    def view(self, limit: int = 100) -> dict:
        now = time.time()
        closed = [r for r in self.rows if r["state"] == "closed" and r["why"] != "no_data"]

        def stats(rows: list[dict]) -> dict:
            n = len(rows)
            wins = sum(1 for r in rows if (r["ret_pct"] or 0) > 0)
            gain = sum(r["ret_pct"] for r in rows if (r["ret_pct"] or 0) > 0)
            loss = -sum(r["ret_pct"] for r in rows if (r["ret_pct"] or 0) < 0)
            return {"closed": n, "wins": wins, "win_rate": round(wins / n, 3) if n else None,
                    "avg_pct": round(sum(r["ret_pct"] for r in rows) / n, 3) if n else None,
                    "pf": round(gain / loss, 2) if loss > 0 else None}

        taken = [r for r in self.rows if (r.get("paper") or {}).get("taken")]
        return {
            "updated": self.updated, "coins": [base(c) for c in self.coins], "errors": dict(list(self.errors.items())[:5]),
            "sources": sorted(set(self.sources.values())), "chain_ok": self.verify(), "head": self.last_hash,
            "since": self.rows[0]["published"] if self.rows else None, "costs_pct": round(COST * 100, 2),
            "rules": [{"key": r.key, "name": r.name, "tf": r.tf, "side": r.side, "about": r.about, "tested": r.tested,
                       "live": stats([x for x in closed if x["rule"] == r.key]),
                       "open": sum(1 for x in self.rows if x["rule"] == r.key and x["state"] != "closed")} for r in RULES],
            "live": stats(closed),
            "paper": {"capital": PAPER_CAPITAL, "equity": round(self.equity, 2), "risk_per_trade": PAPER_RISK,
                      "limits": {"daily_loss": PAPER_LIMITS.daily_loss, "loss_streak": PAPER_LIMITS.loss_streak,
                                 "max_dd": PAPER_LIMITS.max_dd, "max_open": PAPER_LIMITS.max_open},
                      "open": len(self._open_rows()), "trades": sum(1 for r in taken if "pnl" in r["paper"]),
                      "risk": self.gate.state(now, self.equity)},
            "rows": [{**{k: r.get(k) for k in ("key", "published", "rule", "symbol", "side", "tf", "candle", "source", "state",
                                                 "entry", "tp", "sl", "exit", "why", "closed", "ret_pct", "funding_pct", "price",
                                                 "paper", "seen", "hash")}, "coin": base(r["symbol"])}
                     for r in reversed(self.rows[-limit:])],
        }
