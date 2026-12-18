"""Collects live Binance data for one market (spot or USD-M futures)."""
from __future__ import annotations

import asyncio
import logging
import time
from array import array
from collections import OrderedDict, deque
from typing import Callable

import aiohttp

from .binance_rest import BinanceREST
from .config import Settings
from .engine import WINDOWS, SymbolFlow
from .bigorders import WallTracker
from .orderbook import LocalOrderBook, NeedResync, book_stats
from .streams import StreamClient
from .today import today_row
from .universe import SymbolInfo

log = logging.getLogger("flowradar.collector")

WhaleCallback = Callable[[dict], None]


def _chunks(items: list[str], n: int) -> list[list[str]]:
    return [items[i : i + n] for i in range(0, len(items), n)]


def _sym_from_stream(stream: str) -> str:
    return stream.split("@", 1)[0].upper()


class FocusBooks:
    """Full local order books (+ heatmap history) for a small set of symbols."""

    def __init__(self, market: str, session: aiohttp.ClientSession, rest: BinanceREST, ws_base: str, cfg: Settings) -> None:
        self.market = market
        self.rest = rest
        self.cfg = cfg
        self.books: "OrderedDict[str, LocalOrderBook]" = OrderedDict()
        self.pinned: set[str] = set()
        self.history: dict[str, deque] = {}
        self._snap_tasks: dict[str, asyncio.Task] = {}
        self.partial: set[str] = set()  # books fed by the top-20 stream (no REST snapshot available)
        self.client = StreamClient(session, ws_base, [], self._on_msg, f"{market}-books", on_connect=self._on_connect)

    @staticmethod
    def _stream(sym: str) -> str:
        return f"{sym.lower()}@depth@100ms"

    def start(self, pinned: list[str], allowed: set[str]) -> None:
        for s in pinned:
            if s in allowed:
                self.pinned.add(s)
                self.ensure(s)
        self.client.start()

    def ensure(self, sym: str) -> bool:
        """Start (or touch) a full book for sym. Evicts least-recently used non-pinned books."""
        if sym in self.books:
            self.books.move_to_end(sym)
            return True
        while len(self.books) >= self.cfg.max_focus_per_market:
            victim = next((s for s in self.books if s not in self.pinned), None)
            if victim is None:
                return False
            self.drop(victim)
        self.books[sym] = LocalOrderBook(self.market, sym)
        self.history[sym] = deque(maxlen=self.cfg.heatmap_history_sec)
        if self.partial:  # REST already failed for another coin -> don't wait, use the stream
            self.partial.add(sym)
            self.client.subscribe([f"{sym.lower()}@depth20@100ms"])
        else:
            self.client.subscribe([self._stream(sym)])
        return True

    def drop(self, sym: str) -> None:
        if sym in self.partial:
            self.partial.discard(sym)
            self.client.unsubscribe([f"{sym.lower()}@depth20@100ms"])
        self.books.pop(sym, None)
        self.history.pop(sym, None)
        t = self._snap_tasks.pop(sym, None)
        if t:
            t.cancel()
        self.client.unsubscribe([self._stream(sym)])

    async def _on_connect(self) -> None:
        for b in self.books.values():
            b.reset()

    def _on_msg(self, stream: str, data: dict) -> None:
        sym = _sym_from_stream(stream)
        book = self.books.get(sym)
        if book is None:
            return
        if sym in self.partial:
            # REST snapshots unavailable: show the top levels from the partial-depth stream instead
            if "@depth20" in stream:
                bids = data.get("bids") if "bids" in data else data.get("b", [])
                asks = data.get("asks") if "asks" in data else data.get("a", [])
                book.bids = {float(p): float(q) for p, q in bids if float(q) > 0}
                book.asks = {float(p): float(q) for p, q in asks if float(q) > 0}
                book.synced = True
            return
        try:
            book.on_event(data)
        except NeedResync as e:
            log.warning("%s -> resync", e)
            book.reset()
            book.on_event(data)
        if not book.synced and sym not in self._snap_tasks:
            self._snap_tasks[sym] = asyncio.create_task(self._sync(book))

    async def _sync(self, book: LocalOrderBook) -> None:
        try:
            await asyncio.sleep(1.0)  # let some events buffer first
            path = "/api/v3/depth" if self.market == "spot" else "/fapi/v1/depth"
            for attempt in range(6):
                snap = await self.rest.get(path, {"symbol": book.symbol, "limit": self.cfg.snapshot_limit})
                if book.apply_snapshot(snap):
                    log.info("[%s] %s order book synced (%d bids / %d asks)", self.market, book.symbol, len(book.bids), len(book.asks))
                    return
                await asyncio.sleep(1.0 + attempt)
            log.warning("[%s] %s could not sync, will retry on next event", self.market, book.symbol)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("[%s] order book snapshot for %s unavailable (%s) - using the top-20 depth stream", self.market, book.symbol, e)
            self._use_partial(book.symbol)
        finally:
            self._snap_tasks.pop(book.symbol, None)

    def _use_partial(self, sym: str) -> None:
        self.partial.add(sym)
        speed = "@100ms"
        self.client.unsubscribe([self._stream(sym)])
        self.client.subscribe([f"{sym.lower()}@depth20{speed}"])

    def capture_heatmap(self, now_sec: int) -> None:
        n = self.cfg.heatmap_levels
        for sym, book in self.books.items():
            if not book.synced:
                continue
            bids, asks = book.top(n)
            flat = array("d")
            for p, q in bids:
                flat.extend((p, q))
            split = len(flat)
            for p, q in asks:
                flat.extend((p, q))
            self.history[sym].append((now_sec, split, flat))

    def heatmap(self, sym: str, seconds: int) -> list:
        out = []
        for sec, split, flat in list(self.history.get(sym, ()))[-seconds:]:
            vals = flat.tolist()
            out.append([sec, vals[:split], vals[split:]])
        return out


class MarketCollector:
    def __init__(
        self, market: str, session: aiohttp.ClientSession, rest: BinanceREST, cfg: Settings,
        on_whale: WhaleCallback, on_bigorder: WhaleCallback | None = None,
    ) -> None:
        self.market = market
        self.on_bigorder = on_bigorder
        self.walls: dict[str, WallTracker] = {}
        self.session = session
        self.rest = rest
        self.cfg = cfg
        self.on_whale = on_whale
        self.on_liquidation: Callable[[dict], None] | None = None
        self.pos_compact: Callable[[str], dict | None] | None = None
        self.symbols: dict[str, SymbolInfo] = {}
        self.flows: dict[str, SymbolFlow] = {}
        self.clients: list[StreamClient] = []
        if market == "spot":
            self.trade_ws = self.depth_ws = self.ticker_ws = cfg.spot_ws
        else:
            self.trade_ws = self.ticker_ws = cfg.futures_ws_market
            self.depth_ws = cfg.futures_ws_public
        self.books = FocusBooks(market, session, rest, self.depth_ws, cfg)

    # ----- stream names -----
    def _depth20(self, sym: str) -> str:
        s = sym.lower()
        if self.market == "spot":
            return f"{s}@depth20" if self.cfg.scanner_depth_speed == "1000ms" else f"{s}@depth20@100ms"
        speed = "500ms" if self.cfg.scanner_depth_speed == "1000ms" else "100ms"
        return f"{s}@depth20@{speed}"

    def _agg(self, sym: str) -> str:
        return f"{sym.lower()}@aggTrade"

    def _k1d(self, sym: str) -> str:
        return f"{sym.lower()}@kline_1d"  # today's candle incl. real taker-buy volume, updates every ~2s

    # ----- lifecycle -----
    async def set_universe(self, symbols: dict[str, SymbolInfo]) -> None:
        changed = set(symbols) != set(self.symbols)
        self.symbols = symbols
        for sym, info in symbols.items():
            f = self.flows.get(sym)
            if f is None:
                self.flows[sym] = SymbolFlow(self.market, sym, quote_volume_24h=info.quote_volume_24h)
            elif info.quote_volume_24h:
                f.quote_volume_24h = info.quote_volume_24h
        for sym in [s for s in self.flows if s not in symbols]:
            del self.flows[sym]
            self.walls.pop(sym, None)
        if changed or not self.clients:
            await self._rebuild_clients()
        if not self.books.client._task:
            self.books.start(self.cfg.focus_spot if self.market == "spot" else self.cfg.focus_futures, set(symbols))

    async def _rebuild_clients(self) -> None:
        old = self.clients
        syms = sorted(self.symbols)
        n = self.cfg.streams_per_connection
        new: list[StreamClient] = []
        if self.market == "spot":
            streams: list[str] = ["!miniTicker@arr"]
            for s in syms:
                streams += [self._agg(s), self._depth20(s), self._k1d(s)]
            for i, chunk in enumerate(_chunks(streams, n)):
                new.append(StreamClient(self.session, self.trade_ws, chunk, self._on_msg, f"spot-{i}"))
        else:
            trades = ["!miniTicker@arr", "!forceOrder@arr"] + [x for s in syms for x in (self._agg(s), self._k1d(s))]
            depth = [self._depth20(s) for s in syms]
            for i, chunk in enumerate(_chunks(trades, n)):
                new.append(StreamClient(self.session, self.trade_ws, chunk, self._on_msg, f"fut-trades-{i}"))
            for i, chunk in enumerate(_chunks(depth, n)):
                new.append(StreamClient(self.session, self.depth_ws, chunk, self._on_msg, f"fut-depth-{i}"))
        for c in new:
            c.start()
            await asyncio.sleep(0.3)  # stay well below 300 connection attempts / 5 min
        self.clients = new
        for c in old:
            await c.stop()
        log.info("[%s] %d stream connections for %d symbols", self.market, len(new), len(syms))

    async def stop(self) -> None:
        for c in self.clients:
            await c.stop()
        await self.books.client.stop()

    # ----- message handling -----
    def _on_msg(self, stream: str, d: dict) -> None:
        if stream == "!miniTicker@arr":
            for t in d:
                f = self.flows.get(t.get("s"))
                if f is not None:
                    f.last_price = float(t["c"]) if not f.recent_trades else f.last_price
                    f.open_24h = float(t["o"])
                    f.quote_volume_24h = float(t["q"])
            return
        if stream == "!forceOrder@arr":
            if self.on_liquidation:
                for item in d if isinstance(d, list) else [d]:
                    self.on_liquidation(item)
            return
        kind = stream.split("@", 1)[1]
        sym = _sym_from_stream(stream)
        f = self.flows.get(sym)
        if f is None:
            return
        if kind == "aggTrade":
            price, qty = float(d["p"]), float(d["q"])
            if price <= 0 or qty <= 0:
                return
            is_buy = not d["m"]  # m = buyer is maker -> taker was the seller
            thr = self.whale_threshold(f)
            tid = d.get("a")
            if f.add_trade(int(d["T"]), price, qty, is_buy, thr, int(tid) if tid is not None else None):
                self.on_whale({
                    "market": self.market, "symbol": sym, "side": "BUY" if is_buy else "SELL",
                    "price": price, "qty": qty, "usd": round(price * qty), "time": int(d["T"]),
                    "threshold": round(thr),
                })
        elif kind == "kline_1d":
            k = d.get("k") or {}
            try:
                f.today = today_row({
                    "o": float(k["o"]), "h": float(k["h"]), "l": float(k["l"]), "c": float(k["c"]),
                    "vol_q": float(k["q"]), "buy_q": float(k["Q"]), "sell_q": max(float(k["q"]) - float(k["Q"]), 0.0),
                    "buy_b": float(k["V"]), "sell_b": max(float(k["v"]) - float(k["V"]), 0.0), "trades": int(k["n"]),
                })
            except (KeyError, ValueError, TypeError):
                pass
        elif kind.startswith("depth20"):
            bids = d.get("bids") if "bids" in d else d.get("b")
            asks = d.get("asks") if "asks" in d else d.get("a")
            if bids and asks:
                fb = [[float(p), float(q)] for p, q in bids]
                fa = [[float(p), float(q)] for p, q in asks]
                f.set_book(book_stats(fb, fa, self.cfg.wall_multiple))
                self._track_walls(sym, f, fb, fa)

    def whale_threshold(self, f: SymbolFlow) -> float:
        """THE whale-trade size for a coin: one function, used for whale trades, the coin page, alerts and the bots."""
        c = self.cfg
        return f.whale_threshold(c.whale_fraction, c.whale_min_usd, c.whale_max_usd)

    def wall_threshold(self, f: SymbolFlow) -> float:
        """Big resting orders (walls) use their own size - shown as "Big order >= $Y", never as a whale."""
        c = self.cfg
        return max(c.wall_alert_min_usd, min(c.wall_alert_max_usd, f.quote_volume_24h * c.wall_alert_fraction))

    def _track_walls(self, sym: str, f: SymbolFlow, bids: list, asks: list) -> None:
        tr = self.walls.get(sym)
        if tr is None:
            tr = self.walls[sym] = WallTracker(self.cfg.wall_persist_sec)
        events = tr.update(bids, asks, self.wall_threshold(f), f.last_price)
        if events and self.on_bigorder:
            base = self.symbols[sym].base if sym in self.symbols else sym.removesuffix("USDT")
            for ev in events:
                self.on_bigorder({"market": self.market, "symbol": sym, "base": base, "time": int(time.time() * 1000), **ev})

    # ----- after a restart -----
    async def backfill(self) -> int:
        """Fill the 15m / 1h windows from Binance's public 1-minute klines (with taker-buy volume) once at start-up.
        If Binance's REST API is unreachable from this server, the windows say "Collecting, N of 60 min" instead."""
        path = "/api/v3/klines" if self.market == "spot" else "/fapi/v1/klines"
        done = 0
        for sym in list(self.flows):
            f = self.flows.get(sym)
            if f is None:
                continue
            try:
                ks = await self.rest.get(path, {"symbol": sym, "interval": "1m", "limit": 61})
            except Exception as e:
                log.warning("[%s] backfill unavailable (%s) - windows will fill from live trades", self.market, e)
                return done
            mins = []
            for k in ks or []:
                try:
                    q, bq, v, bv = float(k[7]), float(k[10]), float(k[5]), float(k[9])
                    mins.append({"sec": int(k[0]) // 1000, "o": float(k[1]), "h": float(k[2]), "l": float(k[3]), "c": float(k[4]),
                                 "buy_q": bq, "sell_q": max(q - bq, 0.0), "buy_b": bv, "sell_b": max(v - bv, 0.0), "trades": int(k[8])})
                except (IndexError, TypeError, ValueError):
                    continue
            if f.backfill(mins):
                done += 1
            await asyncio.sleep(0.05)  # gentle on Binance's rate limit
        log.info("[%s] backfilled the 15m/1h windows for %d coins from Binance klines", self.market, done)
        return done

    # ----- periodic -----
    def tick(self) -> None:
        now = int(time.time())
        for f in self.flows.values():
            f.tick(now)
        self.books.capture_heatmap(now)

    # ----- views -----
    def scanner_rows(self, window: str) -> list[dict]:
        cfg = self.cfg
        rows = []
        for sym, f in self.flows.items():
            info = self.symbols.get(sym)
            w = f.window_stats(window, cfg.heavy_delta_ratio, cfg.heavy_spike, cfg.lean_delta_ratio)
            rows.append({
                "symbol": sym,
                "base": info.base if info else sym.removesuffix("USDT"),
                "price": f.last_price,
                "chg24h": f.change_24h_pct(),
                "vol24h": round(f.quote_volume_24h),
                "book": f.book_view(),
                "has_full_book": sym in self.books.books,
                "popular": bool(info and info.extra),
                "tf": f.flows_compact(),
                "collecting": f.coverage(),
                "pos": self.pos_compact(sym) if self.pos_compact else None,
                **w,
            })
        return rows

    def symbol_detail(self, sym: str, depth_levels: int = 200) -> dict | None:
        f = self.flows.get(sym)
        if f is None:
            return None
        cfg = self.cfg
        out = {
            "market": self.market,
            "symbol": sym,
            "price": f.last_price,
            "chg24h": f.change_24h_pct(),
            "vol24h": round(f.quote_volume_24h),
            "cvd": round(f.cvd),
            "windows": {k: f.window_stats(k, cfg.heavy_delta_ratio, cfg.heavy_spike, cfg.lean_delta_ratio) for k in WINDOWS},
            "collecting": f.coverage(),
            "whale_threshold": round(self.whale_threshold(f)),
            "book_summary": f.book_view(),
            "tick_size": self.symbols[sym].tick_size if sym in self.symbols else 0,
            "big_orders": self.walls[sym].counts() if sym in self.walls else None,
            "big_order_threshold": round(self.wall_threshold(f)),
        }
        book = self.books.books.get(sym)
        if book is not None and book.synced:
            bids, asks = book.top(depth_levels)
            partial = sym in self.books.partial
            out["book"] = {"bids": bids, "asks": asks, "full": not partial, "partial": partial, "update_id": book.update_id}
        else:
            out["book"] = None
        return out

    def last_message_at(self) -> float:
        """Unix time of the newest message on any of this market's trade/ticker streams (0 = none yet)."""
        return max((c.last_message_at for c in self.clients), default=0.0)

    def stats(self) -> dict:
        return {
            "symbols": len(self.symbols),
            "connections": [c.stats() for c in self.clients] + [self.books.client.stats()],
            "full_books": {s: b.synced for s, b in self.books.books.items()},
        }
