"""Picks the top-N USDT coins by 24h quote volume (spot and USD-M futures)."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from .binance_rest import BinanceREST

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


@dataclass
class Universe:
    spot: dict[str, SymbolInfo] = field(default_factory=dict)
    futures: dict[str, SymbolInfo] = field(default_factory=dict)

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


def _is_leveraged_token(base: str) -> bool:
    return base.endswith(("UP", "DOWN", "BULL", "BEAR")) and len(base) > 4


def select_top(
    exchange_info: dict,
    tickers: list[dict],
    market: str,
    top_n: int,
    extra: list[str] | None = None,
) -> dict[str, SymbolInfo]:
    """Pure function (easy to test): filter tradable USDT pairs and keep the top N by quote volume."""
    extra = extra or []
    meta: dict[str, dict] = {}
    for s in exchange_info.get("symbols", []):
        if s.get("quoteAsset") != "USDT" or s.get("status") != "TRADING":
            continue
        if market == "futures" and s.get("contractType") not in (None, "PERPETUAL", "TRADIFI_PERPETUAL") and s["symbol"] not in extra:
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
        out[sym] = SymbolInfo(sym, m["baseAsset"], m["quoteAsset"], market, _tick_size(m), qv)
    for sym in extra:
        if sym in out:
            out[sym].extra = True
            continue
        if sym in meta:
            m = meta[sym]
            out[sym] = SymbolInfo(sym, m["baseAsset"], m["quoteAsset"], market, _tick_size(m), qv_by_sym.get(sym, 0.0), True)
        else:
            log.info("Symbol %s is not listed on Binance %s - skipped", sym, market)
    return out


async def load_universe(spot: BinanceREST | None, fut: BinanceREST | None, top_n: int, futures_extra: list[str], popular: list[str] | None = None) -> Universe:
    popular = popular or []
    u = Universe()
    if spot is not None:
        info = await spot.get("/api/v3/exchangeInfo", {"permissions": "SPOT"})
        tick = await spot.get("/api/v3/ticker/24hr")
        u.spot = select_top(info, tick, "spot", top_n, popular)
        log.info("Spot universe: %d symbols (top: %s)", len(u.spot), ", ".join(list(u.spot)[:8]))
    if fut is not None:
        info = await fut.get("/fapi/v1/exchangeInfo")
        tick = await fut.get("/fapi/v1/ticker/24hr")
        u.futures = select_top(info, tick, "futures", top_n, list(dict.fromkeys(futures_extra + popular)))
        log.info("Futures universe: %d symbols (top: %s)", len(u.futures), ", ".join(list(u.futures)[:8]))
    return u
