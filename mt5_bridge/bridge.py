"""MT5 -> FlowRadar bridge (runs on Windows next to an open MetaTrader 5 terminal).

Reads live XAUUSD / XAGUSD ticks (and market depth, if your broker provides it) from MT5
and streams them to the FlowRadar server over a WebSocket.

Usage (PowerShell):
    pip install -r requirements.txt
    copy .env.example .env    # then edit SERVER_URL and BRIDGE_TOKEN
    python bridge.py
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import MetaTrader5 as mt5  # Windows-only package from MetaQuotes
import websockets

from orders import account_mode_name, lots_for_risk, trading_allowed, valid_stops

log = logging.getLogger("mt5-bridge")


def load_env() -> None:
    env = Path(__file__).with_name(".env")
    if env.is_file():
        for line in env.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"'))


load_env()
# One or more FlowRadar servers, comma separated (e.g. your PC and your website). Each gets prices and candles.
SERVER_URL = os.environ.get("SERVER_URL", "ws://127.0.0.1:8080/ingest/mt5")
SERVERS = [u.strip() for u in SERVER_URL.split(",") if u.strip()]
TOKEN = os.environ.get("BRIDGE_TOKEN", "")
# Optional: a different password per server, in the same order as SERVER_URL (empty = BRIDGE_TOKEN)
TOKENS = [t.strip() for t in os.environ.get("BRIDGE_TOKENS", "").split(",")]
# Only ONE server may send orders, so a trade is never doubled: its number in the SERVER_URL list (1 = first)
TRADE_FROM = int(os.environ.get("MT5_TRADE_FROM", "1"))
DEFAULT_SYMBOLS = (
    "XAUUSD,XAGUSD,"  # gold, silver
    "EURUSD,GBPUSD,USDJPY,USDCHF,AUDUSD,USDCAD,NZDUSD,"  # majors
    "EURJPY,GBPJPY,EURGBP,AUDJPY,EURAUD,GBPAUD,"  # popular crosses
    "USDINR,USOIL,US30,NAS100,SPX500"  # used only if your broker has them
)
SYMBOLS = [s.strip() for s in os.environ.get("SYMBOLS", DEFAULT_SYMBOLS).split(",") if s.strip()]
INFO_EVERY_SEC = 30
MT5_PATH = os.environ.get("MT5_PATH") or None  # path to terminal64.exe if not default
MT5_LOGIN = os.environ.get("MT5_LOGIN")
MT5_PASSWORD = os.environ.get("MT5_PASSWORD")
MT5_SERVER = os.environ.get("MT5_SERVER")
POLL_MS = int(os.environ.get("POLL_MS", "100"))
# ---- trading by FlowRadar's bots (OFF unless you change it) ----
MT5_TRADING = os.environ.get("MT5_TRADING", "off")  # off | demo | real
MT5_MAX_LOTS = float(os.environ.get("MT5_MAX_LOTS", "0.10"))
MT5_MAX_ORDERS_DAY = int(os.environ.get("MT5_MAX_ORDERS_DAY", "20"))
MAGIC = int(os.environ.get("MT5_MAGIC", "880017"))  # marks FlowRadar's own positions
RATES_BARS = 400  # closed hourly candles sent at start-up
BOOK_EVERY_MS = int(os.environ.get("BOOK_EVERY_MS", "500"))


def init_mt5() -> None:
    kwargs = {}
    if MT5_PATH:
        kwargs["path"] = MT5_PATH
    if MT5_LOGIN and MT5_PASSWORD and MT5_SERVER:
        kwargs.update(login=int(MT5_LOGIN), password=MT5_PASSWORD, server=MT5_SERVER)
    # MT5 can be slow to answer while it starts, updates or shows a window that waits for a click:
    # wait longer and try again for about 5 minutes before giving up
    kwargs["timeout"] = 120_000
    for attempt in range(1, 11):
        if mt5.initialize(**kwargs):
            break
        err = mt5.last_error()
        mt5.shutdown()
        log.warning("MT5 did not answer (%s), try %d of 10. Check: MetaTrader 5 (the Windows program, not the web terminal) "
                    "is open and logged in, no window inside it is waiting for a click, and it is not 'Run as administrator'.", err, attempt)
        time.sleep(20)
    else:
        raise SystemExit(f"MT5 initialize failed: {mt5.last_error()} - open MetaTrader 5 (the Windows program), log in, "
                         "close any window inside it, then start the bridge again. With more than one MT5 installed, "
                         "set MT5_PATH in mt5_bridge\\.env to the right terminal64.exe.")
    info = mt5.terminal_info()
    acc = mt5.account_info()
    log.info("Connected to MT5: %s | broker %s | server %s", info.name if info else "?", acc.company if acc else "?", acc.server if acc else "?")


def resolve_symbol(canonical: str) -> str | None:
    """Brokers name gold differently: XAUUSD, XAUUSD.m, XAUUSDm, GOLD ... find the best match."""
    if mt5.symbol_info(canonical) is not None:
        return canonical
    aliases = {
        "XAUUSD": ["GOLD"], "XAGUSD": ["SILVER"], "USOIL": ["XTIUSD", "WTI", "USCRUDE"],
        "US30": ["DJ30", "DJI", "WS30"], "NAS100": ["USTEC", "NDX", "US100"], "SPX500": ["US500", "SP500"],
    }.get(canonical, [])
    candidates = mt5.symbols_get() or []
    names = [s.name for s in candidates]
    for n in names:
        if n.upper().startswith(canonical) or any(n.upper().startswith(a) for a in aliases):
            return n
    return None


def symbol_info_items(mapping: dict[str, str]) -> list[dict]:
    """Digits, description and today's opening price (for the daily % change)."""
    items = []
    for canon, broker in mapping.items():
        info = mt5.symbol_info(broker)
        day = mt5.copy_rates_from_pos(broker, mt5.TIMEFRAME_D1, 0, 1)
        items.append({
            "symbol": canon,
            "description": getattr(info, "description", "") if info else "",
            "path": getattr(info, "path", "") if info else "",
            "digits": getattr(info, "digits", 5) if info else 5,
            "point": getattr(info, "point", 0.0) if info else 0.0,
            "day_open": float(day[0]["open"]) if day is not None and len(day) else 0.0,
        })
    return items


def account_view(may_trade: bool = True) -> dict:
    a = mt5.account_info()
    if a is None:
        return {}
    ok, why = trading_allowed(MT5_TRADING, a.trade_mode)
    if ok and not may_trade:
        ok, why = False, f"Another FlowRadar server trades this account (MT5_TRADE_FROM={TRADE_FROM} in mt5_bridge/.env)."
    poss = [p for p in (mt5.positions_get() or []) if p.magic == MAGIC]
    return {"login": a.login, "server": a.server, "company": a.company, "mode": account_mode_name(a.trade_mode),
            "currency": a.currency, "balance": a.balance, "equity": a.equity, "margin_free": a.margin_free, "leverage": a.leverage,
            "trade_allowed": bool(a.trade_allowed) and ok, "trading": MT5_TRADING, "why": why,
            "positions": [{"ticket": p.ticket, "symbol": p.symbol, "side": "BUY" if p.type == 0 else "SELL", "volume": p.volume,
                           "open": p.price_open, "sl": p.sl, "tp": p.tp, "profit": p.profit, "comment": p.comment, "time": p.time} for p in poss]}


def closed_rates(broker: str, n: int) -> list[list[float]]:
    """The last n CLOSED hourly candles (position 1 skips the candle still forming)."""
    r = mt5.copy_rates_from_pos(broker, mt5.TIMEFRAME_H1, 1, n)
    if r is None:
        return []
    return [[int(x["time"]) * 1000, float(x["open"]), float(x["high"]), float(x["low"]), float(x["close"]), float(x["tick_volume"]), float(x["spread"])] for x in r]


ORDERS_TODAY = {"day": "", "n": 0}


def filling_for(info) -> int:  # type: ignore[no-untyped-def]
    fm = int(getattr(info, "filling_mode", 0))
    if fm & 1:
        return mt5.ORDER_FILLING_FOK
    if fm & 2:
        return mt5.ORDER_FILLING_IOC
    return mt5.ORDER_FILLING_RETURN


def run_command(cmd: dict, mapping: dict[str, str]) -> dict:
    """Execute one command from FlowRadar. Every safety rule is checked here, on your PC."""
    out = {"type": "result", "id": cmd.get("id"), "ok": False}
    a = mt5.account_info()
    if a is None:
        return {**out, "error": "MT5 is not connected."}
    allowed, why = trading_allowed(MT5_TRADING, a.trade_mode)
    if not allowed and cmd.get("cmd") != "close_all":
        return {**out, "error": why}
    kind = cmd.get("cmd")
    if kind == "order":
        day = time.strftime("%Y-%m-%d")
        if ORDERS_TODAY["day"] != day:
            ORDERS_TODAY.update(day=day, n=0)
        if ORDERS_TODAY["n"] >= MT5_MAX_ORDERS_DAY:
            return {**out, "error": f"Daily cap of {MT5_MAX_ORDERS_DAY} orders reached (MT5_MAX_ORDERS_DAY)."}
        broker = mapping.get(str(cmd.get("symbol")))
        info = mt5.symbol_info(broker) if broker else None
        tick = mt5.symbol_info_tick(broker) if broker else None
        if not info or not tick:
            return {**out, "error": f"{cmd.get('symbol')} is not available on this account."}
        side = cmd.get("side")
        price = tick.ask if side == "BUY" else tick.bid
        sl, tp = float(cmd.get("sl") or 0), float(cmd.get("tp") or 0) or None
        bad = valid_stops(side, price, sl, tp)
        if bad:
            return {**out, "error": bad}
        lots = lots_for_risk(float(cmd.get("risk_money") or 0), price, sl, info.trade_tick_size, info.trade_tick_value,
                             info.volume_min, info.volume_max, info.volume_step, MT5_MAX_LOTS)
        if lots <= 0:
            return {**out, "error": "The smallest lot would risk too much for this stop - order skipped."}
        req = {"action": mt5.TRADE_ACTION_DEAL, "symbol": broker, "volume": lots, "type": mt5.ORDER_TYPE_BUY if side == "BUY" else mt5.ORDER_TYPE_SELL,
               "price": price, "sl": round(sl, info.digits), "deviation": 20, "magic": MAGIC, "comment": str(cmd.get("comment", "FlowRadar"))[:30],
               "type_time": mt5.ORDER_TIME_GTC, "type_filling": filling_for(info)}
        if tp:
            req["tp"] = round(tp, info.digits)
        r = mt5.order_send(req)
        if r is None or r.retcode != mt5.TRADE_RETCODE_DONE:
            return {**out, "error": f"MT5 refused the order: {getattr(r, 'comment', mt5.last_error())} ({getattr(r, 'retcode', '?')})"}
        ORDERS_TODAY["n"] += 1
        return {**out, "ok": True, "ticket": r.order, "price": r.price, "volume": r.volume}
    if kind in ("modify", "close"):
        pos = next((p for p in (mt5.positions_get(ticket=int(cmd.get("ticket") or 0)) or []) if p.magic == MAGIC), None)
        if pos is None:
            return {**out, "error": "No FlowRadar position with that ticket (it may have hit its stop or target)."}
        if kind == "modify":
            r = mt5.order_send({"action": mt5.TRADE_ACTION_SLTP, "position": pos.ticket, "symbol": pos.symbol,
                                "sl": float(cmd.get("sl") or pos.sl), "tp": float(cmd.get("tp") or pos.tp), "magic": MAGIC})
        else:
            r = close_position(pos)
        ok = r is not None and r.retcode == mt5.TRADE_RETCODE_DONE
        return {**out, "ok": ok, "ticket": pos.ticket, "error": "" if ok else f"MT5: {getattr(r, 'comment', mt5.last_error())}"}
    if kind == "close_all":
        n = 0
        for pos in [p for p in (mt5.positions_get() or []) if p.magic == MAGIC]:
            r = close_position(pos)
            n += int(r is not None and r.retcode == mt5.TRADE_RETCODE_DONE)
        return {**out, "ok": True, "closed": n}
    return {**out, "error": f"Unknown command {kind}"}


def close_position(pos):  # type: ignore[no-untyped-def]
    tick = mt5.symbol_info_tick(pos.symbol)
    info = mt5.symbol_info(pos.symbol)
    sell = pos.type == 0
    return mt5.order_send({"action": mt5.TRADE_ACTION_DEAL, "position": pos.ticket, "symbol": pos.symbol, "volume": pos.volume,
                           "type": mt5.ORDER_TYPE_SELL if sell else mt5.ORDER_TYPE_BUY, "price": tick.bid if sell else tick.ask,
                           "deviation": 20, "magic": MAGIC, "comment": "FlowRadar close", "type_time": mt5.ORDER_TIME_GTC,
                           "type_filling": filling_for(info)})


async def listen(ws, mapping: dict[str, str], may_trade: bool) -> None:  # type: ignore[no-untyped-def]
    """Commands from FlowRadar (orders, stop moves, closes). Each one gets a result back."""
    async for raw in ws:
        try:
            cmd = json.loads(raw)
        except ValueError:
            continue
        if cmd.get("type") != "command":
            continue
        if may_trade:
            res = run_command(cmd, mapping)
        else:
            res = {"type": "result", "id": cmd.get("id"), "ok": False,
                   "error": f"This server may not trade: MT5_TRADE_FROM={TRADE_FROM} in mt5_bridge/.env picks the server that trades."}
        log.info("command %s %s -> %s", cmd.get("cmd"), cmd.get("symbol", cmd.get("ticket", "")), "ok" if res.get("ok") else res.get("error"))
        await ws.send(json.dumps(res))
        await ws.send(json.dumps({"type": "account", **account_view(may_trade)}))


async def run() -> None:
    init_mt5()
    mapping: dict[str, str] = {}
    for canon in SYMBOLS:
        broker = resolve_symbol(canon)
        if not broker:
            log.info("Symbol %s not offered by your broker - skipping", canon)
            continue
        if not mt5.symbol_select(broker, True):
            log.error("Could not add %s to Market Watch: %s", broker, mt5.last_error())
            continue
        mapping[canon] = broker
        log.info("%s -> broker symbol %s", canon, broker)
    if not mapping:
        raise SystemExit("No symbols available")

    has_book: dict[str, bool] = {}
    for canon, broker in mapping.items():
        has_book[canon] = bool(mt5.market_book_add(broker))
        log.info("%s market depth: %s", broker, "available" if has_book[canon] else "not provided by broker")

    await asyncio.gather(*(serve(i + 1, u, mapping, has_book) for i, u in enumerate(SERVERS)))


async def serve(n: int, server: str, mapping: dict[str, str], has_book: dict[str, bool]) -> None:
    """Stream to one FlowRadar server, reconnecting forever. Only server number MT5_TRADE_FROM may trade."""
    may_trade = n == TRADE_FROM
    token = TOKENS[n - 1] if len(TOKENS) >= n and TOKENS[n - 1] else TOKEN
    last_msc = {c: int((datetime.now(timezone.utc) - timedelta(seconds=5)).timestamp() * 1000) for c in mapping}
    acc = mt5.account_info()
    from urllib.parse import quote
    url = server + ("&" if "?" in server else "?") + "token=" + quote(token, safe="")
    backoff = 1
    while True:
        try:
            async with websockets.connect(url, ping_interval=20, max_size=2**22) as ws:
                log.info("Connected to FlowRadar at %s%s", server, " (this server may trade)" if may_trade else " (prices only)")
                backoff = 1
                await ws.send(json.dumps({
                    "type": "hello", "broker": acc.company if acc else "", "server": acc.server if acc else "",
                    "terminal": "MT5", "symbols": mapping,
                }))
                await ws.send(json.dumps({"type": "account", **account_view(may_trade)}))
                for canon, broker in mapping.items():  # history for the strategy bots
                    await ws.send(json.dumps({"type": "rates", "symbol": canon, "tf": "1h", "bars": closed_rates(broker, RATES_BARS)}))
                last_bar = {c: (closed_rates(b, 1) or [[0]])[-1][0] for c, b in mapping.items()}
                listener = asyncio.create_task(listen(ws, mapping, may_trade))
                last_book = 0.0
                last_info = 0.0
                last_acc = time.time()
                while True:
                    if listener.done():
                        listener.result()  # re-raise a lost connection
                    if time.time() - last_acc >= 10:
                        last_acc = time.time()
                        await ws.send(json.dumps({"type": "account", **account_view(may_trade)}))
                        for canon, broker in mapping.items():  # a new hourly candle closed?
                            bars = closed_rates(broker, 3)
                            if bars and bars[-1][0] > last_bar.get(canon, 0):
                                last_bar[canon] = bars[-1][0]
                                await ws.send(json.dumps({"type": "rates", "symbol": canon, "tf": "1h", "bars": bars}))
                    if time.time() - last_info >= INFO_EVERY_SEC:
                        last_info = time.time()
                        await ws.send(json.dumps({"type": "info", "items": symbol_info_items(mapping)}))
                    items = []
                    for canon, broker in mapping.items():
                        frm = datetime.fromtimestamp(last_msc[canon] / 1000, tz=timezone.utc)
                        ticks = mt5.copy_ticks_from(broker, frm, 5000, mt5.COPY_TICKS_ALL)
                        if ticks is None:
                            continue
                        for t in ticks:
                            msc = int(t["time_msc"])
                            if msc <= last_msc[canon]:
                                continue
                            last_msc[canon] = msc
                            items.append({
                                "symbol": canon, "bid": float(t["bid"]), "ask": float(t["ask"]), "last": float(t["last"]),
                                "volume": float(t["volume_real"]) if "volume_real" in t.dtype.names else float(t["volume"]),
                                "time_msc": msc, "flags": int(t["flags"]),
                            })
                    if items:
                        await ws.send(json.dumps({"type": "ticks", "items": items}))
                    now = time.time() * 1000
                    if now - last_book >= BOOK_EVERY_MS:
                        last_book = now
                        for canon, broker in mapping.items():
                            if not has_book.get(canon):
                                continue
                            book = mt5.market_book_get(broker) or ()
                            bids = [[b.price, b.volume_dbl] for b in book if b.type in (mt5.BOOK_TYPE_BUY, mt5.BOOK_TYPE_BUY_MARKET)]
                            asks = [[b.price, b.volume_dbl] for b in book if b.type in (mt5.BOOK_TYPE_SELL, mt5.BOOK_TYPE_SELL_MARKET)]
                            if bids or asks:
                                bids.sort(key=lambda x: -x[0])
                                asks.sort(key=lambda x: x[0])
                                await ws.send(json.dumps({"type": "book", "symbol": canon, "bids": bids, "asks": asks}))
                    await asyncio.sleep(POLL_MS / 1000)
        except Exception as e:  # one server failing (wrong password, website asleep) never stops the others
            log.warning("Connection to %s lost (%s); retrying in %ss", server, e, backoff)
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 60)
            if mt5.terminal_info() is None:
                log.warning("MT5 terminal disconnected - reinitializing")
                mt5.shutdown()
                init_mt5()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if not TOKEN:
        raise SystemExit("Set BRIDGE_TOKEN in mt5_bridge/.env (must match MT5_BRIDGE_TOKEN on the server)")
    try:
        asyncio.run(run())
    finally:
        mt5.shutdown()
