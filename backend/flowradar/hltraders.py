"""Top traders to follow: real Hyperliquid accounts, their results, open positions and every position change.

Hyperliquid is an exchange whose accounts are all public. Its free API (POST https://api.hyperliquid.xyz/info,
no key) answers for ANY account address:
  clearinghouseState  - open positions: coin, size (negative = short), entry, leverage, liquidation price, P&L
  frontendOpenOrders  - open orders, including the stop-loss / take-profit orders attached to a position
  userFills           - the latest 2,000 fills: price, size, direction, realised P&L, fee
  portfolio           - account value and P&L history (day / week / month / all time)
The leaderboard on Hyperliquid's own site comes from https://stats-data.hyperliquid.xyz/Mainnet/leaderboard:
every account's value and its P&L / return / volume over a day, a week, a month and all time.

Limits: 1,200 "weight" per minute per IP. clearinghouseState costs 2, the others 20 (+1 per 20 fills).

What this module does:
- every 15 minutes: reads the leaderboard and keeps the 100 accounts worth $250k+ with the best 30-day profit;
- every 20 seconds: reads the open positions of the top 25 and of every account someone follows (max 60), one
  account every half second (a burst of reads gets "too many requests"; then it waits 1 to 10 minutes), and
  turns each change into a move: opened, added, reduced, closed or flipped (long to short or back);
- on request: one trader's full card (positions with their stops, win rate, worst drop, recent trades), cached 30 s.
Nothing here trades. Every number comes from Hyperliquid; when it can't be read the error is passed on as is.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import deque
from typing import Any, Iterable

import aiohttp

log = logging.getLogger("flowradar.hltraders")

INFO_URL = "https://api.hyperliquid.xyz/info"
BOARD_URL = "https://stats-data.hyperliquid.xyz/Mainnet/leaderboard"
ADDR_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")

MIN_ACCOUNT_USD = 250_000  # "big trader" = an account worth at least this
BOARD_SIZE = 100
WATCH_TOP = 25  # always watch the positions of the top 25
WATCH_MAX = 60  # followed accounts on top of that, in total
FOLLOW_TTL_SEC = 900  # a followed account stays watched 15 min after a browser last asked for it
BOARD_EVERY_SEC = 900
WATCH_EVERY_SEC = 20
DETAIL_TTL_SEC = 30
CHECK_GAP_SEC = 0.5  # one position read every half second, not 25 at once: Hyperliquid refuses bursts
BUSY_WAIT_SEC = (60, 120, 300, 600)  # after "too many requests": wait longer each time it repeats
STALE_SEC = 180  # only say the moves are paused when no account could be read for this long
MOVE_MIN_CHANGE = 0.10  # an add / reduce must change the size by 10%+ (smaller changes are noise)
WINDOWS = {"day": "1d", "week": "7d", "month": "30d", "allTime": "all"}


class HLError(Exception):
    pass


class HLBusy(HLError):
    """Hyperliquid answered 429: too many requests from this server's address."""


def valid_addr(a: str) -> bool:
    return bool(ADDR_RE.match(a or ""))


def f(v: Any, default: float = 0.0) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    return x if x == x else default  # NaN -> default


def perp_coin(coin: str) -> bool:
    """Main perpetuals only: spot pairs are "@123" or "PURR/USDC", other markets are "dex:COIN"."""
    return bool(coin) and not coin.startswith("@") and "/" not in coin and ":" not in coin


# ---------- leaderboard ----------
def board_row(r: dict) -> dict | None:
    """One leaderboard entry -> {addr, name, account, pnl/roi/vlm per window}; None when unusable."""
    addr = str(r.get("ethAddress") or "").lower()
    if not valid_addr(addr):
        return None
    out: dict[str, Any] = {"addr": addr, "name": (r.get("displayName") or "").strip()[:40], "account": f(r.get("accountValue"))}
    for item in r.get("windowPerformances") or []:
        try:
            w, p = item
        except (TypeError, ValueError):
            continue
        k = WINDOWS.get(w)
        if k and isinstance(p, dict):
            out[f"pnl_{k}"] = f(p.get("pnl"))
            out[f"roi_{k}"] = f(p.get("roi")) * 100  # Hyperliquid gives a fraction
            out[f"vlm_{k}"] = f(p.get("vlm"))
    for k in WINDOWS.values():
        out.setdefault(f"pnl_{k}", 0.0)
        out.setdefault(f"roi_{k}", 0.0)
        out.setdefault(f"vlm_{k}", 0.0)
    return out


def pick_board(raw: Any, size: int = BOARD_SIZE, min_account: float = MIN_ACCOUNT_USD) -> list[dict]:
    """Accounts worth min_account+ that traded this month, best 30-day profit first, ranked from 1."""
    rows = raw.get("leaderboardRows") if isinstance(raw, dict) else raw
    out = []
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        b = board_row(r)
        if b and b["account"] >= min_account and b["vlm_30d"] > 0:
            out.append(b)
    out.sort(key=lambda b: b["pnl_30d"], reverse=True)
    out = out[:size]
    for i, b in enumerate(out, 1):
        b["rank"] = i
    return out


# ---------- positions ----------
def positions(state: Any) -> list[dict]:
    """clearinghouseState -> open perpetual positions, biggest first."""
    out = []
    for ap in (state or {}).get("assetPositions") or [] if isinstance(state, dict) else []:
        p = ap.get("position") if isinstance(ap, dict) else None
        if not isinstance(p, dict) or not perp_coin(str(p.get("coin") or "")):
            continue
        szi = f(p.get("szi"))
        if szi == 0:
            continue
        lev = p.get("leverage") or {}
        value = abs(f(p.get("positionValue")))
        out.append({
            "coin": p["coin"], "side": "LONG" if szi > 0 else "SHORT", "size": abs(szi), "usd": value,
            "entry": f(p.get("entryPx")), "mark": value / abs(szi) if szi else 0.0,
            "lev": f(lev.get("value")) if isinstance(lev, dict) else 0.0,
            "lev_type": (lev.get("type") or "") if isinstance(lev, dict) else "",
            "liq": f(p.get("liquidationPx")) or None, "upnl": f(p.get("unrealizedPnl")),
            "roe": f(p.get("returnOnEquity")) * 100, "margin": f(p.get("marginUsed")),
        })
    out.sort(key=lambda x: x["usd"], reverse=True)
    return out


def account_value(state: Any) -> float:
    ms = state.get("marginSummary") if isinstance(state, dict) else None
    return f(ms.get("accountValue")) if isinstance(ms, dict) else 0.0


def stops(orders: Any) -> dict[str, dict]:
    """Open trigger orders that close a position -> {coin: {"stop": price, "tp": price}} (nearest of each)."""
    out: dict[str, dict] = {}
    for o in orders if isinstance(orders, list) else []:
        if not isinstance(o, dict) or not o.get("isTrigger") or not perp_coin(str(o.get("coin") or "")):
            continue
        if not (o.get("reduceOnly") or o.get("isPositionTpsl")):
            continue
        px = f(o.get("triggerPx"))
        if px <= 0:
            continue
        kind = str(o.get("orderType") or "").lower()
        key = "tp" if "take profit" in kind else "stop" if "stop" in kind else None
        if key is None:
            continue
        slot = out.setdefault(o["coin"], {})
        slot.setdefault(key + "s", []).append(px)
    for coin, slot in out.items():
        for key in ("stop", "tp"):
            vals = slot.pop(key + "s", [])
            if vals:
                slot[key] = vals[0] if len(vals) == 1 else vals  # several: keep them all, the card lists them
    return out


def diff(old: dict[str, float], new: dict[str, float]) -> list[tuple[str, str, float, float]]:
    """Signed sizes per coin before/after -> [(coin, kind, before, after)]. kind: OPEN, ADD, REDUCE, CLOSE, FLIP."""
    out = []
    for coin in sorted(set(old) | set(new)):
        a, b = old.get(coin, 0.0), new.get(coin, 0.0)
        if a == b:
            continue
        if a == 0:
            out.append((coin, "OPEN", a, b))
        elif b == 0:
            out.append((coin, "CLOSE", a, b))
        elif (a > 0) != (b > 0):
            out.append((coin, "FLIP", a, b))
        elif abs(b - a) >= MOVE_MIN_CHANGE * abs(a):
            out.append((coin, "ADD" if abs(b) > abs(a) else "REDUCE", a, b))
    return out


# ---------- results from fills / portfolio ----------
def round_trips(fills: Any) -> dict:
    """Win rate from real fills: a trade is closed when that coin's position goes back to zero (or flips).

    Its result = realised P&L of its closing fills minus the fees of all its fills. Fills come newest first,
    at most 2,000, so the count covers only the period they reach back to (`since`)."""
    rows = [x for x in (fills if isinstance(fills, list) else []) if isinstance(x, dict) and perp_coin(str(x.get("coin") or ""))]
    rows.sort(key=lambda x: int(f(x.get("time"))))
    open_pnl: dict[str, float] = {}
    trades: list[dict] = []
    for x in rows:
        coin = x["coin"]
        start = f(x.get("startPosition"))
        sz = f(x.get("sz"))
        signed = sz if x.get("side") == "B" else -sz
        end = start + signed
        open_pnl[coin] = open_pnl.get(coin, 0.0) + f(x.get("closedPnl")) - f(x.get("fee"))
        if start != 0 and (abs(end) < 1e-12 or (start > 0) != (end > 0)):
            trades.append({"coin": coin, "side": "LONG" if start > 0 else "SHORT", "pnl": open_pnl[coin],
                           "time": int(f(x.get("time")))})
            open_pnl[coin] = 0.0
    wins = sum(1 for t in trades if t["pnl"] > 0)
    return {
        "closed": len(trades), "wins": wins,
        "win_rate": round(100 * wins / len(trades), 1) if trades else None,
        "since": int(f(rows[0].get("time"))) if rows else 0,
        "fills": len(rows), "last": list(reversed(trades[-20:])),
    }


def recent_fills(fills: Any, n: int = 25) -> list[dict]:
    out = []
    for x in fills if isinstance(fills, list) else []:
        if not isinstance(x, dict) or not perp_coin(str(x.get("coin") or "")):
            continue
        px, sz = f(x.get("px")), f(x.get("sz"))
        out.append({"coin": x["coin"], "dir": str(x.get("dir") or ""), "px": px, "sz": sz, "usd": px * sz,
                    "pnl": f(x.get("closedPnl")), "time": int(f(x.get("time")))})
        if len(out) >= n:
            break
    return out


def worst_drop(portfolio: Any, window: str = "month") -> dict | None:
    """Largest fall in trading P&L from a peak inside the window, in $ and as % of the account at that peak.

    Uses P&L, not account value, so deposits and withdrawals don't count as gains or losses."""
    data = dict(portfolio).get(window) if isinstance(portfolio, list) else None
    if not isinstance(data, dict):
        return None
    pnl = [(int(f(t)), f(v)) for t, v in data.get("pnlHistory") or [] if v is not None]
    acct = {int(f(t)): f(v) for t, v in data.get("accountValueHistory") or []}
    if len(pnl) < 2:
        return None
    peak_v, peak_t, worst, worst_peak_t = pnl[0][1], pnl[0][0], 0.0, pnl[0][0]
    for t, v in pnl:
        if v > peak_v:
            peak_v, peak_t = v, t
        if peak_v - v > worst:
            worst, worst_peak_t = peak_v - v, peak_t
    base = acct.get(worst_peak_t) or max(acct.values(), default=0.0)
    return {"usd": worst, "pct": round(100 * worst / base, 1) if base > 0 else None}


# ---------- client ----------
class HLClient:
    def __init__(self, session: aiohttp.ClientSession, info_url: str = INFO_URL, board_url: str = BOARD_URL):
        self.session = session
        self.info_url = info_url
        self.board_url = board_url

    async def _get(self, url: str, body: dict | None) -> Any:
        try:
            kw: dict[str, Any] = {"timeout": aiohttp.ClientTimeout(total=30)}
            if body is None:
                cm = self.session.get(url, **kw)
            else:
                cm = self.session.post(url, json=body, **kw)
            async with cm as r:
                if r.status == 429:
                    raise HLBusy("Hyperliquid is busy (too many requests); trying again shortly")
                if r.status in (403, 451):
                    raise HLError("Hyperliquid does not answer this server's location")
                if r.status != 200:
                    raise HLError(f"Hyperliquid answered HTTP {r.status}")
                return await r.json(content_type=None)
        except HLError:
            raise
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
            raise HLError(f"Could not reach Hyperliquid ({type(e).__name__})") from e

    async def info(self, body: dict) -> Any:
        return await self._get(self.info_url, body)

    async def leaderboard(self) -> Any:
        return await self._get(self.board_url, None)


class TraderDesk:
    def __init__(self, client: HLClient):
        self.client = client
        self.board: list[dict] = []
        self.board_at = 0
        self.error = ""
        self.pos: dict[str, dict[str, float]] = {}  # addr -> {coin: signed size}
        self.pos_full: dict[str, list[dict]] = {}  # addr -> last positions (for moves' entry / leverage)
        self.pos_at: dict[str, int] = {}
        self.read_at = 0  # ms: the last time any account's positions were read
        self.busy_count = 0  # "too many requests" answers in a row
        self._resume = ""  # the account a round stopped at, so the next round starts there
        self.moves: deque[dict] = deque(maxlen=1000)
        self.followed: dict[str, float] = {}  # addr -> last time a browser asked
        self._detail: dict[str, tuple[float, dict]] = {}
        self._detail_lock: dict[str, asyncio.Lock] = {}
        self._sem = asyncio.Semaphore(5)

    # ----- board -----
    def names(self) -> dict[str, dict]:
        return {b["addr"]: b for b in self.board}

    async def refresh_board(self) -> None:
        raw = await self.client.leaderboard()
        rows = pick_board(raw)
        if not rows:
            raise HLError("Hyperliquid's leaderboard came back empty")
        self.board = rows
        self.board_at = int(time.time() * 1000)

    # ----- watching -----
    def follow(self, addrs: Iterable[str]) -> None:
        t = time.time()
        for a in addrs:
            a = a.lower()
            if valid_addr(a) and (a in self.followed or len(self.followed) < WATCH_MAX):
                self.followed[a] = t

    def watched(self) -> list[str]:
        t = time.time()
        for a in [a for a, at in self.followed.items() if t - at > FOLLOW_TTL_SEC]:
            del self.followed[a]
        out = [b["addr"] for b in self.board[:WATCH_TOP]]
        out += [a for a in self.followed if a not in out]
        return out

    def record(self, addr: str, ps: list[dict], at_ms: int) -> list[dict]:
        """Store an account's positions; return the moves since the last read (none on the first read)."""
        new = {p["coin"]: p["size"] if p["side"] == "LONG" else -p["size"] for p in ps}
        old = self.pos.get(addr)
        before = {p["coin"]: p for p in self.pos_full.get(addr, [])}
        self.pos[addr], self.pos_full[addr], self.pos_at[addr] = new, ps, at_ms
        if old is None:
            return []
        now = {p["coin"]: p for p in ps}
        info = self.names().get(addr, {})
        out = []
        for coin, kind, a, b in diff(old, new):
            p = now.get(coin) or before.get(coin) or {}
            mark = p.get("mark") or 0.0
            side = "LONG" if (b if b else a) > 0 else "SHORT"
            out.append({
                "id": f"{addr}:{coin}:{at_ms}", "addr": addr, "name": info.get("name", ""), "rank": info.get("rank"),
                "coin": coin, "kind": kind, "side": side, "before": a, "after": b,
                "usd": abs(b - a) * mark if kind != "FLIP" else abs(b) * mark, "size_usd": abs(b) * mark,
                "entry": (now.get(coin) or {}).get("entry"), "lev": (now.get(coin) or {}).get("lev"),
                "liq": (now.get(coin) or {}).get("liq"), "mark": mark, "time": at_ms,
            })
        self.moves.extend(out)
        return out

    async def _check(self, addr: str) -> list[dict]:
        async with self._sem:
            state = await self.client.info({"type": "clearinghouseState", "user": addr})
        at = int(time.time() * 1000)
        out = self.record(addr, positions(state), at)
        self._mark_read()
        return out

    def _mark_read(self) -> None:
        """read_at is the oldest read among the watched accounts, so accounts left unread keep it old."""
        ats = [self.pos_at[a] for a in self.watched() if a in self.pos_at]
        self.read_at = min(ats) if ats else 0

    def _order(self) -> list[str]:
        """The watch list, starting at the account the last round stopped at, so every account gets its turn."""
        w = self.watched()
        if self._resume in w:
            i = w.index(self._resume)
            w = w[i:] + w[:i]
        return w

    async def check_all(self, gap: float = CHECK_GAP_SEC) -> int:
        """Reads the watched accounts one after another, spaced out. Stops the round at "too many requests"
        and starts the next round at the account it stopped at."""
        n, failed = 0, ""
        for i, a in enumerate(self._order()):
            if i and gap:
                await asyncio.sleep(gap)
            try:
                n += len(await self._check(a))
            except HLBusy:
                self._resume = a
                raise
            except HLError as e:
                failed = str(e)
        self._resume = ""
        self.busy_count = 0
        self.error = failed if failed and self.stale() else ""
        return n

    def stale(self) -> bool:
        return time.time() * 1000 - self.read_at > STALE_SEC * 1000

    def busy_wait(self) -> int:
        """Seconds to wait after a "too many requests" answer (longer each time in a row)."""
        self.busy_count += 1
        return BUSY_WAIT_SEC[min(self.busy_count, len(BUSY_WAIT_SEC)) - 1]

    def moves_for(self, addrs: Iterable[str] | None, since_ms: int = 0, limit: int = 50) -> list[dict]:
        want = {a.lower() for a in addrs} if addrs is not None else None
        out = [m for m in self.moves if m["time"] > since_ms and (want is None or m["addr"] in want)]
        return out[-limit:][::-1]

    # ----- one trader -----
    async def detail(self, addr: str) -> dict:
        addr = addr.lower()
        hit = self._detail.get(addr)
        if hit and time.time() - hit[0] < DETAIL_TTL_SEC:
            return hit[1]
        lock = self._detail_lock.setdefault(addr, asyncio.Lock())
        async with lock:
            hit = self._detail.get(addr)
            if hit and time.time() - hit[0] < DETAIL_TTL_SEC:
                return hit[1]
            async with self._sem:
                state, orders, fills, pf = await asyncio.gather(
                    self.client.info({"type": "clearinghouseState", "user": addr}),
                    self.client.info({"type": "frontendOpenOrders", "user": addr}),
                    self.client.info({"type": "userFills", "user": addr}),
                    self.client.info({"type": "portfolio", "user": addr}),
                )
            at = int(time.time() * 1000)
            ps = positions(state)
            st = stops(orders)
            for p in ps:
                p.update(st.get(p["coin"], {}))
            self.record(addr, ps, at)
            b = self.names().get(addr, {})
            d = {
                "addr": addr, "name": b.get("name", ""), "rank": b.get("rank"),
                "account": account_value(state) or b.get("account", 0.0),
                "results": {k: b.get(k) for k in b if k.startswith(("pnl_", "roi_", "vlm_"))} if b else None,
                "positions": ps, "trades": round_trips(fills), "fills": recent_fills(fills),
                "worst_drop_30d": worst_drop(pf, "month"), "time": at,
                "source": "Hyperliquid public API",
            }
            self._detail[addr] = (time.time(), d)
            if len(self._detail) > 300:
                for k in sorted(self._detail, key=lambda k: self._detail[k][0])[:100]:
                    self._detail.pop(k, None)
            return d

    # ----- loops -----
    async def run(self) -> None:
        next_board = 0.0
        while True:
            try:
                if time.time() >= next_board or not self.board:
                    await self.refresh_board()
                    next_board = time.time() + BOARD_EVERY_SEC
                await self.check_all()
                await asyncio.sleep(WATCH_EVERY_SEC)
            except asyncio.CancelledError:
                raise
            except HLBusy as e:
                wait = self.busy_wait()
                # positions read a little while ago are still shown; only say so once they are getting old
                self.error = str(e) if self.stale() or not self.board else ""
                log.warning("top traders: %s; next try in %ss", e, wait)
                await asyncio.sleep(wait)
            except HLError as e:
                self.error = str(e)
                log.warning("top traders: %s", e)
                await asyncio.sleep(60)
            except Exception as e:  # noqa: BLE001 - keep the loop alive, say what broke
                self.error = f"Top traders stopped updating ({type(e).__name__})"
                log.exception("top traders loop")
                await asyncio.sleep(60)
