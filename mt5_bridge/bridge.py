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
SERVER_URL = os.environ.get("SERVER_URL", "ws://127.0.0.1:8080/ingest/mt5")
TOKEN = os.environ.get("BRIDGE_TOKEN", "")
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
BOOK_EVERY_MS = int(os.environ.get("BOOK_EVERY_MS", "500"))


def init_mt5() -> None:
    kwargs = {}
    if MT5_PATH:
        kwargs["path"] = MT5_PATH
    if MT5_LOGIN and MT5_PASSWORD and MT5_SERVER:
        kwargs.update(login=int(MT5_LOGIN), password=MT5_PASSWORD, server=MT5_SERVER)
    if not mt5.initialize(**kwargs):
        raise SystemExit(f"MT5 initialize failed: {mt5.last_error()} - is the terminal installed and logged in?")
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

    last_msc = {c: int((datetime.now(timezone.utc) - timedelta(seconds=5)).timestamp() * 1000) for c in mapping}
    acc = mt5.account_info()
    from urllib.parse import quote
    url = SERVER_URL + ("&" if "?" in SERVER_URL else "?") + "token=" + quote(TOKEN, safe="")
    backoff = 1
    while True:
        try:
            async with websockets.connect(url, ping_interval=20, max_size=2**22) as ws:
                log.info("Connected to FlowRadar at %s", SERVER_URL)
                backoff = 1
                await ws.send(json.dumps({
                    "type": "hello", "broker": acc.company if acc else "", "server": acc.server if acc else "",
                    "terminal": "MT5", "symbols": mapping,
                }))
                last_book = 0.0
                last_info = 0.0
                while True:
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
        except (OSError, websockets.WebSocketException) as e:
            log.warning("Server connection lost (%s); retrying in %ss", e, backoff)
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
