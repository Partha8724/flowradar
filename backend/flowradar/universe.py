"""Picks the top-N USDT coins by 24h quote volume (spot and USD-M futures)."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

import json

from .binance_rest import BinanceREST

# what the loader is doing right now (shown on /api/health, helps when a server is slow or blocked)
STAGE: dict[str, str] = {}

log = logging.getLogger("flowradar.universe")

# Base assets that are stablecoins / fiat - they never show "real" buying pressure.
STABLE_BASES = {
    "USDC", "FDUSD", "TUSD", "BUSD", "DAI", "USDP", "USDE", "USDS", "EUR", "EURI", "AEUR",
    "XUSD", "USD1", "PYUSD", "RLUSD", "BFUSD", "GBP", "TRY", "BRL", "UST", "USTC",
}


@dataclass
class SymbolInfo:
    symbol: str
    base: str
    quote: str
    market: str  # "spot" | "futures"
    tick_size: float = 0.0
    quote_volume_24h: float = 0.0
    extra: bool = False  # forced include (e.g. gold/silver perps)
    step_size: float = 0.0  # order quantity step (LOT_SIZE)
    min_qty: float = 0.0
    market_step: float = 0.0  # MARKET_LOT_SIZE step (market orders), 0 = same as step_size
    min_notional: float = 0.0  # smallest order value in USDT


@dataclass
class Universe:
    spot: dict[str, SymbolInfo] = field(default_factory=dict)
    futures: dict[str, SymbolInfo] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)  # market -> problem (other market still works)

    def get(self, market: str) -> dict[str, SymbolInfo]:
        return self.spot if market == "spot" else self.futures


def _tick_size(sym: dict) -> float:
    for f in sym.get("filters", []):
        if f.get("filterType") == "PRICE_FILTER":
            try:
                return float(f["tickSize"])
            except (KeyError, ValueError):
                return 0.0
    return 0.0


def _lot_filters(sym: dict) -> dict:
    out = {"step_size": 0.0, "min_qty": 0.0, "market_step": 0.0, "min_notional": 0.0}
    for f in sym.get("filters", []):
        t = f.get("filterType")
        try:
            if t == "LOT_SIZE":
                out["step_size"] = float(f["stepSize"])
                out["min_qty"] = float(f["minQty"])
            elif t == "MARKET_LOT_SIZE":
                out["market_step"] = float(f["stepSize"])
            elif t in ("MIN_NOTIONAL", "NOTIONAL"):
                v = f.get("minNotional", f.get("notional"))
                if v is not None:
                    out["min_notional"] = float(v)
        except (KeyError, ValueError):
            pass
    return out


# Crypto coins whose name ends in "B" and that are not stock tokens (keep this list short and explicit).
CRYPTO_B = {"BNB", "ARB", "SAHARB", "PLB", "MOB", "SNB", "KMNB"}


def is_stock_token(base: str) -> bool:
    """Binance tokenized stocks and ETFs (NVDAB, SOXLB, SNDKB ...): a US ticker plus "B". Not crypto, and their
    1-hour candles follow the stock market's hours, so the crypto signal rules don't apply to them."""
    return len(base) >= 4 and base.endswith("B") and base.isalpha() and base not in CRYPTO_B


def _is_leveraged_token(base: str) -> bool:
    return base.endswith(("UP", "DOWN", "BULL", "BEAR")) and len(base) > 4


# Binance futures lists some meme coins per 1000 (or 1M) units, e.g. SHIB -> 1000SHIBUSDT
UNIT_PREFIXES = ("1000", "1000000", "1M")


def select_top(
    exchange_info: dict,
    tickers: list[dict],
    market: str,
    top_n: int,
    extra: list[str] | None = None,
    include_tradfi: bool = False,
) -> dict[str, SymbolInfo]:
    """Pure function (easy to test): filter tradable USDT pairs and keep the top N by quote volume."""
    extra = extra or []
    meta: dict[str, dict] = {}
    for s in exchange_info.get("symbols", []):
        if s.get("quoteAsset") != "USDT" or s.get("status") != "TRADING":
            continue
        ctype = s.get("contractType")
        if market == "futures" and s["symbol"] not in extra:
            if ctype not in (None, "PERPETUAL", "TRADIFI_PERPETUAL"):
                continue  # dated quarterly contracts
            if ctype == "TRADIFI_PERPETUAL" and not include_tradfi:
                continue  # stocks / ETFs - not crypto
        if market == "futures" and s["symbol"] in extra and ctype not in (None, "PERPETUAL", "TRADIFI_PERPETUAL"):
            continue
        if market == "spot" and not s.get("isSpotTradingAllowed", True):
            continue
        meta[s["symbol"]] = s

    vols: list[tuple[float, str]] = []
    for t in tickers:
        sym = t.get("symbol")
        if sym not in meta:
            continue
        base = meta[sym]["baseAsset"]
        if base in STABLE_BASES or _is_leveraged_token(base):
            continue
        try:
            qv = float(t.get("quoteVolume", 0))
        except ValueError:
            qv = 0.0
        vols.append((qv, sym))
    vols.sort(reverse=True)

    out: dict[str, SymbolInfo] = {}
    qv_by_sym = {sym: qv for qv, sym in vols}
    for qv, sym in vols[:top_n]:
        m = meta[sym]
        out[sym] = SymbolInfo(sym, m["baseAsset"], m["quoteAsset"], market, _tick_size(m), qv, **_lot_filters(m))
    for sym in extra:
        if sym not in meta and market == "futures":
            # SHIBUSDT -> 1000SHIBUSDT, PEPEUSDT -> 1000PEPEUSDT ...
            alt = next((p + sym for p in UNIT_PREFIXES if p + sym in meta), None)
            if alt:
                sym = alt
        if sym in out:
            out[sym].extra = True
            continue
        if sym in meta:
            m = meta[sym]
            out[sym] = SymbolInfo(sym, m["baseAsset"], m["quoteAsset"], market, _tick_size(m), qv_by_sym.get(sym, 0.0), True, **_lot_filters(m))
        else:
            log.info("Symbol %s is not listed on Binance %s - skipped", sym, market)
    return out


async def tickers_from_stream(session, ws_base: str, timeout: float = 15.0) -> list[dict]:  # type: ignore[no-untyped-def]
    """Plan B: the all-market mini-ticker stream gives every symbol + 24h quote volume, without the REST API."""
    import aiohttp

    url = ws_base.rstrip("/") + "/ws/!miniTicker@arr"
    async with session.ws_connect(url, timeout=aiohttp.ClientWSTimeout(ws_close=1)) as ws:
        msg = await ws.receive(timeout=timeout)
        data = json.loads(msg.data)
    return [{"symbol": t["s"], "quoteVolume": t.get("q", "0")} for t in data if "s" in t]


def info_from_tickers(tick: list[dict]) -> dict:
    """Minimal exchange info when the real one can't be downloaded (no trading rules - view only)."""
    out = []
    for t in tick:
        sym = t["symbol"]
        if sym.endswith("USDT") and len(sym) > 4:
            out.append({"symbol": sym, "baseAsset": sym[:-4], "quoteAsset": "USDT", "status": "TRADING"})
    return {"symbols": out}


async def load_universe(
    spot: BinanceREST | None, fut: BinanceREST | None, top_n: int, futures_extra: list[str],
    popular: list[str] | None = None, include_tradfi: bool = False, spot_ws: str | None = None,
    futures_ws: str | None = None,
) -> Universe:
    popular = popular or []
    u = Universe()
    if spot is not None:
        try:
            STAGE["spot"] = "downloading 24h tickers"
            tick = await spot.get("/api/v3/ticker/24hr", {"type": "MINI"}, retries=3)
            # only ask for the trading rules of likely candidates (the full list is many MB - slow on small servers)
            usdt = sorted((t for t in tick if str(t.get("symbol", "")).endswith("USDT")),
                          key=lambda t: float(t.get("quoteVolume") or 0), reverse=True)
            wanted = list(dict.fromkeys([t["symbol"] for t in usdt[: top_n * 2 + 20]] + list(popular)))
            known = {t["symbol"] for t in tick}
            wanted = [w for w in wanted if w in known]
            STAGE["spot"] = f"downloading trading rules for {len(wanted)} coins"
            try:
                info = await spot.get("/api/v3/exchangeInfo", {"symbols": json.dumps(wanted, separators=(",", ":"))}, retries=3)
            except Exception as e:
                if "400" not in str(e):
                    raise
                # one coin in the list was delisted/paused -> Binance refuses the whole list; take the full rule book instead
                log.info("Spot exchangeInfo refused the coin list (%s) - loading all trading rules", str(e)[:120])
                info = await spot.get("/api/v3/exchangeInfo", retries=3)
            u.spot = select_top(info, tick, "spot", top_n, popular)
            STAGE["spot"] = f"loaded {len(u.spot)} coins"
            log.info("Spot universe: %d symbols (top: %s)", len(u.spot), ", ".join(list(u.spot)[:8]))
        except Exception as e:
            log.warning("Spot REST failed (%s) - trying the live price stream instead", e)
            try:
                STAGE["spot"] = "REST refused - loading coin list from the live stream"
                tick = await tickers_from_stream(spot.session, spot_ws or "wss://data-stream.binance.vision:443")
                u.spot = select_top(info_from_tickers(tick), tick, "spot", top_n, popular)
                STAGE["spot"] = f"loaded {len(u.spot)} coins from the live stream (REST blocked: candles/today totals may be missing)"
                log.info("Spot universe from stream: %d symbols", len(u.spot))
            except Exception as e2:
                u.errors["spot"] = f"Spot: {e} | live stream also failed: {e2}"
                STAGE["spot"] = f"failed: {e}"
                log.error("Spot market unavailable: %s / %s", e, e2)
    if fut is not None:
        try:
            STAGE["futures"] = "downloading trading rules"
            info = await fut.get("/fapi/v1/exchangeInfo", retries=3)
            STAGE["futures"] = "downloading 24h tickers"
            tick = await fut.get("/fapi/v1/ticker/24hr", retries=3)
            u.futures = select_top(info, tick, "futures", top_n, list(dict.fromkeys(futures_extra + popular)), include_tradfi)
            STAGE["futures"] = f"loaded {len(u.futures)} coins"
            log.info("Futures universe: %d symbols (top: %s)", len(u.futures), ", ".join(list(u.futures)[:8]))
        except Exception as e:
            log.warning("Futures REST failed (%s) - trying the live price stream instead", e)
            try:
                STAGE["futures"] = "REST refused - loading coin list from the live stream"
                tick = await tickers_from_stream(fut.session, futures_ws or "wss://fstream.binance.com/market")
                u.futures = select_top(info_from_tickers(tick), tick, "futures", top_n,
                                       list(dict.fromkeys(futures_extra + popular)), include_tradfi)
                STAGE["futures"] = f"loaded {len(u.futures)} coins from the live stream (REST blocked: candles/open interest may be missing)"
                log.info("Futures universe from stream: %d symbols", len(u.futures))
            except Exception as e2:
                u.errors["futures"] = f"Futures: {e} | live stream also failed: {e2}"
                STAGE["futures"] = f"failed: {e}"
                log.error("Futures market unavailable: %s / %s", e, e2)
    return u
