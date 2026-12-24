"""Binance order placement (spot + USD-M futures) with safety limits.

Safety rules (all enforced on the server, the browser cannot skip them):
  * trading is OFF unless TRADING_ENABLED=1, and it refuses to turn on without APP_PASSWORD
  * TRADING_MODE=testnet (default) uses Binance's test networks with fake money
  * every order is checked against MAX_ORDER_USD, MAX_ORDERS_PER_DAY, MAX_LEVERAGE and TRADE_SYMBOLS
  * API keys stay in the server's .env file - they are never sent to the browser
  * every order request and Binance's answer is written to data/trades.jsonl
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import math
import time
from datetime import datetime, timezone
from decimal import ROUND_DOWN, Decimal
from pathlib import Path
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import urlencode

import aiohttp

from .guard import GuardBlocked, LossGuard
from .config import Settings
from .universe import SymbolInfo

log = logging.getLogger("flowradar.trading")


class TradeError(Exception):
    """An error that is safe and useful to show to the user."""


def sign(secret: str, query: str) -> str:
    return hmac.new(secret.encode(), query.encode(), hashlib.sha256).hexdigest()


def floor_step(value: float, step: float) -> str:
    """Round DOWN to the exchange step and format without float noise (e.g. 0.123456 -> '0.123')."""
    if step <= 0:
        return format(Decimal(str(value)).normalize(), "f")
    d_step = Decimal(str(step)).normalize()
    q = (Decimal(str(value)) / d_step).to_integral_value(rounding=ROUND_DOWN) * d_step
    decimals = max(0, -d_step.as_tuple().exponent)
    return f"{q:.{decimals}f}"


FRIENDLY = {
    -2010: "Binance rejected the order (often: not enough balance).",
    -2019: "Not enough margin for this futures order.",
    -1013: "Order size or price breaks the coin's trading rules.",
    -1111: "Too many decimals in quantity or price.",
    -2015: "API key rejected: check the key, its permissions and the IP restriction.",
    -2014: "API key format is wrong.",
    -1021: "Server clock out of sync with Binance - try again.",
    -4164: "Order value is below Binance's minimum for this coin.",
    -2022: "Reduce-only order rejected (no position to reduce).",
}


class BinanceAccount:
    """Signed REST client for one market."""

    def __init__(self, session: aiohttp.ClientSession, base: str, key: str, secret: str, market: str) -> None:
        self.session = session
        self.base = base.rstrip("/")
        self.key = key
        self.secret = secret
        self.market = market
        self.offset_ms = 0

    async def sync_time(self) -> None:
        path = "/api/v3/time" if self.market == "spot" else "/fapi/v1/time"
        async with self.session.get(self.base + path, timeout=aiohttp.ClientTimeout(total=10)) as r:
            j = await r.json(content_type=None)
            self.offset_ms = int(j["serverTime"]) - int(time.time() * 1000)

    async def public(self, path: str, params: dict[str, Any] | None = None) -> Any:
        """Unsigned GET on the SAME Binance server the orders go to (demo or real), e.g. its order book or rules."""
        try:
            async with self.session.get(self.base + path, params=params, timeout=aiohttp.ClientTimeout(total=15)) as r:
                data = await r.json(content_type=None)
                if r.status >= 400 or (isinstance(data, dict) and isinstance(data.get("code"), int) and data["code"] < 0):
                    raise TradeError(f"Binance {data.get('code') if isinstance(data, dict) else r.status}: "
                                     f"{data.get('msg', '') if isinstance(data, dict) else ''}".strip())
                return data
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
            raise TradeError(f"Could not reach Binance: {e}") from e

    async def request(self, method: str, path: str, params: dict[str, Any] | None = None) -> Any:
        if not self.key or not self.secret:
            raise TradeError(f"No Binance API key set for {self.market}. Add it to the server's .env file.")
        p = {k: v for k, v in (params or {}).items() if v is not None}
        p["recvWindow"] = 5000
        p["timestamp"] = int(time.time() * 1000) + self.offset_ms
        query = urlencode(p)
        url = f"{self.base}{path}?{query}&signature={sign(self.secret, query)}"
        try:
            async with self.session.request(method, url, headers={"X-MBX-APIKEY": self.key}, timeout=aiohttp.ClientTimeout(total=15)) as r:
                body = await r.text()
                try:
                    data = json.loads(body) if body else {}
                except ValueError:
                    data = {"msg": body[:200]}
                if r.status >= 400 or (isinstance(data, dict) and isinstance(data.get("code"), int) and data["code"] < 0):
                    code = data.get("code") if isinstance(data, dict) else None
                    msg = data.get("msg", body[:200]) if isinstance(data, dict) else body[:200]
                    if code == -1021:
                        asyncio.create_task(self.sync_time())
                    hint = FRIENDLY.get(code, "")
                    raise TradeError(f"{hint} (Binance {code}: {msg})".strip() if hint else f"Binance {code}: {msg}")
                return data
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            raise TradeError(f"Could not reach Binance: {e}") from e



@asynccontextmanager
async def _no_lock():
    yield

class Trader:
    def __init__(self, session: aiohttp.ClientSession, cfg: Settings, symbols_fn, price_fn) -> None:  # type: ignore[no-untyped-def]
        self.cfg = cfg
        self.symbols_fn = symbols_fn  # (market) -> dict[str, SymbolInfo]
        self.price_fn = price_fn  # (market, symbol) -> float
        live = cfg.trading_mode == "live"
        fkey = cfg.binance_futures_api_key or cfg.binance_api_key
        fsec = cfg.binance_futures_api_secret or cfg.binance_api_secret
        self.accounts = {
            "spot": BinanceAccount(session, cfg.spot_trade_rest_live if live else cfg.spot_trade_rest_test, cfg.binance_api_key, cfg.binance_api_secret, "spot"),
            "futures": BinanceAccount(session, cfg.futures_trade_rest_live if live else cfg.futures_trade_rest_test, fkey, fsec, "futures"),
        }
        self.problem: str | None = None
        if cfg.trading_enabled and live and not cfg.app_password:
            # real money always needs a password; demo (testnet) trading works without one
            self.problem = "Live trading is switched off because APP_PASSWORD is empty. Set a password first."
        self._day = ""
        self._count = 0
        self._lock = asyncio.Lock()
        self._guard_lock = asyncio.Lock()
        tl = Path(cfg.trade_log) if cfg.trade_log else None
        self.guard = LossGuard(tl.with_name(tl.stem + "-guard.json") if tl else None)

    @property
    def enabled(self) -> bool:
        return self.cfg.trading_enabled and self.problem is None

    def status(self) -> dict:
        return {
            "enabled": self.enabled,
            "problem": self.problem if self.cfg.trading_enabled else None,
            "mode": "live" if self.cfg.trading_mode == "live" else "testnet",
            "max_order_usd": self.cfg.max_order_usd,
            "max_orders_per_day": self.cfg.max_orders_per_day,
            "orders_today": self._count if self._day == self._today() else 0,
            "max_leverage": self.cfg.max_leverage,
            "guard": self.guard.view(),
            "has_spot_key": bool(self.cfg.binance_api_key),
            "has_futures_key": bool(self.cfg.binance_futures_api_key or self.cfg.binance_api_key),
            "symbols": self.cfg.trade_symbols,
        }

    async def start(self) -> None:
        if not self.enabled:
            return
        for acc in self.accounts.values():
            try:
                await acc.sync_time()
            except Exception as e:
                log.warning("time sync with Binance %s failed: %s", acc.market, e)
        log.warning("TRADING ENABLED in %s mode, max $%s per order", self.cfg.trading_mode.upper(), self.cfg.max_order_usd)

    # ---------- helpers ----------
    @staticmethod
    def _today() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def _need(self) -> None:
        if not self.cfg.trading_enabled:
            raise TradeError("Trading is off. Set TRADING_ENABLED=1 in the server's .env to turn it on.")
        if self.problem:
            raise TradeError(self.problem)

    def _info(self, market: str, symbol: str) -> SymbolInfo:
        if market not in self.accounts:
            raise TradeError("Market must be spot or futures.")
        info = self.symbols_fn(market).get(symbol)
        if info is None:
            raise TradeError(f"{symbol} is not in FlowRadar's tracked {market} list.")
        if self.cfg.trade_symbols and symbol not in self.cfg.trade_symbols:
            raise TradeError(f"{symbol} is not in TRADE_SYMBOLS (allowed: {', '.join(self.cfg.trade_symbols)}).")
        return info

    def _log(self, entry: dict) -> None:
        try:
            p = Path(self.cfg.trade_log)
            p.parent.mkdir(parents=True, exist_ok=True)
            with p.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"ts": datetime.now(timezone.utc).isoformat(), **entry}) + "\n")
        except OSError as e:
            log.warning("could not write trade log: %s", e)

    # ---------- orders ----------
    async def place(self, req: dict) -> dict:
        self._need()
        market = req.get("market")
        symbol = str(req.get("symbol", "")).upper()
        side = str(req.get("side", "")).upper()
        otype = str(req.get("type", "MARKET")).upper()
        if side not in ("BUY", "SELL"):
            raise TradeError("Side must be BUY or SELL.")
        if otype not in ("MARKET", "LIMIT"):
            raise TradeError("Order type must be MARKET or LIMIT.")
        def _num_val(raw: Any) -> float:
            if raw is None or raw == "":
                return 0.0
            try:
                v = float(raw)
            except (TypeError, ValueError):
                raise TradeError("Enter a valid number.") from None
            if not math.isfinite(v):
                raise TradeError("Enter a valid number.")
            return v

        info = self._info(market, symbol)
        last = float(self.price_fn(market, symbol) or 0)
        limit_price = _num_val(req.get("price"))
        if otype == "LIMIT" and limit_price <= 0:
            raise TradeError("Enter a limit price.")
        ref_price = limit_price if otype == "LIMIT" else last
        if ref_price <= 0:
            raise TradeError("No live price yet for this coin - wait a few seconds.")
        usd = _num_val(req.get("usd"))
        qty_in = _num_val(req.get("qty"))
        if usd <= 0 and qty_in <= 0:
            raise TradeError("Enter an amount.")
        notional = usd if usd > 0 else qty_in * ref_price
        if not math.isfinite(notional):
            raise TradeError("Enter a valid number.")
        reduce_only = bool(req.get("reduce_only")) and market == "futures"
        if notional > self.cfg.max_order_usd + 1e-9 and not reduce_only:
            raise TradeError(f"Order value ${notional:,.2f} is above your limit of ${self.cfg.max_order_usd:,.2f} (MAX_ORDER_USD).")
        if info.step_size <= 0 or info.tick_size <= 0:
            await self.load_rules(market, symbol, info)  # coin list came from the live stream: fetch the rules now
        if info.min_notional and notional < info.min_notional:
            raise TradeError(f"Order value ${notional:,.2f} is below Binance's minimum ${info.min_notional:,.2f} for {symbol}.")
        if otype == "LIMIT" and req.get("post_only") and req.get("at_touch"):
            # the bot's maker order: join the best price of the server the order goes to (a demo account's prices
            # differ from the live market's) - a buy at its best bid, a sell at its best ask, so it never crosses
            bid, ask = await self.best_bid_ask(market, symbol)
            limit_price = bid if side == "BUY" else ask
            ref_price = limit_price
        params: dict[str, Any] = {"symbol": symbol, "side": side, "type": otype,
                                  "newClientOrderId": f"fr_{int(time.time() * 1000)}"}
        step = (info.market_step or info.step_size) if otype == "MARKET" else info.step_size
        if market == "spot" and otype == "MARKET" and side == "BUY" and usd > 0:
            params["quoteOrderQty"] = f"{usd:.2f}"  # spend exactly this many USDT
        else:
            q = qty_in if qty_in > 0 else usd / ref_price
            qs = floor_step(q, step)
            if float(qs) <= 0 or (info.min_qty and float(qs) < info.min_qty):
                raise TradeError(f"Amount is too small: minimum is {info.min_qty} {info.base}.")
            params["quantity"] = qs
        if otype == "LIMIT":
            params["price"] = floor_step(limit_price, info.tick_size) if info.tick_size else str(limit_price)
            params["timeInForce"] = "GTC"
            if req.get("post_only"):  # maker only: cancelled instead of filling as a taker (lower fee)
                if market == "futures":
                    params["timeInForce"] = "GTX"
                else:
                    params["type"] = "LIMIT_MAKER"
                    params.pop("timeInForce", None)
        if reduce_only:
            params["reduceOnly"] = "true"

        # A spot sell only closes what you hold, like a reduce-only futures order: the loss limit never blocks it.
        opening = not reduce_only and not (market == "spot" and side == "SELL")
        guarded = self.guard.active and opening
        # One guarded order at a time, so two orders sent together can't both slip past the cool-down check.
        async with (self._guard_lock if guarded else _no_lock()):
            if guarded:
                # daily loss limit / cool-down (guard.py): read the account's value right before an opening order
                try:
                    self.guard.check(market, await self.equity(market))
                except GuardBlocked as e:
                    raise TradeError(str(e)) from e
            async with self._lock:
                today = self._today()
                if self._day != today:
                    self._day, self._count = today, 0
                if self._count >= self.cfg.max_orders_per_day:
                    raise TradeError(f"Daily limit of {self.cfg.max_orders_per_day} orders reached (MAX_ORDERS_PER_DAY).")
                self._count += 1
            path = "/api/v3/order" if market == "spot" else "/fapi/v1/order"
            entry = {"action": "order", "mode": self.cfg.trading_mode, "market": market, "params": params, "est_usd": round(notional, 2)}
            try:
                try:
                    res = await self.accounts[market].request("POST", path, params)
                except TradeError as e:
                    # the book moved between reading it and sending: re-price one tick behind the fresh best price, once
                    if not (req.get("at_touch") and ("-5022" in str(e) or "-2010" in str(e))):
                        raise
                    bid, ask = await self.best_bid_ask(market, symbol)
                    px = bid - info.tick_size if side == "BUY" else ask + info.tick_size
                    if px <= 0:
                        raise
                    params = {**params, "price": floor_step(px, info.tick_size), "newClientOrderId": f"fr_{int(time.time() * 1000)}r"}
                    entry["params"] = params
                    res = await self.accounts[market].request("POST", path, params)
            except TradeError as e:
                self._log({**entry, "ok": False, "error": str(e)})
                raise
            self._log({**entry, "ok": True, "result": res})
            if opening:
                self.guard.placed(market)
        return {"ok": True, "order": res, "sent": params, "mode": self.cfg.trading_mode}

    async def equity(self, market: str) -> float:
        """The account's value in USDT for the loss limit: futures wallet + unrealised profit, or all spot balances."""
        a = await self.account(market)
        if market == "spot":
            return float(a["total_usd"])
        return float(a["wallet"]) + float(a["unrealized"])

    async def best_bid_ask(self, market: str, symbol: str) -> tuple[float, float]:
        """Best bid and ask on the server the orders go to."""
        path = "/api/v3/ticker/bookTicker" if market == "spot" else "/fapi/v1/ticker/bookTicker"
        j = await self.accounts[market].public(path, {"symbol": symbol})
        bid, ask = float(j.get("bidPrice") or 0), float(j.get("askPrice") or 0)
        if bid <= 0 or ask <= 0:
            raise TradeError(f"No order book for {symbol} on Binance right now - try again shortly.")
        return bid, ask

    async def load_rules(self, market: str, symbol: str, info: SymbolInfo) -> None:
        """Fetch a coin's size/price rules (LOT_SIZE, PRICE_FILTER, min notional) when they were not loaded at start-up."""
        from .universe import _lot_filters, _tick_size
        path = "/api/v3/exchangeInfo" if market == "spot" else "/fapi/v1/exchangeInfo"
        try:
            j = await self.accounts[market].public(path, {"symbol": symbol} if market == "spot" else None)
        except TradeError as e:
            raise TradeError(f"Could not load Binance's size/price rules for {symbol}: {e}") from e
        m = next((x for x in j.get("symbols", []) if x.get("symbol") == symbol), None)
        if m is None:
            raise TradeError(f"{symbol} is not tradable on this Binance {market} account.")
        info.tick_size = _tick_size(m)
        for k, v in _lot_filters(m).items():
            setattr(info, k, v)
        if info.step_size <= 0 or info.tick_size <= 0:
            raise TradeError(f"Binance gave no size/price rules for {symbol}.")

    async def cancel(self, market: str, symbol: str, order_id: int) -> dict:
        self._need()
        self._info(market, symbol)
        path = "/api/v3/order" if market == "spot" else "/fapi/v1/order"
        res = await self.accounts[market].request("DELETE", path, {"symbol": symbol, "orderId": int(order_id)})
        self._log({"action": "cancel", "market": market, "symbol": symbol, "orderId": order_id, "result": res})
        return {"ok": True, "order": res}

    async def get_order(self, market: str, symbol: str, order_id: int) -> dict:
        self._need()
        path = "/api/v3/order" if market == "spot" else "/fapi/v1/order"
        return await self.accounts[market].request("GET", path, {"symbol": symbol, "orderId": int(order_id)})

    async def fills(self, market: str, days: int = 7) -> dict:
        """Your own fills of the last days and the coins that were read. Futures: every coin with a fee or profit in
        that time. Spot: coins you hold plus the biggest coins. Every fill in the window is read (more than 1000 per
        coin are fetched in smaller time slices); "start" is each position when the window began, worked out from
        what is open now, or None when not every fill could be read."""
        self._need()
        acc = self.accounts[market]
        now = int(time.time() * 1000)
        since = now - max(1, min(7, days)) * 86_400_000
        complete = True
        if market == "futures":
            income = await acc.request("GET", "/fapi/v1/income", {"limit": 1000, "startTime": since})
            if len(income or []) >= 1000:
                complete = False  # the list of coins may be cut short (1000 is the most this call returns)
            syms = sorted({str(i.get("symbol")) for i in income or [] if i.get("symbol") and int(i.get("time") or 0) >= since})
        else:
            bal = await self.account("spot")
            held = [b["asset"] + "USDT" for b in bal["balances"] if b["asset"] not in ("USDT", "USDC", "FDUSD")]
            syms = list(dict.fromkeys(held + ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT"]))
        syms = syms[:20]  # each call costs request weight; 20 coins stays far under Binance's limits
        path = "/fapi/v1/userTrades" if market == "futures" else "/api/v3/myTrades"
        span = 7 * 86_400_000 - 1 if market == "futures" else 86_400_000 - 1  # the widest time range each call takes
        budget = {"left": 150}

        async def get(sym: str, a: int | None = None, b: int | None = None) -> list[dict]:
            budget["left"] -= 1
            p: dict[str, Any] = {"symbol": sym, "limit": 1000}
            if a is not None:
                p["startTime"], p["endTime"] = a, b
            return list(await acc.request("GET", path, p) or [])

        async def sliced(sym: str, a: int, b: int) -> list[dict]:
            """Every fill from a to b: a slice that comes back full (1000) is split in two and read again."""
            nonlocal complete
            if budget["left"] <= 0:
                complete = False
                return []
            rows = await get(sym, a, b)
            if len(rows) < 1000 or b - a < 2_000:
                if len(rows) >= 1000:
                    complete = False
                return rows
            mid = (a + b) // 2
            return await sliced(sym, a, mid) + await sliced(sym, mid + 1, b)

        out: list[dict] = []
        for sym in syms:
            try:
                rows = await get(sym)  # the newest 1000: usually the whole window in one call
                if len(rows) >= 1000:
                    oldest = min(int(r.get("time") or 0) for r in rows)
                    a = since
                    while a <= oldest and budget["left"] > 0:  # read the older part in slices the API accepts
                        b = min(a + span, oldest)
                        rows += await sliced(sym, a, b)
                        a = b + 1
                    if a <= oldest:
                        complete = False
            except TradeError as e:
                if "-1121" in str(e):  # not a coin on this exchange
                    continue
                raise
            seen: set = set()
            for r in rows:
                if int(r.get("time") or 0) >= since and r.get("id") not in seen:
                    seen.add(r.get("id"))
                    out.append(r)
        start = None
        if complete:
            if market == "futures":
                risk = await acc.request("GET", "/fapi/v2/positionRisk")
                now_pos = {}
                for p in risk or []:
                    ps = str(p.get("positionSide") or "BOTH").upper()
                    k = f"{p['symbol']}|{ps}" if ps in ("LONG", "SHORT") else p["symbol"]
                    now_pos[k] = float(p.get("positionAmt") or 0)
            else:
                held_qty = {b["asset"] + "USDT": b["free"] + b["locked"] for b in bal["balances"]}
                now_pos = {s: held_qty.get(s, 0.0) for s in syms}
            from .journal import start_positions
            start = start_positions(out, now_pos, market)
        return {"fills": out, "symbols": syms, "start": start, "complete": complete}

    async def open_orders(self, market: str, symbol: str | None = None) -> list[dict]:
        self._need()
        path = "/api/v3/openOrders" if market == "spot" else "/fapi/v1/openOrders"
        res = await self.accounts[market].request("GET", path, {"symbol": symbol} if symbol else None)
        return [{
            "orderId": o.get("orderId"), "symbol": o.get("symbol"), "side": o.get("side"), "type": o.get("type"),
            "price": float(o.get("price") or 0), "qty": float(o.get("origQty") or 0), "filled": float(o.get("executedQty") or 0),
            "time": o.get("time") or o.get("updateTime"), "reduceOnly": o.get("reduceOnly", False),
        } for o in res]

    async def account(self, market: str) -> dict:
        self._need()
        acc = self.accounts[market]
        if market == "spot":
            res = await acc.request("GET", "/api/v3/account", {"omitZeroBalances": "true"})
            bals = []
            for b in res.get("balances", []):
                free, locked = float(b["free"]), float(b["locked"])
                if free + locked <= 0:
                    continue
                asset = b["asset"]
                px = 1.0 if asset in ("USDT", "USDC", "FDUSD") else float(self.price_fn("spot", asset + "USDT") or 0)
                bals.append({"asset": asset, "free": free, "locked": locked, "usd": round((free + locked) * px, 2) if px else None})
            bals.sort(key=lambda x: -(x["usd"] or 0))
            return {"market": "spot", "balances": bals, "total_usd": round(sum(b["usd"] or 0 for b in bals), 2)}
        res = await acc.request("GET", "/fapi/v3/account")
        risk = await acc.request("GET", "/fapi/v2/positionRisk")  # has entry price, leverage, liquidation price
        positions = []
        for p in risk:
            amt = float(p.get("positionAmt") or 0)
            if amt == 0:
                continue
            sym = p["symbol"]
            mark = float(self.price_fn("futures", sym) or 0) or float(p.get("markPrice") or 0)
            entry = float(p.get("entryPrice") or 0)
            pnl = float(p.get("unRealizedProfit") or p.get("unrealizedProfit") or 0)
            if not pnl and entry and mark:
                pnl = (mark - entry) * amt
            positions.append({
                "symbol": sym, "side": "LONG" if amt > 0 else "SHORT", "qty": abs(amt), "entry": entry, "mark": mark,
                "pnl": round(pnl, 2), "notional": round(abs(amt) * mark, 2),
                "leverage": int(float(p.get("leverage") or 0)) or None, "liq": float(p.get("liquidationPrice") or 0) or None,
            })
        return {
            "market": "futures",
            "wallet": float(res.get("totalWalletBalance") or 0),
            "available": float(res.get("availableBalance") or 0),
            "unrealized": float(res.get("totalUnrealizedProfit") or 0),
            "positions": positions,
        }

    async def close_position(self, symbol: str) -> dict:
        """Market order that closes the whole futures position (reduce-only, allowed above MAX_ORDER_USD)."""
        self._need()
        acc = await self.account("futures")
        pos = next((p for p in acc["positions"] if p["symbol"] == symbol), None)
        if not pos:
            raise TradeError(f"No open {symbol} position.")
        return await self.place({"market": "futures", "symbol": symbol, "type": "MARKET",
                                 "side": "SELL" if pos["side"] == "LONG" else "BUY", "qty": pos["qty"], "reduce_only": True})

    async def set_leverage(self, symbol: str, leverage: int) -> dict:
        self._need()
        self._info("futures", symbol)
        lev = int(leverage)
        if lev < 1 or lev > self.cfg.max_leverage:
            raise TradeError(f"Leverage must be between 1 and {self.cfg.max_leverage} (MAX_LEVERAGE).")
        res = await self.accounts["futures"].request("POST", "/fapi/v1/leverage", {"symbol": symbol, "leverage": lev})
        self._log({"action": "leverage", "symbol": symbol, "leverage": lev, "result": res})
        return {"ok": True, "leverage": res.get("leverage", lev)}
