"""HTTP + WebSocket server: REST API, live push to the web app, and MT5 bridge ingest."""
from __future__ import annotations

import asyncio
import base64
import dataclasses
import hashlib
import json
import os
import random
import re
import hmac
import logging
import time
import weakref
from collections import deque
from pathlib import Path

import aiohttp
from aiohttp import web

from .alerts import Alerter
from .auth import Auth
from .trading import BinanceAccount, TradeError, Trader
from .binance_rest import BinanceREST
from .collector import MarketCollector
from .config import Settings, settings
from .engine import WINDOWS
from .backup import from_env as backup_from_env
from .alert_inbox import AlertInbox
from .payments import ALL_FEATURES, Access, Payments
from .positions import PositionTracker
from .bigtraders import BigTradersBoard
from .hltraders import HLClient, HLError, TraderDesk, valid_addr
from .accounts import AccountStore
from .users import UserError, Users
from .desk import Listings, preferences
from .tgalerts import TelegramAlerts
from . import truth, zoneflow
from .visits import Visits
from .upi import UpiError, UpiPay
from .bot import Bot, Runner, demo_trader
from .volume_trial import VolumeTrial
from .btc_strats import StrategyHub
from .memes import MemeFeed
from .strategy_lab import Lab, signal as lab_signal
from .strat_test import clean as clean_rule, report as rule_report
from .signals import SignalEngine
from .derivs import DerivsDesk, OkxLiqFeed
from .derivs import BLOCK_SEC as DERIVS_BLOCK_SEC, okx_inst
from .liqmap import RANGES as LIQMAP_RANGES, LiqMapDesk, okx_events
from .alertfeed import build_feed, parse_symbols
from .journal import journal as build_journal
from .note import build_note, fmt_price as note_price
from .record import SignalRecord
from .testrules import FuturesData, PaperRules
from .tradedb import TradeDB
from .whalestore import WhaleStore
from .onchain import OnchainWhales
from .candles import STEP_MS, CandleFeed
from .mt5desk import MT5Desk
from .metals import MetalsState
from .pricefeed import PublicPriceFeed
from .today import INTERVALS, KlineCache, TodayPoller
from .universe import STAGE, load_universe
from .monitor import Monitor, OpsNotifier
from .util import dumps, fmt_price, loads, now_ms, setup_logging

# the browser may ask Binance itself for the big traders data when Binance refuses this server (read-only, public)
BINANCE_FUTURES_DATA = "https://fapi.binance.com"
HYPERLIQUID_INFO = "https://api.hyperliquid.xyz"  # the trader card reads it from the browser when the server is refused

log = logging.getLogger("flowradar.server")

VERSION = "1.0.0"
TERMS_VERSION = "2026-12-31.2"  # bump when the Terms & Conditions text in web/src/pages/Terms.tsx changes


class Client:
    def __init__(self, ws: web.WebSocketResponse) -> None:
        self.ws = ws
        self.scanner: tuple[str, str] | None = None  # (market, window)
        self.focus: tuple[str, str] | None = None  # (market, symbol)
        self.focus_last_trade = 0
        self.focus_last_sec = 0
        self.metals = False
        self.today: str | None = None
        self.flow = False  # wants the live big-money flow (whale trades per coin)
        self.flow_seen = 0  # time (ms) of the newest whale trade already sent in a flow message
        self.access: Access = Access("pro", set(ALL_FEATURES))

    async def send(self, obj: dict | str) -> None:
        if self.ws.closed:
            return
        try:
            await self.ws.send_str(obj if isinstance(obj, str) else dumps(obj))
        except (ConnectionResetError, RuntimeError, aiohttp.ClientError):
            pass


def qint(request: web.Request, name: str, default: int, lo: int, hi: int) -> int:
    """A whole number from the address (?limit=50), kept between lo and hi; bad input -> 400, never a crash."""
    raw = request.query.get(name)
    if raw is None or raw == "":
        return max(lo, min(default, hi))
    try:
        return max(lo, min(int(raw), hi))
    except ValueError:
        raise web.HTTPBadRequest(text=f'{{"error": "{name} must be a whole number"}}', content_type="application/json")


def _num(v: object, default: int, lo: int, hi: int) -> int:
    try:
        return max(lo, min(int(float(str(v))), hi))
    except (TypeError, ValueError):
        return default


# Free visitors see Whales and Forex this many minutes late, and only a few rows. The server enforces both.
APP_RELEASE = "https://api.github.com/repos/Partha8724/flowradar/releases/tags/android-latest"
APP_DOWNLOAD = "https://github.com/Partha8724/flowradar/releases/download/android-latest/FlowRadar.apk"
APP_META = APP_DOWNLOAD.rsplit("/", 1)[0] + "/app.json"  # plain download link, not the rate-limited API

FREE_PREVIEW_DELAY_MIN = 15
FREE_PREVIEW_WHALES = 5

# Requests per minute per visitor (public API). Polling every 2 s + the arena + charts stays far below this.
RATE_PER_MIN = 300
STRICT = {"/api/billing/trial": 10, "/api/billing/invoice": 20, "/api/billing/check": 60, "/api/accounts": 10,
          "/api/login": 20, "/api/user/signin": 20, "/api/user/signup": 10, "/api/user/forgot": 10,
          "/api/user/reset": 10, "/api/user/verify": 20, "/api/clientlog": 30, "/api/telegram/test": 5,
          "/api/strats/test": 40, "/api/truth": 20, "/api/telegram/link": 20, "/api/billing/upi/request": 10,
          "/api/billing/upi/status": 60}
_hits: dict[str, list[float]] = {}


@web.middleware
async def rate_limit(request: web.Request, handler):  # type: ignore[no-untyped-def]
    path = request.path
    if path.startswith("/api/") and request.method != "OPTIONS":
        ip = client_ip(request)
        now = time.time()
        for key, cap in ((ip, RATE_PER_MIN), (f"{ip} {path}", STRICT.get(path, 0))):
            if not cap:
                continue
            q = [t for t in _hits.get(key, []) if now - t < 60]
            if len(q) >= cap:
                return web.json_response({"error": "Too many requests - wait a minute."}, status=429, headers={"Retry-After": "60"})
            q.append(now)
            _hits[key] = q
        if len(_hits) > 20000:  # keep memory bounded
            _hits.clear()
    return await handler(request)


def client_ip(request: web.Request) -> str:
    """The visitor's address. Behind Render's proxy the real one is the LAST X-Forwarded-For entry
    (earlier entries are whatever the visitor typed, so they can't be trusted)."""
    xff = request.headers.get("X-Forwarded-For", "")
    if xff and (os.environ.get("RENDER") or os.environ.get("TRUST_PROXY") == "1"):
        return xff.split(",")[-1].strip()
    return request.remote or "?"


class _Collector(Client):
    """A pretend client for /api/poll: collects the messages instead of sending them."""

    def __init__(self) -> None:  # noqa: D107 - no socket
        self.out: list[dict] = []
        self.scanner = None
        self.focus = None
        self.focus_last_trade = 0
        self.focus_last_sec = 0
        self.metals = False
        self.today = None
        self.access = Access("free", set())

    async def send(self, obj: dict | str) -> None:
        self.out.append(loads(obj) if isinstance(obj, str) else obj)


def _rss_mb() -> int | None:
    """Memory the server process uses now, in MB (Linux only)."""
    try:
        with open("/proc/self/statm") as fh:
            return round(int(fh.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 1_048_576)
    except (OSError, ValueError, IndexError):
        return None


class FlowRadar:
    def __init__(self, cfg: Settings) -> None:
        self.cfg = cfg
        self.collectors: dict[str, MarketCollector] = {}
        self.external_alerts = AlertInbox()
        self.clients: "weakref.WeakSet[Client]" = weakref.WeakSet()
        self.whales: deque[dict] = deque(maxlen=500)
        self.whales_delayed: deque[dict] = deque(maxlen=5000)  # longer memory so a 15-minute-old preview always exists
        self.fx_snaps: deque[tuple[float, dict]] = deque(maxlen=90)  # (time, {symbol: price}) every 20 s, for the delayed free preview
        self.bigorders: deque[dict] = deque(maxlen=300)
        self.listings = Listings()
        self.positions: PositionTracker | None = None
        self._ct_miss: dict[str, float] = {}  # OKX contract sizes that failed to load, and when
        self.bigtraders: BigTradersBoard | None = None
        self.traders: TraderDesk | None = None
        self.auth = Auth(cfg.app_password, cfg.session_hours, cfg.owner_totp_secret)
        self.today: dict[str, TodayPoller] = {}
        self._ticks = 0
        self.metals = MetalsState()
        self.mt5desk = MT5Desk(Path(cfg.bot_data_dir).parent / "mt5desk.json", allow_real=cfg.mt5_allow_real, risk_per_trade=cfg.mt5_risk_per_trade,
                               commission_bps=cfg.mt5_commission_bps, point_fn=lambda sym: self.metals.get(sym).point)
        self.started = time.time()
        self.universe_error: str | None = None
        self.soft_problem: str | None = None
        self.universe_loaded_at = 0.0
        self._tasks: list[asyncio.Task] = []
        self._last_signal: dict[tuple[str, str], str] = {}

    # ---------- lifecycle ----------
    async def startup(self, app: web.Application) -> None:
        self.session = aiohttp.ClientSession(headers={"User-Agent": f"flowradar/{VERSION}"})
        self.memes = MemeFeed(self.session)
        self.alerter = Alerter(self.session, self.cfg)
        self.payments = Payments(self.cfg, self.session, data_dir=str(Path(self.cfg.bot_data_dir).parent))
        if self.payments.enabled:
            log.warning("Subscriptions ON: plans %s, %s-day trial, networks %s", list(self.payments.plans),
                        self.payments.trial_days, [n["key"] for n in self.payments.networks()])
        self.upi = UpiPay(self.payments, self.payments._db)  # UPI with owner approval, next to USDT
        # customer accounts: on Render's free plan only with an outside Postgres (its disk is wiped on restart)
        self.users = Users(self.cfg.database_url, Path(self.cfg.bot_data_dir).parent / "flowradar.db", self.session,
                           self.cfg.resend_api_key, self.cfg.mail_from,
                           enabled=self.cfg.accounts_enabled and bool(self.cfg.database_url or not os.environ.get("RENDER")),
                           brevo_key=self.cfg.brevo_api_key)
        if self.cfg.accounts_enabled and not self.users.enabled:
            log.error("ACCOUNTS_ENABLED=1 but accounts are off: set DATABASE_URL to a Postgres database")
        self.tg = TelegramAlerts(self.session, self.cfg.telegram_bot_token, self.users, self.payments, self._tg_feed, self._tg_note)
        self.visits = Visits(self.users.db if self.users.db.ok else None)
        self.alerter.start()
        self.ops = OpsNotifier(self.session, telegram_token=self.cfg.telegram_bot_token, telegram_chat=self.cfg.ops_telegram_chat_id,
                               webhook=self.cfg.alert_webhook_url, email=self.cfg.ops_alert_email,
                               mail_request=self.users._mail_request if self.users.can_email else None)
        self.monitor = Monitor(
            markets=lambda: {m: {"symbols": len(c.symbols), "last_message_at": c.last_message_at()} for m, c in self.collectors.items()},
            universe_error=lambda: self.universe_error,
            signals_error=lambda: (self.signals.error if getattr(self, "signals", None) else ""),
            notify=self.ops, started=self.started)
        logging.getLogger().addHandler(self.monitor.errors)
        log.info("Owner alerts: %s", ", ".join(self.ops.channels) or "server log only (set OPS_TELEGRAM_CHAT_ID, ALERT_WEBHOOK_URL or OPS_ALERT_EMAIL)")
        self.backup = backup_from_env(self.session, Path(self.cfg.bot_data_dir), self.cfg)
        await self.backup.restore()  # before the bot loads its files
        self.rest = {
            "spot": BinanceREST(self.session, self.cfg.spot_rest, weight_soft_limit=4800),
            "futures": BinanceREST(self.session, self.cfg.futures_rest, weight_soft_limit=1800),
        }
        markets = [m for m, on in (("spot", self.cfg.enable_spot), ("futures", self.cfg.enable_futures)) if on]
        for m in markets:
            self.collectors[m] = MarketCollector(m, self.session, self.rest[m], self.cfg, self._on_whale, self._on_bigorder)
            self.today[m] = TodayPoller(m, self.rest[m], self.cfg.today_refresh_sec)
        if "futures" in self.collectors:
            fut = self.collectors["futures"]
            cfg = self.cfg
            self.positions = PositionTracker(
                self.rest["futures"],
                lambda: fut.flows,
                self._futures_priority,
                lambda f: f.whale_threshold(cfg.whale_fraction, cfg.whale_min_usd, cfg.whale_max_usd) * cfg.position_multiple,
                self._on_position,
                oi_cycle_sec=cfg.oi_cycle_sec,
            )
            fut.on_liquidation = self.positions.on_liquidation
            fut.pos_compact = self.positions.compact
        if self.cfg.big_traders_enabled:
            # REST only (no futures streams needed), so it is tried even where futures streams are off
            self.bigtraders = BigTradersBoard(self.rest["futures"], lambda: list(self.cfg.big_traders_symbols))
        if self.cfg.top_traders_enabled:
            self.traders = TraderDesk(HLClient(self.session, self.cfg.hl_info_url, self.cfg.hl_board_url))
        self.klines = KlineCache(self.rest)
        # OKX liquidations arrive over a WebSocket; LIQ_FEED=0 turns it off (tests)
        self.liq_feed = OkxLiqFeed(self.session) if os.environ.get("LIQ_FEED", "1") != "0" else None
        self.derivs = DerivsDesk(self.session, liq_feed=self.liq_feed)
        # no MT5 broker connected: gold, silver and EUR/USD still come live from OKX and Binance public prices
        self.pricefeed = PublicPriceFeed(self.session, self.metals, self.rest["spot"] if self.cfg.enable_spot else None) \
            if self.cfg.public_fx_enabled else None
        self._note: tuple[float, dict] | None = None
        # price history with backups (OKX, Gate.io) for when Binance refuses this server's address
        self.feed = CandleFeed(self.rest["spot"], self.session) if "spot" in self.rest else None
        self._venue_limit = asyncio.Semaphore(4)
        self._backup_charts: dict[tuple, tuple[float, list, str]] = {}
        self.onchain = OnchainWhales(
            self.session, self._spot_price, self._on_chain, min_usd=self.cfg.onchain_min_usd, eth_rpc=self.cfg.onchain_eth_rpc,
            xrp_rpc=self.cfg.onchain_xrp_rpc, trongrid=self.cfg.trongrid_url, trongrid_key=self.cfg.trongrid_api_key,
            db=self.payments._db) if self.cfg.onchain_enabled else None
        self.signals = SignalEngine(self.rest["spot"], lambda: self.collectors["spot"].symbols if "spot" in self.collectors else {},
                                    flow_fn=lambda sym: self.collectors["spot"].flows.get(sym) if "spot" in self.collectors else None,
                                    whales_fn=lambda: list(self.whales_delayed), feed=self.feed) if "spot" in self.rest else None
        self.record_db = TradeDB(self.cfg.database_url, Path(self.cfg.bot_data_dir).parent / "flowradar.db")
        self.record = SignalRecord(self.record_db)
        self.record.load()
        # big trades of the last day come back after a restart (Postgres with DATABASE_URL keeps them)
        self.whale_store = WhaleStore(self.record_db)
        for ev in self.whale_store.load(now_ms(), int(self.started * 1000)):
            self.whales.append(ev)
            self.whales_delayed.append(ev)
        self._whale_flushing = False
        if self.signals:
            self.signals.record = self.record
        # the 3 near-miss rules from the big rule search, live with pretend money only (TEST_RULES=0 turns it off)
        self.testrules = PaperRules(FuturesData(self.session, self.cfg.futures_rest).fetch, self.record_db) \
            if os.environ.get("TEST_RULES", "1") != "0" else None
        self.btc = StrategyHub(self.rest["spot"], Path(self.cfg.bot_data_dir).parent,
                               symbols_fn=lambda: self.collectors["spot"].symbols if "spot" in self.collectors else {},
                               feed=self.feed) if "spot" in self.rest else None
        self.lab = None
        if self.btc:
            try:
                self.lab = Lab(self.btc, self.collectors)
            except Exception:
                log.exception("Strategy paper ledger unavailable")
        self.trader = Trader(
            self.session, self.cfg,
            lambda m: self.collectors[m].symbols if m in self.collectors else {},
            lambda m, sym: (self.collectors[m].flows[sym].last_price if m in self.collectors and sym in self.collectors[m].flows else 0.0),
        )
        await self.trader.start()
        self.bot: Bot | None = None
        self.accounts = AccountStore(str(Path(self.cfg.bot_data_dir).parent / "accounts"), self.cfg.max_web_accounts)
        self.payments.fernet = self.accounts.fernet  # Binance key for payment checks is stored encrypted too
        self.web_traders: dict[str, Trader] = {}
        self._clientlog_hits: dict[str, list[float]] = {}
        self._key_attempts: dict[str, list[float]] = {}
        if self.cfg.bot_enabled and self.collectors:
            bm = self.cfg.bot_market if self.cfg.bot_market in self.collectors else next(iter(self.collectors))
            bcol = self.collectors[bm]

            def bot_book(sym: str, bcol=bcol):  # type: ignore[no-untyped-def]
                b = bcol.books.books.get(sym)
                return b.top(400) if b is not None and b.synced else None

            self.bot = Bot(
                self.cfg, self.session, bm,
                flows=lambda bcol=bcol: bcol.flows,
                book=bot_book,
                ensure_book=lambda sym, bcol=bcol: bcol.books.ensure(sym) if sym in bcol.symbols else None,
                positions=lambda sym, bm=bm: self.positions.detail(sym) if self.positions and bm == "futures" else None,
                symbols_fn=lambda m: self.collectors[m].symbols if m in self.collectors else {},
                price_fn=lambda m, sym: (self.collectors[m].flows[sym].last_price if m in self.collectors and sym in self.collectors[m].flows else 0.0),
                walls=lambda sym, bcol=bcol: bcol.walls[sym].counts() if sym in bcol.walls else None,
                whale_thr=lambda f, bcol=bcol: bcol.whale_threshold(f),
                wall_thr=lambda f, bcol=bcol: bcol.wall_threshold(f),
                market_flows=lambda m: self.collectors[m].flows if m in self.collectors else {},
                markets=lambda: [m for m in ("futures", "spot") if m in self.collectors and self.collectors[m].symbols],
            )
        if self.bot:
            for aid in list(self.accounts.items):
                keys = self.accounts.keys(aid)
                if keys and self.accounts.items[aid].get("kind", "demo") == "demo":
                    self.bot.add_runner(aid, *keys)
        self.volume_trial = None
        if self.bot and "spot" in self.collectors:
            try:
                self.volume_trial = VolumeTrial(self.bot.dir / "spot_trial_v1.json")
            except (ValueError, OSError, TypeError):
                log.exception("Spot trial disabled: unreadable paper state")

        self._tasks = [
            asyncio.create_task(self._universe_loop()),
            asyncio.create_task(self._memory_log_loop()),
            asyncio.create_task(self._tick_loop()),
            asyncio.create_task(self.monitor.run()),
            asyncio.create_task(self._focus_loop()),
            asyncio.create_task(self.backup.run(before_save=self.bot.save if self.bot else None)),
        ] + ([asyncio.create_task(self.positions.run())] if self.positions else []) + (
            [asyncio.create_task(self.bigtraders.run())] if self.bigtraders else []) + (
            [asyncio.create_task(self.traders.run())] if self.traders else []) + (
            [asyncio.create_task(self.pricefeed.run())] if self.pricefeed else []) + (
            [asyncio.create_task(self.bot.run())] if self.bot else []) + [
            asyncio.create_task(p.run(lambda m=m: [s for s, f in self.collectors[m].flows.items() if not f.today]))
            for m, p in self.today.items()
        ] + ([asyncio.create_task(self.liq_feed.run())] if self.liq_feed else []) + ([asyncio.create_task(self.btc.loop())] if self.btc else []) + (
            [asyncio.create_task(self.lab.loop())] if self.lab else []) + ([asyncio.create_task(self.signals.loop())] if self.signals else []) + (
            [asyncio.create_task(self.testrules.loop())] if self.testrules else []) + (
            [asyncio.create_task(c) for c in self.onchain.tasks()] if self.onchain else []) + [
            asyncio.create_task(c) for c in self.tg.tasks()] + [asyncio.create_task(self._visits_loop())]

        if self.volume_trial:
            self._tasks.append(asyncio.create_task(self.volume_trial.run(self.collectors["spot"])))

    async def cleanup(self, app: web.Application) -> None:
        for t in self._tasks:
            t.cancel()
        if getattr(self, "monitor", None):
            logging.getLogger().removeHandler(self.monitor.errors)
        if getattr(self, "bot", None):
            self.bot.save()
            if getattr(self, "backup", None) and self.backup.enabled:
                await self.backup.save()
        if getattr(self, "whale_store", None) is not None:
            await asyncio.to_thread(self.whale_store.flush)  # the last big trades before a deploy are kept too
        for c in self.collectors.values():
            await c.stop()
        if getattr(self, "visits", None) is not None:
            await asyncio.to_thread(self.visits.save)
        if getattr(self, "users", None):
            await self.users.drain()  # code emails still being sent need the session
        await self.session.close()

    # ---------- loops ----------
    async def _visits_loop(self) -> None:
        while True:
            await asyncio.sleep(300)
            try:
                await asyncio.to_thread(self.visits.save)
            except Exception as e:
                log.warning("visitor count not saved: %s", e)

    async def _memory_log_loop(self) -> None:
        """One log line every 10 minutes with the memory in use, so a slow rise shows in Render's logs before the 512 MB limit."""
        while True:
            await asyncio.sleep(600)
            mb = _rss_mb()
            if mb is not None:
                coins = len(self.btc.coins) if getattr(self, "btc", None) else 0
                (log.warning if mb > 420 else log.info)("memory: %d MB (strategy coins in memory: %d)", mb, coins)

    async def _universe_loop(self) -> None:
        while True:
            try:
                u = await load_universe(
                    self.rest["spot"] if "spot" in self.collectors else None,
                    self.rest["futures"] if "futures" in self.collectors else None,
                    self.cfg.top_n,
                    self.cfg.futures_extra,
                    self.cfg.popular,
                    self.cfg.include_stock_futures,
                    self.cfg.spot_ws,
                    self.cfg.futures_ws_market,
                )
                for m, col in self.collectors.items():
                    if m not in u.errors:
                        await col.set_universe(u.get(m))
                        if not getattr(col, "_backfill_started", False):
                            col._backfill_started = True  # once per start-up: fill 15m/1h from Binance klines
                            asyncio.create_task(col.backfill())
                if u.errors and not any(u.get(m) for m in self.collectors):
                    raise RuntimeError(" | ".join(u.errors.values()))
                partial = " | ".join(u.errors.values()) or None
                working = [m for m in self.collectors if m not in u.errors and u.get(m)]
                self.soft_problem = None
                if partial and working:
                    down = [m for m in self.collectors if m in u.errors]
                    self.soft_problem = (f"{' and '.join(x.capitalize() for x in down)} data can't be reached from this server "
                                         f"(Binance blocks its location). {', '.join(x.capitalize() for x in working)} works normally.")
                if self.universe_error != partial:
                    msg = dumps({"type": "problem", "problem": self.soft_problem or partial, "soft": bool(self.soft_problem),
                                 "markets": self.live_markets()})
                    for cl in list(self.clients):
                        asyncio.create_task(cl.send(msg))
                elif not partial:
                    msg = dumps({"type": "markets", "markets": self.live_markets()})
                    for cl in list(self.clients):
                        asyncio.create_task(cl.send(msg))
                self.universe_error = partial
                self.universe_loaded_at = time.time()
                # if a market failed, try it again soon instead of waiting an hour
                await asyncio.sleep(120 if partial else self.cfg.universe_refresh_sec)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.universe_error = str(e)
                log.error("Could not load Binance symbol list: %s (retrying in 30s)", e)
                msg = dumps({"type": "problem", "problem": self.universe_error})
                for cl in list(self.clients):
                    asyncio.create_task(cl.send(msg))
                await asyncio.sleep(30)

    async def _tick_loop(self) -> None:
        while True:
            await asyncio.sleep(1.0)
            try:
                for col in self.collectors.values():
                    col.tick()
                    self._check_signals(col)
                await self._broadcast_scanner()
                await self._broadcast_metals()
                self._ticks += 1
                if self._ticks % 30 == 0:
                    self.external_alerts.purge()
                if self._ticks % 5 == 0:
                    await self._broadcast_today()
                if self._ticks % 2 == 0:
                    await self._broadcast_flow()
                if self._ticks % 20 == 1:
                    self._snap_forex()
                if self._ticks % 15 == 0:
                    self._flush_whales()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("tick loop error")

    def _flush_whales(self) -> None:
        """Saves new big trades in the background (one save at a time; the database may be remote)."""
        store = getattr(self, "whale_store", None)
        if store is None or not store.ok or self._whale_flushing:
            return
        self._whale_flushing = True

        async def run() -> None:
            try:
                await asyncio.to_thread(store.flush)
            finally:
                self._whale_flushing = False

        asyncio.create_task(run())

    async def _focus_loop(self) -> None:
        while True:
            await asyncio.sleep(0.25)
            try:
                for cl in list(self.clients):
                    if cl.focus:
                        await self._send_focus(cl)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("focus loop error")

    # ---------- big-money flow (real whale trades, per coin) ----------
    FLOW_WINDOW_MS = 15 * 60_000

    def flow_msg(self, access: Access, since_ms: int = 0) -> dict:
        """Real whale trades of the last 15 minutes added up per coin, plus the trades newer than since_ms.

        Free visitors get the free coins only. Nothing here is estimated: every number is a sum of executed trades
        that crossed that coin's whale size on Binance. Money is counted per coin; exchange data cannot show
        whether the same money moved on from one coin to another, so nothing claims that."""
        full = access.has("data")
        free = self.payments.free_coins
        now = now_ms()
        start = now - self.FLOW_WINDOW_MS
        items = [w for w in self.whales if w.get("time", 0) >= start]
        locked = {w["symbol"] for w in items if not full and w["symbol"] not in free}
        if not full:
            items = [w for w in items if w["symbol"] in free]
        coins: dict[str, dict] = {}
        for w in items:
            c = coins.setdefault(w["symbol"], {"symbol": w["symbol"], "base": w["symbol"].removesuffix("USDT"),
                                               "buy_usd": 0.0, "sell_usd": 0.0, "count": 0, "last": 0})
            c["buy_usd" if w["side"] == "BUY" else "sell_usd"] += w["usd"]
            c["count"] += 1
            c["last"] = max(c["last"], w["time"])
        rows = sorted(coins.values(), key=lambda c: c["buy_usd"] + c["sell_usd"], reverse=True)[:12]
        for r in rows:
            r["buy_usd"], r["sell_usd"] = round(r["buy_usd"]), round(r["sell_usd"])
            r["net_usd"] = r["buy_usd"] - r["sell_usd"]
        shown = {r["symbol"] for r in rows}
        new = [{"s": w["symbol"], "m": w["market"], "side": w["side"], "usd": round(w["usd"]), "t": w["time"]}
               for w in items if w["time"] > since_ms and w["symbol"] in shown][-40:]
        # the window really covered: the whale list keeps the newest 500 trades, which can be less than 15 minutes
        first = self.whales[0]["time"] if len(self.whales) == self.whales.maxlen and self.whales else start
        return {"type": "flow", "rows": rows, "trades": new, "ts": now, "from": max(start, first),
                "live": bool(self.collectors) and self.universe_error is None, "locked": len(locked)}

    async def _send_flow(self, cl: Client) -> None:
        msg = self.flow_msg(cl.access, cl.flow_seen)
        if msg["trades"]:
            cl.flow_seen = max(t["t"] for t in msg["trades"])
        elif not cl.flow_seen:
            cl.flow_seen = msg["ts"]  # first message: older trades are not animated again
        await cl.send(msg)

    async def _broadcast_flow(self) -> None:
        for cl in list(self.clients):
            if cl.flow:
                await self._send_flow(cl)

    async def flow_api(self, request: web.Request) -> web.Response:
        return web.json_response(self.flow_msg(self._access(request)), dumps=dumps)

    async def bigtraders_api(self, request: web.Request) -> web.Response:
        """Binance top traders vs all traders (futures). Free coins for everyone, the rest with the positions plan."""
        syms = list(self.cfg.big_traders_symbols)
        free = [s for s in syms if s in self.payments.free_coins]
        allowed = syms if self._access(request).has("positions") else free
        bt = self.bigtraders
        return web.json_response({
            "enabled": bt is not None,
            "symbols": syms, "free": free, "allowed": allowed,
            "locked": [s.removesuffix("USDT") for s in syms if s not in allowed],
            "rows": bt.rows(allowed) if bt else [],
            "blocked": bool(bt and bt.blocked), "error": bt.error if bt else "Big traders board is off on this server",
            "updated": bt.updated if bt else 0, "ts": now_ms(),
            "source": "Binance USD-M futures, 5-minute data",
        }, dumps=dumps)

    # ---------- top traders to follow (Hyperliquid) ----------
    TRADERS_FREE_RANKS = 5  # full cards free for the top 5; every trader with the positions plan
    FOLLOW_FREE = 1  # traders a free visitor can follow; with the alerts plan:
    FOLLOW_PAID = 20

    def _trader_open(self, access: Access, addr: str) -> bool:
        if access.has("positions"):
            return True
        b = self.traders.names().get(addr) if self.traders else None
        return bool(b and b["rank"] <= self.TRADERS_FREE_RANKS)

    async def traders_api(self, request: web.Request) -> web.Response:
        """Hyperliquid's biggest profitable accounts and their latest position changes."""
        td = self.traders
        access = self._access(request)
        board = td.board if td else []
        return web.json_response({
            "enabled": td is not None, "rows": board, "updated": td.board_at if td else 0,
            "moves": td.moves_for([b["addr"] for b in board[:25]], limit=30) if td else [],
            "error": (td.error if td else "Top traders are off on this server"),
            "free_ranks": self.TRADERS_FREE_RANKS, "all_open": access.has("positions"),
            "follow_limit": self.FOLLOW_PAID if access.has("alerts") else self.FOLLOW_FREE,
            "read_at": td.read_at if td else 0, "ts": now_ms(), "source": "Hyperliquid public API",
        }, dumps=dumps)

    async def trader_api(self, request: web.Request) -> web.Response:
        addr = request.match_info["addr"].lower()
        if not valid_addr(addr):
            return web.json_response({"error": "That is not a Hyperliquid account address."}, status=400)
        if not self.traders:
            return web.json_response({"error": "Top traders are off on this server"}, status=503)
        if not self._trader_open(self._access(request), addr):
            return self._locked("positions")
        try:
            return web.json_response(await self.traders.detail(addr), dumps=dumps)
        except HLError as e:
            return web.json_response({"error": str(e)}, status=502)

    async def trader_moves_api(self, request: web.Request) -> web.Response:
        """Moves of the traders this browser follows (it asks every ~15 s); asking keeps them watched."""
        if not self.traders:
            return web.json_response({"error": "Top traders are off on this server", "moves": []}, status=503)
        access = self._access(request)
        limit = self.FOLLOW_PAID if access.has("alerts") else self.FOLLOW_FREE
        want = [a.strip().lower() for a in request.query.get("addrs", "").split(",") if valid_addr(a.strip())]
        want = [a for a in dict.fromkeys(want) if self._trader_open(access, a)][:limit]
        try:
            since = int(request.query.get("since", "0") or 0)
        except ValueError:
            since = 0
        self.traders.follow(want)
        return web.json_response({"moves": self.traders.moves_for(want, since), "watching": want, "limit": limit,
                                  "error": self.traders.error, "ts": now_ms()}, dumps=dumps)

    # ---------- events ----------
    def _on_whale(self, ev: dict) -> None:
        self.whales.append(ev)
        self.whales_delayed.append(ev)
        store = getattr(self, "whale_store", None)
        if store is not None:
            store.add(ev)
        self.alerter.whale(ev)
        msg = dumps({"type": "whale", **ev})
        for cl in list(self.clients):
            if cl.access.has("data"):
                asyncio.create_task(cl.send(msg))

    def _spot_price(self, sym: str) -> float:
        """Live Binance spot price; else the last hourly close the signal engine has (backup exchanges)."""
        col = self.collectors.get("spot")
        f = col.flows.get(sym) if col else None
        if f is not None and getattr(f, "last_price", 0):
            return float(f.last_price)
        cs = self.signals.h1.get(sym) if getattr(self, "signals", None) else None
        return float(cs[-1][4]) if cs else 0.0

    def _on_chain(self, ev: dict) -> None:
        msg = dumps({"type": "chain", **ev})
        for cl in list(self.clients):
            if cl.access.has("data"):
                asyncio.create_task(cl.send(msg))

    async def onchain_api(self, request: web.Request) -> web.Response:
        oc = self.onchain
        if oc is None:
            return web.json_response({"enabled": False, "items": [], "status": {}})
        base = {"enabled": True, "min_usd": oc.min_usd, "status": oc.status, "labels": len(oc.labels)}
        if self._access(request).has("data"):
            return web.json_response({**base, "live": True, "items": oc.items(qint(request, "limit", 200, 1, 600))}, dumps=dumps)
        cut = int((time.time() - FREE_PREVIEW_DELAY_MIN * 60) * 1000)  # free: the last few, at least 15 minutes old
        return web.json_response({**base, "live": False, "delay_min": FREE_PREVIEW_DELAY_MIN,
                                  "items": oc.items(FREE_PREVIEW_WHALES, older_than_ms=cut)}, dumps=dumps)

    async def onchain_labels_api(self, request: web.Request) -> web.Response:
        if not self._is_owner(request):
            return web.json_response({"error": "Owner login needed."}, status=403)
        if self.onchain is None:
            return web.json_response({"error": "Wallet tracking is off (ONCHAIN_ENABLED=0)."}, status=400)
        if request.method == "POST":
            b = await _json(request)
            try:
                self.onchain.set_label(str(b.get("address", "")), str(b.get("name", "")))
            except ValueError as e:
                return web.json_response({"error": str(e)}, status=400)
        return web.json_response({"labels": self.onchain.labels})

    def _on_bigorder(self, ev: dict) -> None:
        self.bigorders.append(ev)
        msg = dumps({"type": "bigorder", **ev})
        for cl in list(self.clients):
            if cl.access.has("data"):
                asyncio.create_task(cl.send(msg))

    def live_markets(self) -> list[str]:
        """Markets that really have coins loaded (all configured ones while still starting)."""
        loaded = [m for m, c in self.collectors.items() if c.symbols]
        return loaded or list(self.collectors)

    def _futures_priority(self) -> list[str]:
        watched = [cl.focus[1] for cl in list(self.clients) if cl.focus and cl.focus[0] == "futures"]
        return list(dict.fromkeys(watched + self.cfg.focus_futures))

    def _on_position(self, ev: dict) -> None:
        self.alerter.position(ev)
        msg = dumps(ev)
        for cl in list(self.clients):
            if cl.access.has("positions"):
                asyncio.create_task(cl.send(msg))

    def today_rows(self, market: str) -> list[dict]:
        col = self.collectors.get(market)
        poll = self.today.get(market)
        if not col or not poll:
            return []
        rows = []
        # live stream data first, REST poll only fills coins the stream hasn't reported yet
        merged = {sym: f.today for sym, f in col.flows.items() if f.today}
        for sym, d in poll.data.items():
            merged.setdefault(sym, d)
        for sym, d in list(merged.items()):
            info = col.symbols.get(sym)
            f = col.flows.get(sym)
            rows.append({
                "symbol": sym,
                "base": info.base if info else sym.removesuffix("USDT"),
                "popular": bool(info and info.extra),
                **d,
                "price": f.last_price if f and f.last_price else d["price"],
            })
        return rows

    async def _broadcast_today(self) -> None:
        cache: dict[str, str] = {}
        for cl in list(self.clients):
            if not cl.today:
                continue
            full = cl.access.has("data")
            k = f"{cl.today}:{full}"
            if k not in cache:
                cache[k] = dumps(self._today_msg(cl.today, cl.access))
            await cl.send(cache[k])

    def _today_msg(self, market: str, access: Access) -> dict:
        rows = self.today_rows(market)
        full = access.has("data")
        free = self._free_rows(rows)
        return {"type": "today", "market": market, "rows": rows if full else free, "ts": now_ms(), "locked": 0 if full else max(0, len(rows) - len(free))}

    def _scanner_msg(self, market: str, window: str, access: Access) -> dict:
        full = access.has("data")
        col = self.collectors.get(market)
        rows = col.scanner_rows(window) if col else []
        if not full:
            rows = self._free_rows(rows)
        if not access.has("positions"):
            for r in rows:
                r["pos"] = None
        return {"type": "scanner", "market": market, "window": window, "rows": rows, "ts": now_ms(),
                "locked": 0 if full else len(col.flows) - len(rows) if col else 0}

    def _free_rows(self, rows: list[dict]) -> list[dict]:
        """Free visitors see only the free coins (FREE_COINS)."""
        return [r for r in rows if r.get("symbol") in self.payments.free_coins]

    def _check_signals(self, col: MarketCollector) -> None:
        if not self.alerter.enabled:
            return
        for row in col.scanner_rows("5m"):
            key = (col.market, row["symbol"])
            old = self._last_signal.get(key, "NEUTRAL")
            if row["signal"] != old:
                self._last_signal[key] = row["signal"]
                self.alerter.signal(col.market, row["symbol"], old, row["signal"], row)

    async def _broadcast_scanner(self) -> None:
        cache: dict[tuple[str, str], str] = {}
        for cl in list(self.clients):
            # A tab may stay connected for longer than the trial or subscription.
            if cl.access.exp and cl.access.exp <= time.time():
                cl.access = self.payments.access(None)
                cl.focus = None
                cl.metals = False
                await cl.send({"type": "access", **cl.access.view()})
                for stream in ("whales", "bigorders", "positions"):
                    await cl.send({"type": stream, "items": []})
            if not cl.scanner:
                continue
            full = cl.access.has("data")
            key = (*cl.scanner, full, cl.access.has("positions"))
            if key not in cache:
                cache[key] = dumps(self._scanner_msg(key[0], key[1], cl.access))
            await cl.send(cache[key])

    async def _broadcast_metals(self) -> None:
        subs = [c for c in list(self.clients) if c.metals and c.access.has("forex")]
        if not subs:
            return
        msg = dumps({"type": "metals", **self.metals_view()})
        for cl in subs:
            await cl.send(msg)

    def metals_view(self, series_sec: int = 300) -> dict:
        view = self.metals.view(series_sec)
        feed = getattr(self, "pricefeed", None)
        view["public_feed"] = feed.view() if feed else {"on": False, "symbols": [], "venues": [], "errors": {}}
        fut = self.collectors.get("futures")
        spot = self.collectors.get("spot")
        pairs = []
        for mt5_sym, bin_sym in self.cfg.mt5_pairs.items():
            item: dict = {"mt5": mt5_sym, "binance": bin_sym, "market": "futures"}
            mt = view["symbols"].get(mt5_sym)
            col = fut if fut and bin_sym in fut.flows else None
            if col is None and bin_sym == "XAUUSDT" and spot and "PAXGUSDT" in spot.flows:
                # no futures here (e.g. Render): PAX Gold on spot = 1 troy ounce of gold, real exchange flow
                col, bin_sym = spot, "PAXGUSDT"
                item.update(binance="PAXGUSDT", market="spot")
            if col is None and not mt:
                continue  # nothing to show for this metal on this server
            if col is not None:
                f = col.flows[bin_sym]
                item["binance_price"] = f.last_price
                item["binance_flow"] = {
                    k: f.window_stats(k, self.cfg.heavy_delta_ratio, self.cfg.heavy_spike, self.cfg.lean_delta_ratio) for k in ("1m", "5m", "15m", "1h")
                }
                item["binance_book"] = f.book_view()
            if mt and mt.get("mid") and item.get("binance_price"):
                item["basis"] = round(item["binance_price"] - mt["mid"], 4)
                item["basis_pct"] = round(item["basis"] / mt["mid"] * 100, 4)
            pairs.append(item)
        view["pairs"] = pairs
        return view

    async def _send_focus(self, cl: Client) -> None:
        market, sym = cl.focus  # type: ignore[misc]
        col = self.collectors.get(market)
        if not col:
            return
        detail = col.symbol_detail(sym)
        if detail is not None and market == "futures" and self.positions and cl.access.has("positions"):
            detail["positions"] = self.positions.detail(sym)
        if detail is None:
            await cl.send({"type": "focus", "market": market, "symbol": sym, "error": "Symbol not in the tracked top list"})
            cl.focus = None
            return
        f = col.flows[sym]
        trades = f.trades_after(cl.focus_last_trade)
        if trades:
            cl.focus_last_trade = max(t[5] for t in trades)
        cvd = [p for p in f.cvd_series(5) if p[0] > cl.focus_last_sec]
        if cvd:
            cl.focus_last_sec = cvd[-1][0] - 1  # resend the still-open second
        await cl.send({"type": "focus", "market": market, "symbol": sym, "detail": detail, "trades": trades[-200:], "cvd": cvd, "ts": now_ms()})

    # ---------- client websocket ----------
    async def ws_handler(self, request: web.Request) -> web.WebSocketResponse:
        if len(self.clients) >= self.cfg.max_clients:
            raise web.HTTPServiceUnavailable(text="FlowRadar is full right now - try again in a minute.")
        ws = web.WebSocketResponse(heartbeat=30, compress=True, max_msg_size=1 << 16)
        await ws.prepare(request)
        cl = Client(ws)
        cl.access = self._access(request)
        self.clients.add(cl)
        await cl.send({"type": "hello", "version": VERSION, "markets": self.live_markets(), "windows": list(WINDOWS),
                       "problem": self.soft_problem or self.universe_error, "soft": bool(self.soft_problem)})
        await cl.send({"type": "access", **cl.access.view()})
        await cl.send({"type": "whales", "items": list(self.whales)[-100:] if cl.access.has("data") else []})
        await cl.send({"type": "bigorders", "items": list(self.bigorders)[-100:] if cl.access.has("data") else []})
        await cl.send({"type": "positions", "items": list(self.positions.events)[-100:] if self.positions and cl.access.has("positions") else []})
        try:
            async for msg in ws:
                if msg.type != aiohttp.WSMsgType.TEXT:
                    continue
                try:
                    data = loads(msg.data)
                except Exception:
                    continue
                await self._client_op(cl, data)
        finally:
            self.clients.discard(cl)
        return ws

    async def _client_op(self, cl: Client, d: dict) -> None:
        op = d.get("op")
        if op == "scanner":
            m, w = d.get("market"), d.get("window", "5m")
            cl.scanner = (m, w) if m in self.collectors and w in WINDOWS else None
        elif op == "focus":
            m, s = d.get("market"), (d.get("symbol") or "").upper()
            col = self.collectors.get(m)
            if not col or not s:
                cl.focus = None
                return
            if s not in col.flows:
                await cl.send({"type": "focus", "market": m, "symbol": s, "error": "Symbol not in the tracked top list"})
                return
            if not cl.access.has("data") and s not in self.payments.free_coins:
                cl.focus = None
                await cl.send({"type": "focus", "market": m, "symbol": s, "error": "pro", "locked": True})
                return
            ok = col.books.ensure(s)
            cl.focus = (m, s)
            cl.focus_last_trade = 0
            cl.focus_last_sec = 0
            f = col.flows[s]
            await cl.send({
                "type": "focus_init", "market": m, "symbol": s, "full_book": ok,
                "heatmap": col.books.heatmap(s, self.cfg.heatmap_history_sec),
                "cvd": f.cvd_series(900),
                "trades": list(f.recent_trades),
            })
            if f.recent_trades:
                cl.focus_last_trade = max(t[5] for t in f.recent_trades)
        elif op == "today":
            m = d.get("market")
            cl.today = m if m in self.collectors else None
            if cl.today:
                await cl.send(self._today_msg(m, cl.access))
        elif op == "metals":
            cl.metals = bool(d.get("on", True))
            if cl.metals and cl.access.has("forex"):
                await cl.send({"type": "metals", **self.metals_view()})
        elif op == "flow":
            cl.flow = bool(d.get("on", True))
            if cl.flow:
                cl.flow_seen = 0
                await self._send_flow(cl)
        elif op == "license":  # the visitor started a trial / paid while connected
            cl.access = self.payments.access(d.get("token"), owner=cl.access.tier == "owner")
            await cl.send({"type": "access", **cl.access.view()})

    async def client_log(self, request: web.Request) -> web.Response:
        """Browser errors (window.onerror / unhandled promise rejections) land in the server log."""
        ip = client_ip(request)
        now = time.time()
        hits = [t for t in self._clientlog_hits.get(ip, []) if now - t < 60]
        if len(hits) >= 10:  # at most 10 reports a minute per visitor
            return web.json_response({"ok": False}, status=429)
        self._clientlog_hits[ip] = hits + [now]
        if getattr(self, "monitor", None):
            self.monitor.browser_error(ip, now)
        if len(self._clientlog_hits) > 5000:
            self._clientlog_hits.clear()
        try:
            d = await request.json()
        except Exception:
            d = {}
        clean = lambda v, n: str(v or "")[:n].replace("\n", " | ")  # noqa: E731
        log.warning("browser error [%s] %s at %s (%s) ua=%s", clean(d.get("kind"), 20), clean(d.get("message"), 300),
                    clean(d.get("where"), 200), clean(d.get("page"), 80), clean(request.headers.get("User-Agent"), 80))
        return web.json_response({"ok": True})

    async def healthz(self, request: web.Request) -> web.Response:
        """Tiny, public uptime check (for UptimeRobot / Render): 200 when the server runs and has market data."""
        live = any(c.symbols for c in self.collectors.values())
        return web.json_response({"ok": True, "market_data": live, "version": VERSION})

    async def healthz_deep(self, request: web.Request) -> web.Response:
        """Uptime check that also fails when live data, the coin list or Signals stop (503 + problem names).
        Only names, never error text: safe to be public."""
        st = self.monitor.status() if getattr(self, "monitor", None) else {"ok": True, "problems": [], "checked_at": 0}
        if not st["checked_at"] and getattr(self, "monitor", None):  # first minutes after a start: check now
            self.monitor.current = self.monitor.problems()
            st = self.monitor.status()
        st["version"] = VERSION
        st["memory_mb"] = _rss_mb()  # Render's free plan stops the server above 512 MB
        return web.json_response(st, status=200 if st["ok"] else 503, dumps=dumps, headers={"Cache-Control": "no-store"})

    async def poll_api(self, request: web.Request) -> web.Response:
        """Backup for browsers/networks that block WebSockets: returns the same messages the live socket would send.
        The page calls it every ~2s with what it is watching and where it left off."""
        d = await _json(request)
        cl = _Collector()
        cl.access = self._access(request)
        if d.get("hello"):
            await cl.send({"type": "hello", "version": VERSION, "markets": self.live_markets(), "windows": list(WINDOWS),
                           "problem": self.soft_problem or self.universe_error, "soft": bool(self.soft_problem)})
        await cl.send({"type": "access", **cl.access.view()})
        sc = d.get("scanner")
        if isinstance(sc, list) and len(sc) == 2 and sc[0] in self.collectors and sc[1] in WINDOWS:
            await cl.send(self._scanner_msg(sc[0], sc[1], cl.access))
        if d.get("today") in self.collectors:
            await cl.send(self._today_msg(d["today"], cl.access))
        if d.get("metals"):
            await self._client_op(cl, {"op": "metals", "on": True})
        if d.get("events"):
            await cl.send({"type": "whales", "items": list(self.whales)[-100:] if cl.access.has("data") else []})
            await cl.send({"type": "bigorders", "items": list(self.bigorders)[-100:] if cl.access.has("data") else []})
            await cl.send({"type": "positions", "items": list(self.positions.events)[-100:] if self.positions and cl.access.has("positions") else []})
        if d.get("flow"):
            since = d.get("flow_since")
            await cl.send(self.flow_msg(cl.access, since if isinstance(since, int) and since > 0 else now_ms()))
        fo = d.get("focus")
        if isinstance(fo, list) and len(fo) == 2:
            if d.get("focus_init"):
                await self._client_op(cl, {"op": "focus", "market": fo[0], "symbol": fo[1]})
            elif fo[0] in self.collectors and (cl.access.has("data") or str(fo[1]).upper() in self.payments.free_coins):
                cl.focus = (fo[0], str(fo[1]).upper())
                cl.focus_last_trade = int(d.get("ft") or 0)
                cl.focus_last_sec = int(d.get("fs") or 0)
                await self._send_focus(cl)
        return web.json_response({"messages": cl.out, "ft": cl.focus_last_trade, "fs": cl.focus_last_sec}, dumps=dumps)

    # ---------- MT5 bridge ingest ----------
    async def mt5_ingest(self, request: web.Request) -> web.WebSocketResponse:
        token = request.query.get("token", "") or request.headers.get("X-Bridge-Token", "")
        if not self.cfg.mt5_token or not hmac.compare_digest(token, self.cfg.mt5_token):
            raise web.HTTPUnauthorized(text="bad or missing MT5_BRIDGE_TOKEN")
        ws = web.WebSocketResponse(heartbeat=30, max_msg_size=4 << 20)
        await ws.prepare(request)
        self.metals.bridge_connected = True
        self.mt5desk.attach(ws)
        log.info("MT5 bridge connected from %s", request.remote)
        try:
            async for msg in ws:
                if msg.type == aiohttp.WSMsgType.TEXT:
                    try:
                        m = loads(msg.data)
                        if m.get("type") in ("rates", "account", "result"):
                            for job in self.mt5desk.handle(m):  # orders run in the background: the stream keeps flowing
                                asyncio.create_task(job)
                        else:
                            self.metals.handle(m)
                    except Exception:
                        log.exception("bad MT5 message")
        finally:
            self.mt5desk.detach()
            self.metals.bridge_connected = False
            log.info("MT5 bridge disconnected")
        return ws

    # ---------- REST ----------
    async def health(self, request: web.Request) -> web.Response:
        return web.json_response({
            "ok": self.universe_error is None and bool(self.universe_loaded_at),
            "version": VERSION,
            "uptime_sec": round(time.time() - self.started),
            "universe_error": self.universe_error,
            "loading": dict(STAGE),
            "clients": len(self.clients),
            "markets": {m: c.stats() for m, c in self.collectors.items()},
            "mt5_bridge": self.metals.bridge_connected,
            "telegram_alerts": self.alerter.enabled,
            "login_required": self.auth.required,
            "trading": {"enabled": self.trader.enabled, "mode": self.trader.status()["mode"]} if hasattr(self, "trader") else None,
        }, dumps=dumps)

    async def desk_api(self, request: web.Request) -> web.Response:
        user = await self._user(request)
        if not user:
            raise web.HTTPForbidden()
        body = await _json(request) if request.method == "POST" else None
        return web.json_response(await preferences(self.users, user["id"], body),
                                 headers={"Cache-Control": "private, no-store"})

    async def listing_api(self, request: web.Request) -> web.Response:
        return web.json_response(await self.listings.read(self.session))

    async def scanner(self, request: web.Request) -> web.Response:
        m = request.query.get("market", "spot")
        w = request.query.get("window", "5m")
        col = self.collectors.get(m)
        if not col or w not in WINDOWS:
            raise web.HTTPBadRequest(text="market must be spot|futures, window one of " + ",".join(WINDOWS))
        rows = col.scanner_rows(w)
        sort = request.query.get("sort", "score")
        rev = request.query.get("order", "desc") == "desc"
        rows.sort(key=lambda r: (r.get(sort) or 0) if not isinstance(r.get(sort), str) else 0, reverse=rev)
        limit = qint(request, "limit", 200, 1, 500)
        if not self._access(request).has("data"):
            rows = self._free_rows(rows)
        if request.query.get("desk") == "1" and m == "futures" and self.positions and self._access(request).has("positions"):
            for row in rows[:limit]:
                row["funding"] = self.positions.funding.get(row["symbol"])
        return web.json_response({"market": m, "window": w, "rows": rows[:limit], "ts": now_ms()}, dumps=dumps)

    async def symbol(self, request: web.Request) -> web.Response:
        col = self.collectors.get(request.match_info["market"])
        sym = request.match_info["symbol"].upper()
        acc = self._access(request)
        if not acc.has("data") and sym not in self.payments.free_coins:
            return self._locked("data")
        d = col.symbol_detail(sym) if col else None
        if d is None:
            raise web.HTTPNotFound(text="symbol not tracked")
        if request.match_info["market"] == "futures" and self.positions and acc.has("positions"):
            d["positions"] = self.positions.detail(sym)
        return web.json_response(d, dumps=dumps)

    async def heatmap(self, request: web.Request) -> web.Response:
        col = self.collectors.get(request.match_info["market"])
        sym = request.match_info["symbol"].upper()
        if not col:
            raise web.HTTPNotFound()
        if not self._access(request).has("data") and sym not in self.payments.free_coins:
            return self._locked("data")
        if request.query.get("desk") == "1" and sym in col.flows:
            col.books.ensure(sym)
        secs = qint(request, "seconds", 600, 10, self.cfg.heatmap_history_sec)
        return web.json_response({"symbol": sym, "frames": col.books.heatmap(sym, secs)}, dumps=dumps)

    # ---------- free previews (delayed, few rows) ----------
    def _snap_forex(self, now: float | None = None) -> None:
        """Remember every forex / metal price now, so free visitors can be shown the price from 15 minutes ago."""
        try:
            v = self.metals_view(60)
        except Exception:
            return
        prices: dict = {}
        for sym, m in (v.get("symbols") or {}).items():
            if m.get("mid"):
                prices[sym] = {"symbol": sym, "name": m.get("description") or sym, "category": m.get("category") or "", "price": m["mid"]}
        for p in v.get("pairs") or []:
            if p.get("binance_price"):
                prices.setdefault(p["binance"], {"symbol": p["binance"], "name": f"{p['mt5']} on Binance", "category": "metals", "price": p["binance_price"]})
        if prices:
            self.fx_snaps.append((time.time() if now is None else now, prices))

    def whales_preview(self, now: float | None = None) -> dict:
        """The last FREE_PREVIEW_WHALES whale trades that are at least FREE_PREVIEW_DELAY_MIN minutes old."""
        cut = ((time.time() if now is None else now) - FREE_PREVIEW_DELAY_MIN * 60) * 1000
        old = [w for w in self.whales_delayed if w.get("time", 0) <= cut]
        return {"delay_min": FREE_PREVIEW_DELAY_MIN, "limit": FREE_PREVIEW_WHALES, "items": old[-FREE_PREVIEW_WHALES:][::-1]}

    def forex_preview(self, now: float | None = None) -> dict:
        """Forex and metal prices as they were FREE_PREVIEW_DELAY_MIN minutes ago (no order flow)."""
        cut = (time.time() if now is None else now) - FREE_PREVIEW_DELAY_MIN * 60
        snap = next(((t, p) for t, p in reversed(self.fx_snaps) if t <= cut), None)
        if snap is None:
            return {"delay_min": FREE_PREVIEW_DELAY_MIN, "as_of": None, "symbols": []}
        return {"delay_min": FREE_PREVIEW_DELAY_MIN, "as_of": int(snap[0] * 1000), "symbols": sorted(snap[1].values(), key=lambda x: x["symbol"])}

    async def app_info_api(self, request: web.Request) -> web.Response:
        """Version, size and SHA-256 of the published Android APK, cached 15 minutes.

        Reads the release's app.json from its plain download link first (not GitHub's API, which allows only
        60 calls an hour per address and a shared server address runs out), then the API for anything missing."""
        now = time.time()
        cached = getattr(self, "_app_info", None)
        if cached and now - cached[0] < cached[2]:
            return web.json_response(cached[1])
        info: dict = {"url": APP_DOWNLOAD, "version": None, "size": None, "sha256": None, "signed": None, "built": None}
        t = aiohttp.ClientTimeout(total=10)

        def take(meta: dict) -> None:
            for k in ("version", "size", "sha256", "signed", "built"):
                if meta.get(k) not in (None, "") and info[k] in (None, ""):
                    info[k] = meta[k]

        try:
            async with self.session.get(APP_META, timeout=t) as r:
                r.raise_for_status()
                take(loads(await r.text()))
        except Exception as e:
            log.info("app.json download unavailable (%s)", e)
        if info["version"] is None or info["size"] is None:
            try:
                async with self.session.get(APP_RELEASE, headers={"Accept": "application/vnd.github+json"}, timeout=t) as r:
                    r.raise_for_status()
                    rel = await r.json()
                assets = {a.get("name"): a for a in rel.get("assets", [])}
                if "FlowRadar.apk" in assets:
                    take({"size": assets["FlowRadar.apk"].get("size"), "built": assets["FlowRadar.apk"].get("updated_at")})
                if info["version"] is None and "app.json" in assets:
                    async with self.session.get(assets["app.json"]["browser_download_url"], timeout=t) as r:
                        r.raise_for_status()
                        take(loads(await r.text()))
            except Exception as e:
                log.info("app info unavailable (%s)", e)
        if info["version"] is None and cached:
            return web.json_response(cached[1])
        if info["sha256"] and not re.fullmatch(r"[0-9a-f]{64}", str(info["sha256"])):
            info["sha256"] = None  # never show something that is not a real checksum
        # a failed look is tried again after a minute, not kept for 15
        self._app_info = (now, info, 900 if info["version"] else 60)
        return web.json_response(info)

    async def whales_preview_api(self, request: web.Request) -> web.Response:
        return web.json_response(self.whales_preview(), dumps=dumps)

    async def forex_preview_api(self, request: web.Request) -> web.Response:
        return web.json_response(self.forex_preview(), dumps=dumps)

    DERIVS_FREE = ("BTCUSDT", "ETHUSDT")

    async def derivs_api(self, request: web.Request) -> web.Response:
        """Funding, open interest, recent liquidations and a liquidation price ladder for one coin.
        BTC, ETH and the free coins for everyone; other coins with the positions plan."""
        sym = request.match_info["symbol"].upper()
        if not re.fullmatch(r"[A-Z0-9]{2,15}USDT", sym):
            raise web.HTTPBadRequest(text="symbol must look like BTCUSDT")
        if sym not in self.DERIVS_FREE and sym not in self.payments.free_coins and not self._access(request).has("positions"):
            return self._locked("positions")
        return web.json_response(await self.derivs.get(sym), dumps=dumps)

    def _asset_prices(self) -> dict[str, float]:
        col = self.collectors.get("spot")
        if not col:
            return {}
        return {s: f.last_price for s, f in col.flows.items() if getattr(f, "last_price", 0)}

    async def journal_api(self, request: web.Request) -> web.Response:
        """The connected Binance account's own closed trades for the last 1-7 days, with mistake flags. Paid."""
        if not self._access(request).has("data"):
            return self._locked("data")
        market = request.query.get("market", "futures")
        if market not in ("spot", "futures"):
            raise web.HTTPBadRequest(text="market must be spot|futures")
        days = qint(request, "days", 7, 1, 7)
        t = self._trader(request)
        try:
            got = await t.fills(market, days)
        except TradeError as e:
            return web.json_response({"error": str(e)}, status=400)
        out = build_journal(got["fills"], self._asset_prices(), market, got["start"])
        return web.json_response({**out, "market": market, "days": days, "symbols": got["symbols"], "fills": len(got["fills"]),
                                  "complete": got["complete"],
                                  "mode": "live" if t.cfg.trading_mode == "live" else "testnet", "ts": now_ms()}, dumps=dumps)

    async def note_api(self, request: web.Request) -> web.Response:
        """Today's plain-language note on big-money activity, rebuilt at most every 15 minutes. Free."""
        return web.json_response(await self._note_data(), dumps=dumps)

    async def _note_data(self) -> dict:
        if self._note and time.time() - self._note[0] < 900:
            return self._note[1]
        derivs = {}
        for sym in self.DERIVS_FREE:
            try:
                derivs[sym] = await self.derivs.get(sym)
            except Exception:
                pass
        whales = list(self.whales_delayed)
        store = getattr(self, "whale_store", None)
        # with saved big trades the note covers the whole day, not only the time since this restart
        start = store.since if store is not None and store.permanent and store.since else int(self.started * 1000)
        if whales and len(whales) == self.whales_delayed.maxlen:
            start = max(start, int(whales[0].get("time") or 0))  # older big trades fell out of memory
        board = self.bigtraders.rows(list(self.cfg.big_traders_symbols)) if self.bigtraders else []
        note = build_note(whales, board, derivs, now_ms(), start)
        self._note = (time.time(), note)
        return note

    async def whales_api(self, request: web.Request) -> web.Response:
        if not self._access(request).has("data"):
            return self._locked("data")
        limit = qint(request, "limit", 100, 1, 500)
        return web.json_response({"items": list(self.whales)[-limit:]}, dumps=dumps)

    async def today_api(self, request: web.Request) -> web.Response:
        m = request.query.get("market", "futures")
        if m not in self.collectors:
            raise web.HTTPBadRequest(text="market must be spot|futures")
        rows = self.today_rows(m)
        return web.json_response({"market": m, "rows": rows if self._access(request).has("data") else self._free_rows(rows), "ts": now_ms()}, dumps=dumps)

    async def _backup_chart(self, market: str, sym: str, interval: str, limit: int) -> tuple[list, str]:
        """Chart candles from OKX or Gate.io (spot only), cached 30 s. Bought volume is unknown there: -1."""
        if market != "spot" or self.feed is None or interval not in STEP_MS:
            return [], ""
        key = (sym, interval, limit)
        hit = self._backup_charts.get(key)
        if hit and time.time() - hit[0] < 30:
            return hit[1], hit[2]
        try:
            ks = await self.feed.klines(sym, interval, limit=limit)
        except Exception:
            return [], ""
        rows = [[int(k[0]) // 1000, k[1], k[2], k[3], k[4], round(k[6]), round(k[7]) if k[7] >= 0 else -1] for k in ks]
        if len(self._backup_charts) > 300:
            self._backup_charts.clear()
        self._backup_charts[key] = (time.time(), rows, self.feed.last_source)
        return rows, self.feed.last_source

    async def klines_api(self, request: web.Request) -> web.Response:
        m = request.match_info["market"]
        sym = request.match_info["symbol"].upper()
        interval = request.query.get("interval", "1m")
        limit = qint(request, "limit", 300, 10, 1000)
        end = qint(request, "end", 0, 0, 10**11)  # unix seconds: candles up to this time (bar replay); 0 = newest
        col = self.collectors.get(m)
        if not col or sym not in col.flows or interval not in INTERVALS:
            raise web.HTTPBadRequest(text="unknown market/symbol or interval")
        if not self._access(request).has("data") and sym not in self.payments.free_coins:
            return self._locked("data")
        venue = request.query.get("venue")
        if venue is not None:
            if venue not in ("okx", "gate") or m != "spot" or interval not in STEP_MS or end:
                raise web.HTTPBadRequest(text="unsupported comparison")
            if not self._access(request).has("signals"):
                return self._locked("signals")
            key = (venue, sym, interval, "comparison")
            async with self._venue_limit:
                cached = self._backup_charts.get(key)
                if cached is None or time.time() - cached[0] >= 30:
                    feed = CandleFeed(None, self.session, backups=(venue,))
                    try:
                        ks = await asyncio.wait_for(feed.klines(sym, interval, limit=30), timeout=8)
                        recent = [[int(k[0]) // 1000, *k[1:5], round(k[6]), -1] for k in ks]
                    except Exception:
                        recent = []
                    if len(self._backup_charts) >= 300:
                        self._backup_charts.clear()
                    cached = (time.time(), recent, venue)
                    self._backup_charts[key] = cached
            return web.json_response({"symbol": sym, "interval": interval, "source": venue,
                                      "candles": cached[1][-limit:]}, dumps=dumps)
        try:
            rows = await self.klines.get(m, sym, interval, limit, end)
            source = "binance"
        except Exception as e:
            # Binance history unreachable (e.g. blocked cloud IP): a backup exchange's history, else candles from live trades
            rows, source = await self._backup_chart(m, sym, interval, limit)
            if not rows:
                secs = {"1m": 60, "3m": 180, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600}.get(interval)
                rows = col.flows[sym].candles(secs, limit) if secs else []
                source = "live"
            if end:  # the backups only have recent candles: keep the ones up to `end`
                rows = [r for r in rows if r[0] <= end]
            if not rows and end:
                raise web.HTTPBadGateway(text="Older candle history is not available on this server right now.")
            if not rows:
                raise web.HTTPBadGateway(text=f"Candle history unavailable ({e}); live candles build up after a few minutes.")
        return web.json_response({"symbol": sym, "interval": interval, "candles": rows, "source": source}, dumps=dumps)

    async def positions_api(self, request: web.Request) -> web.Response:
        if not self._access(request).has("positions"):
            return self._locked("positions")
        limit = qint(request, "limit", 100, 1, 300)
        items = list(self.positions.events)[-limit:] if self.positions else []
        return web.json_response({"items": items, "available": self.positions is not None,
                                  "error": self.positions.error if self.positions else "Futures are off on this server"}, dumps=dumps)

    async def bigorders_api(self, request: web.Request) -> web.Response:
        if not self._access(request).has("data"):
            return self._locked("data")
        limit = qint(request, "limit", 100, 1, 500)
        return web.json_response({"items": list(self.bigorders)[-limit:]}, dumps=dumps)

    # ---------- login ----------
    async def login_api(self, request: web.Request) -> web.Response:
        try:
            body = await request.json()
        except Exception:
            body = {}
        ip = client_ip(request)
        if self.auth.blocked(ip):
            return web.json_response({"error": "Too many wrong tries. Owner login is locked for 15 minutes."}, status=429)
        token = self.auth.login(str(body.get("password", "")), ip, str(body.get("code", "")))
        if not token:
            await asyncio.sleep(1.0)  # slows down guessing
            return web.json_response({"error": "Wrong password or code." if self.auth.needs_code else "Wrong password."}, status=401)
        return web.json_response({"token": token})

    async def auth_api(self, request: web.Request) -> web.Response:
        return web.json_response({
            "required": self.auth.required and not self.cfg.public_view,  # login needed just to view
            "trade_login": self.auth.required,  # only for the owner's .env keys; website keys need no login
            "public": self.cfg.public_view,
            "ok": self.auth.check(_token(request)),
            "code": self.auth.needs_code,  # owner login also asks for a 6-digit authenticator code
        })

    # ---------- trading ----------
    async def _trade(self, coro) -> web.Response:  # type: ignore[no-untyped-def]
        try:
            return web.json_response(await coro, dumps=dumps)
        except TradeError as e:
            return web.json_response({"error": str(e)}, status=400)

    def _paid_live_expiry(self, request: web.Request) -> int:
        """Validate a subscription independently of trial, owner and billing-off feature access."""
        if not self.payments.enabled:
            return 0
        token = request.headers.get("X-FR-License")
        if not token or not token.isascii():
            return 0
        license_data = self.payments.signer.verify(token, "lic")
        if not license_data or license_data.get("plan") not in ("lite", "pro"):
            return 0
        expiry = license_data.get("exp")
        return expiry if type(expiry) is int and expiry > time.time() else 0

    def _require_live_plan(self, request: web.Request, trader: Trader) -> None:
        if trader.cfg.trading_mode == "live" and not self._paid_live_expiry(request):
            raise web.HTTPPaymentRequired(
                text='{"error":"Real orders and leverage changes require an active Lite or Pro subscription.","locked":true,"feature":"live_trading"}',
                content_type="application/json",
            )

    async def trade_status(self, request: web.Request) -> web.Response:
        try:
            st = self._trader(request).status()
        except web.HTTPForbidden as e:  # real money switched off: say so plainly (no error in the page)
            return web.json_response({"enabled": False, "mode": "live", "problem": loads(e.text or "{}").get("error", "Not allowed.")})
        acct = self._account(request)
        st["account"] = self.accounts.public(acct[0]) if acct else None
        st["paid_live_until"] = self._paid_live_expiry(request) if st.get("mode") == "live" else 0
        return web.json_response(st)

    async def trade_account(self, request: web.Request) -> web.Response:
        return await self._trade(self._trader(request).account(request.query.get("market", "spot")))

    async def trade_orders(self, request: web.Request) -> web.Response:
        async def run() -> dict:
            return {"orders": await self._trader(request).open_orders(request.query.get("market", "spot"), request.query.get("symbol") or None)}
        return await self._trade(run())

    async def trade_order(self, request: web.Request) -> web.Response:
        body = await _json(request)
        if body.get("confirm") is not True:
            return web.json_response({"error": "Order not confirmed."}, status=400)
        trader = self._trader(request)
        # Only a strict futures reduce-only order can bypass the entry gate.
        if not (body.get("market") == "futures" and body.get("reduce_only") is True):
            self._require_live_plan(request, trader)
        bad = self._pin_problem(request, body)
        if bad is not None:
            return bad
        return await self._trade(trader.place(body))

    async def trade_guard(self, request: web.Request) -> web.Response:
        """Daily loss limit and cool-down for this browser's connected key (or the owner's): GET reads, POST sets."""
        async def run() -> dict:
            t = self._trader(request)
            if request.method == "POST":
                b = await _json(request)
                try:
                    loss, cool = float(b.get("daily_loss_usd") or 0), float(b.get("cooldown_min") or 0)
                except (TypeError, ValueError):
                    raise TradeError("Enter numbers for the loss limit and the cool-down.") from None
                if loss < 0 or cool < 0 or loss > 1e9:
                    raise TradeError("The loss limit and cool-down can't be negative.")
                return {"ok": True, "guard": t.guard.set(loss, cool)}
            return {"guard": t.guard.view()}
        return await self._trade(run())

    async def trade_cancel(self, request: web.Request) -> web.Response:
        b = await _json(request)
        return await self._trade(self._trader(request).cancel(b.get("market", ""), str(b.get("symbol", "")).upper(), b.get("order_id", 0)))

    async def trade_close(self, request: web.Request) -> web.Response:
        b = await _json(request)
        if b.get("confirm") is not True:
            return web.json_response({"error": "Not confirmed."}, status=400)
        bad = self._pin_problem(request, b)
        if bad is not None:
            return bad
        return await self._trade(self._trader(request).close_position(str(b.get("symbol", "")).upper()))

    # ---------- liquidation map and alert feed ----------
    async def _okx_ct_val(self, inst: str) -> float | None:
        """OKX contract size (coins per contract), asked once per coin; None while OKX can't be reached."""
        d = self.derivs
        if inst in d.ct_val:
            return d.ct_val[inst]
        if time.time() - self._ct_miss.get(inst, 0.0) < 600:
            return None
        try:
            j = await d._get(d.okx + "/api/v5/public/instruments", {"instType": "SWAP", "instId": inst})
            d.ct_val[inst] = float(j["data"][0]["ctVal"])
            return d.ct_val[inst]
        except Exception:
            self._ct_miss[inst] = time.time()
            return None

    async def _real_liqs(self, sym: str, since: int) -> list[dict]:
        """Real liquidations of one coin since a time: Binance's force-order stream (kept since this server started)
        and OKX's liquidation channel (24 hours). Both are samples, not every liquidation."""
        out: list[dict] = []
        pos = self.positions.data.get(sym) if self.positions else None
        if pos is not None:
            out += [{"time": t, "side": side, "price": px, "usd": round(usd_, 2), "venue": "Binance"}
                    for t, side, usd_, px in list(pos.liqs) if t > since]
        feed = getattr(self.derivs, "liq_feed", None)
        if feed is not None and feed.since:
            inst = okx_inst(sym)
            uly = inst.removesuffix("-SWAP")
            if feed.events.get(uly):
                ct = await self._okx_ct_val(inst)
                if ct:
                    out += [e for e in okx_events(feed.block(uly), ct) if e["time"] > since]
        return out

    def _liqmap(self) -> LiqMapDesk:
        lm = getattr(self, "_liqmap_desk", None)
        if lm is None:
            d = self.derivs

            def refused() -> None:
                d.binance_blocked_until = time.time() + DERIVS_BLOCK_SEC

            lm = self._liqmap_desk = LiqMapDesk(d._get, d.binance, d.okx, self._real_liqs,
                                                lambda: time.time() < d.binance_blocked_until, refused)
        return lm

    async def liqmap_api(self, request: web.Request) -> web.Response:
        """Estimated liquidation levels (heatmap) + real liquidations for one coin. Free coins for everyone, every
        coin with the paid plans."""
        sym = request.match_info["symbol"].upper()
        if not re.fullmatch(r"[A-Z0-9]{2,15}USDT", sym):
            raise web.HTTPBadRequest(text="symbol must look like BTCUSDT")
        if sym not in self.payments.free_coins and not self._access(request).has("data"):
            return self._locked("data")
        rng = request.query.get("range", "1d")
        if rng not in LIQMAP_RANGES:
            raise web.HTTPBadRequest(text="range must be one of " + ", ".join(LIQMAP_RANGES))
        return web.json_response(await self._liqmap().get(sym, rng), dumps=dumps)

    async def alert_inbox_api(self, request: web.Request) -> web.Response:
        if not self.cfg.public_view:
            return web.json_response({"error": "External alerts require a public server."}, status=403)
        body = await _json(request)
        return self.external_alerts.control(self._access(request), body.get("action"))

    async def external_alert_api(self, request: web.Request) -> web.Response:
        if not self.cfg.public_view:
            return web.Response(status=404)
        if request.content_length is None or request.content_length > 256:
            return web.Response(status=413)
        if request.content_type != "application/json":
            return web.Response(status=415)
        return self.external_alerts.receive(request.match_info["address"], await _json(request), self._alert_price)

    def _alert_price(self, sym: str) -> dict:
        cfg = self.cfg
        for m in ("futures", "spot"):
            col = self.collectors.get(m)
            f = col.flows.get(sym) if col else None
            if f is not None and getattr(f, "last_price", 0):
                w = f.window_stats("5m", cfg.heavy_delta_ratio, cfg.heavy_spike, cfg.lean_delta_ratio)
                data = {"price": f.last_price, "signal": w.get("signal"), "market": m}
                trades = getattr(f, "recent_trades", None)
                if trades and 0 <= now_ms() - trades[-1][0] < 15000 and f.covered_sec("5m") >= 300 and w.get("volume_usd"):
                    data["confirm"] = {"spike": w["spike"], "buy": w["buy_pct"],
                                       "whales": w["whale_buy_usd"] + w["whale_sell_usd"]}
                return data
        return {"price": None, "signal": None, "market": None}

    async def alerts_feed_api(self, request: web.Request) -> web.Response:
        """Price, 5-minute order-flow signal, big trades and liquidations since `since` (ms) for the coins that have
        an alert rule in this browser (at most 20). Free coins for everyone, every coin with the paid plans."""
        syms = parse_symbols(request.query.get("symbols", ""))
        try:
            since = int(request.query.get("since", "0") or 0)
        except ValueError:
            since = 0
        now = now_ms()
        since = max(since, now - 3_600_000)  # never more than the last hour
        full = self._access(request).has("data")
        ok = [s for s in syms if full or s in self.payments.free_coins]
        liqs = {s: await self._real_liqs(s, since) for s in ok}
        out = build_feed(ok, since, now, self._alert_price, list(self.whales) if full else
                         [w for w in self.whales if w.get("symbol") in self.payments.free_coins],
                         lambda s, t: liqs.get(s, []))
        out["locked"] = [s for s in syms if s not in ok]
        return web.json_response(out, dumps=dumps)

    # ---------- Telegram: alerts while FlowRadar is closed ----------
    async def _tg_feed(self, syms: list[str], since: int) -> dict:
        liqs = {s: await self._real_liqs(s, since) for s in syms}
        return build_feed(syms, since, now_ms(), self._alert_price, list(self.whales), lambda s, t: liqs.get(s, []))

    async def _tg_note(self) -> tuple[dict, list[str]]:
        """The daily summary: BTC and ETH over the last 24 hours, then the same note as on the Today page."""
        prices = []
        for sym in ("BTCUSDT", "ETHUSDT"):
            try:
                k = await self.feed.klines(sym, "1h", limit=25)
                ch = (k[-1][4] / k[0][4] - 1) * 100
                prices.append(f"{sym.removesuffix('USDT')} is {note_price(k[-1][4])}, {'up' if ch >= 0 else 'down'} {abs(ch):.2f}% in 24 hours.")
            except Exception:
                pass  # left out, never guessed
        return await self._note_data(), prices

    async def telegram_api(self, request: web.Request) -> web.Response:
        user = await self._user(request)
        if request.method == "GET":
            return web.json_response(self.tg.view(user), headers={"Cache-Control": "no-store"})
        if not self.tg.ready:
            return web.json_response({"error": "Telegram is not set up on this server yet."}, status=503)
        if not user:  # 403, not 401: a 401 would sign the owner out in the browser
            return web.json_response({"error": "Sign in first, so your alerts have an account to live on.", "signin": True}, status=403)
        action = request.match_info["action"]
        if action not in ("link", "rules", "summary", "test", "unlink"):
            return web.json_response({"error": "Unknown action."}, status=404)
        return web.json_response(await self.tg.act(user, action, await _json(request)))

    async def visits_api(self, request: web.Request) -> web.Response:
        """Owner only: visitors, new accounts, trials and payments for each of the last 30 days (UTC)."""
        if not self._is_owner(request):
            return web.json_response({"error": "Owner login needed."}, status=403)
        first = (int(time.time()) // 86400 - 29) * 86400
        rows = {time.strftime("%Y-%m-%d", time.gmtime(first + i * 86400)): {"visitors": None, "signups": 0, "trials": 0, "payments": 0} for i in range(30)}
        for day, n in self.visits.days.items():
            if day in rows:
                rows[day]["visitors"] = n
        tg = None
        if self.users.enabled:
            for col, sql in (("signups", "SELECT created FROM users WHERE verified = 1 AND created >= ?"),
                             ("trials", "SELECT created FROM user_licenses WHERE plan = 'trial' AND created >= ?")):
                for (t,) in await self.users._q(sql, (first,), True):
                    rows.get(time.strftime("%Y-%m-%d", time.gmtime(int(t))), {col: 0})[col] += 1
            tg = len(self.tg.links) if self.tg.ready else None
        for p in self.payments.paid_log:
            d = rows.get(time.strftime("%Y-%m-%d", time.gmtime(int(p.get("time") or 0) / 1000)))
            if d:
                d["payments"] += 1
        return web.json_response({"days": [{"day": k, **v} for k, v in reversed(rows.items())], "telegram": tg})

    # ---------- subscriptions ----------
    def _is_owner(self, request: web.Request) -> bool:
        return self.auth.required and self.auth.check(_token(request) or request.query.get("token"))

    def _access(self, request: web.Request) -> Access:
        lic = request.headers.get("X-FR-License") or request.query.get("lic")
        return self.payments.access(lic, owner=self._is_owner(request))

    def _locked(self, feature: str) -> web.Response:
        return web.json_response({"error": "This is part of the paid plans.", "locked": True, "feature": feature}, status=402)

    async def billing_api(self, request: web.Request) -> web.Response:
        if not self._is_owner(request):  # every page asks this once; pages themselves can come from Cloudflare's copy
            self.visits.add(client_ip(request), request.headers.get("User-Agent", ""))
        user = await self._user(request)
        trial = self.payments.trial_available(client_ip(request), request.headers.get("X-FR-License"), accounts=self.users.enabled)
        if user and user["trial_used"]:
            trial = False
        return web.json_response({**self.payments.public_state(), "access": self._access(request).view(), "trial_available": trial,
                                  "accounts": self.users.enabled, "user": Users.public(user) if user else None,
                                  "upi": self.upi.public_view()})

    async def billing_trial(self, request: web.Request) -> web.Response:
        ip = client_ip(request)
        user = await self._user(request)
        if self.users.enabled:  # with accounts on: one trial per confirmed email
            if not user:
                return web.json_response({"ok": False, "signin": True, "error": "Create a free account or sign in to start your free trial."}, status=401)
            if user["trial_used"]:
                return web.json_response({"ok": False, "error": "This account has already used its free trial. Choose a plan to continue."}, status=400)
        try:
            lic, d = self.payments.start_trial(ip, request.headers.get("X-FR-License"), accounts=self.users.enabled)
        except ValueError as e:
            return web.json_response({"ok": False, "error": str(e)}, status=400)
        if user:
            await self.users.mark_trial(user)
            await self.users.save_license(user, lic, d)
        return web.json_response({"ok": True, "license": lic, "until": d["exp"] * 1000})

    async def billing_invoice(self, request: web.Request) -> web.Response:
        b = await _json(request)
        user = await self._user(request)
        try:
            inv = self.payments.create_invoice(str(b.get("plan", "")), str(b.get("network", "")), request.headers.get("X-FR-License"),
                                               user_id=user["id"] if user else "")
        except ValueError as e:
            return web.json_response({"ok": False, "error": str(e)}, status=400)
        return web.json_response({"ok": True, **inv})

    async def billing_check(self, request: web.Request) -> web.Response:
        b = await _json(request)
        try:
            res = await self.payments.check_invoice(str(b.get("invoice", "")))
        except ValueError as e:
            return web.json_response({"ok": False, "error": str(e)}, status=400)
        except Exception as e:  # blockchain API trouble - the customer just tries again
            log.warning("payment check failed: %s", e)
            return web.json_response({"ok": False, "paid": False, "retry": True, "error": f"Could not reach the blockchain right now ({e}). Trying again…"})
        uid = res.pop("user", "")
        if res.get("paid") and uid and self.users.enabled:  # paid while signed in: the plan goes on the account
            try:
                user = await self.users.get(uid)
                ld = self.payments.signer.verify(res["license"], "lic")
                if user and ld:
                    await self.users.save_license(user, res["license"], ld, self.payments.access(user["license"]).exp)
                    res["saved_to_account"] = True
                    self.payments.note_payment_user(res.get("tx", ""), user["email"])
            except Exception as e:  # never lose a payment over this: the key is still returned to the browser
                log.error("could not save paid license to account %s: %s", uid[:6], e)
        return web.json_response({"ok": True, **res})

    # ---------- UPI with owner approval ----------
    async def upi_request(self, request: web.Request) -> web.Response:
        """The buyer paid by UPI and sends the 12-digit UTR from the receipt: a pending request for the owner."""
        b = await _json(request)
        user = await self._user(request)
        if self.users.enabled and not user:
            return web.json_response({"ok": False, "signin": True, "error": "Sign in first, so the plan lands on your account."}, status=401)
        try:
            r = self.upi.create(str(b.get("plan", "")), b.get("utr", ""), client_ip(request), request.headers.get("X-FR-License"),
                                user_id=user["id"] if user else "", email=user["email"] if user else "")
        except UpiError as e:
            return web.json_response({"ok": False, "error": str(e)}, status=400)
        self.alerter.owner_note(f"💸 UPI payment to check: {r['plan_name']} Rs {r['amount']}, UTR ending {r['utr_end']}. "
                                f"Approve it on the owner page (Business).")
        return web.json_response({"ok": True, **r})

    async def upi_status(self, request: web.Request) -> web.Response:
        b = await _json(request)
        try:
            return web.json_response({"ok": True, **self.upi.status(str(b.get("claim", "")))})
        except UpiError as e:
            return web.json_response({"ok": False, "error": str(e)}, status=404)

    async def upi_admin(self, request: web.Request) -> web.Response:
        """Owner only. GET: settings + payments to check. POST action settings | approve | reject."""
        if not self._is_owner(request):
            return web.json_response({"error": "Owner login needed."}, status=403)
        if request.method == "POST":
            b = await _json(request)
            action = str(b.get("action", ""))
            try:
                if action == "settings":
                    self.upi.update_settings(b)
                elif action in ("approve", "reject"):
                    r = self.upi.find(str(b.get("id", "")))
                    user = None
                    if r and r.get("user") and self.users.enabled:
                        try:
                            user = await self.users.get(r["user"])
                        except Exception as e:  # database asleep: approve anyway, the key shows on the buyer's screen
                            log.warning("account lookup for UPI payment failed: %s", e)
                    ext = self.payments.access(user.get("license")).exp if user else 0
                    r = self.upi.decide(str(b.get("id", "")), action == "approve", str(b.get("reason", "")), extend_from=ext)
                    if action == "approve" and user:  # the buyer was signed in: the plan goes on the account too
                        try:
                            await self.users.save_license(user, self.upi.license_of(r), r["lic"], ext)
                        except Exception as e:  # the buyer still gets the key on their status screen
                            log.error("could not save UPI license to account %s: %s", user["id"][:6], e)
                else:
                    return web.json_response({"ok": False, "error": "Unknown action."}, status=400)
            except UpiError as e:
                return web.json_response({"ok": False, "error": str(e)}, status=400)
        return web.json_response({"ok": True, "settings": self.upi.settings_view(), "requests": self.upi.owner_list()})

    # ---------- customer accounts ----------
    async def _user(self, request: web.Request) -> dict | None:
        if not self.users.enabled:
            return None
        try:
            return await self.users.user_for(request.headers.get("X-FR-User"))
        except Exception as e:  # database asleep or down: act as signed out, never break the page
            log.warning("account lookup failed: %s", e)
            return None

    async def _signed_in(self, request: web.Request, token: str, user: dict) -> web.Response:
        # a key already in this browser (bought before accounts existed) is linked automatically
        lic = request.headers.get("X-FR-License")
        ld = self.payments.signer.verify(lic, "lic")
        if ld:
            try:
                await self.users.save_license(user, lic, ld, self.payments.access(user.get("license")).exp)
            except UserError:
                pass  # linked to another account: leave it alone
        user = await self.users.get(user["id"]) or user
        best = user.get("license") or ""
        return web.json_response({"ok": True, "token": token, "user": Users.public(user), "license": best,
                                  "access": self.payments.access(best).view()})

    async def user_api(self, request: web.Request) -> web.Response:
        action = request.match_info.get("action", "me")
        if not self.users.enabled:
            return web.json_response({"ok": False, "error": "Accounts are not switched on yet."}, status=503)
        b = await _json(request) if request.method == "POST" else {}
        ip = client_ip(request)
        email, pw, code = str(b.get("email", "")), str(b.get("password", "")), str(b.get("code", ""))
        try:
            if action == "signup":
                await self.users.sign_up(email, pw, ip)
                return web.json_response({"ok": True, "next": "code"})
            if action == "verify":
                return await self._signed_in(request, *await self.users.verify(email, code, ip))
            if action == "signin":
                r = await self.users.sign_in(email, pw, ip)
                return web.json_response({"ok": True, "next": "code"}) if r is None else await self._signed_in(request, *r)
            if action == "forgot":
                await self.users.forgot(email, ip)
                return web.json_response({"ok": True, "next": "code"})
            if action == "reset":
                return await self._signed_in(request, *await self.users.reset(email, code, pw, ip))
            token = request.headers.get("X-FR-User", "")
            user = await self.users.user_for(token)
            if not user:
                return web.json_response({"ok": False, "error": "Please sign in."}, status=401)
            if action == "me":
                lic = user.get("license") or ""
                return web.json_response({"ok": True, "user": Users.public(user), "license": lic, "access": self.payments.access(lic).view()})
            if action == "signout":
                await self.users.sign_out(token, everywhere=bool(b.get("everywhere")))
                return web.json_response({"ok": True})
            if action == "password":
                await self.users.change_password(user, str(b.get("old", "")), str(b.get("new", "")), token)
                return web.json_response({"ok": True})
            if action == "link":
                return await self._signed_in(request, token, user)
            if action == "delete":  # Google Play asks for this: delete the account from inside the app
                await self.users.delete_account(user, pw)
                if self.lab:
                    await asyncio.to_thread(self.lab.book.forget, user["id"])
                await self.tg.disconnect(user["id"])
                self.payments.forget_email(user["email"])
                self.upi.forget_email(user["email"])
                return web.json_response({"ok": True})
            return web.json_response({"ok": False, "error": "Unknown action."}, status=404)
        except UserError as e:
            return web.json_response({"ok": False, "error": str(e)}, status=400)
        except Exception as e:
            log.exception("account %s failed: %s", action, e)
            return web.json_response({"ok": False, "error": "Something went wrong. Try again in a minute."}, status=500)

    # ---------- live signals ----------
    async def signals_api(self, request: web.Request) -> web.Response:
        if not self.signals:
            return web.json_response({"error": "Spot market is off on this server."}, status=503)
        return web.json_response(self.signals.view(), dumps=dumps)

    async def signals_record_api(self, request: web.Request) -> web.Response:
        """Public: every signal since the record began, with its result after costs. Never edited or deleted."""
        rec = getattr(self, "record", None)
        if rec is None:
            return web.json_response({"error": "The signal record is not running on this server."}, status=503)
        try:
            limit = max(1, min(5000, int(request.query.get("limit", "200"))))
        except ValueError:
            limit = 200
        db = getattr(self, "record_db", None)
        return web.json_response(rec.view(limit, permanent=bool(db and db.view()["permanent"])), dumps=dumps)

    async def signals_test_rules_api(self, request: web.Request) -> web.Response:
        """Public: the 3 test rules (paper only), their public record and the pretend-money bot."""
        tr = getattr(self, "testrules", None)
        if not tr:
            return web.json_response({"off": True, "rules": [], "rows": []}, dumps=dumps)
        return web.json_response(tr.view(), dumps=dumps)

    async def signals_movers_api(self, request: web.Request) -> web.Response:
        if not self.signals:
            return web.json_response({"error": "Spot market is off on this server."}, status=503)
        return web.json_response(self.signals.movers(), dumps=dumps)

    async def zoneflow_api(self, request: web.Request) -> web.Response:
        """Live trading inside price zones: ?z=low-high,low-high (at most 16). Free coins for everyone, every coin with a plan."""
        sym = request.match_info["symbol"].upper()
        if not sym.endswith("USDT"):
            sym += "USDT"
        if sym not in self.payments.free_coins and not self._access(request).has("data"):
            return self._locked("data")
        raw = request.query.get("z", "")
        cache = self.__dict__.setdefault("_zone_cache", {})
        hit = cache.get((sym, raw))
        if hit is None or time.time() - hit[0] > 0.9:  # everybody looking at the same chart shares one answer
            try:
                zones = zoneflow.parse_zones(raw)
            except ValueError as e:
                return web.json_response({"error": str(e)}, status=400)
            d = zoneflow.build(self.collectors, sym, zones)
            if d is None:
                return web.json_response({"error": "This coin has no live trades on this server right now."}, status=404)
            for k in [k for k, v in cache.items() if time.time() - v[0] > 10]:
                del cache[k]
            hit = cache[(sym, raw)] = (time.time(), d)
        d = hit[1]
        if self._access(request).has("positions"):  # longs and shorts are big-trader data: Pro and the free trial
            pos = self.positions.data.get(sym) if self.positions else None
            d = zoneflow.add_positions(d, self.collectors, pos.oi if pos else None)
        else:
            d = {**d, "positions": "locked"}
        return web.json_response(d, dumps=dumps, headers={"Cache-Control": "no-store"})

    async def footprint_api(self, request: web.Request) -> web.Response:
        """Buys and sells at each price inside one zone: ?lo=&hi=&w=1m|5m|1h. Same access as live zones."""
        sym = request.match_info["symbol"].upper()
        if not sym.endswith("USDT"):
            sym += "USDT"
        if sym not in self.payments.free_coins and not self._access(request).has("data"):
            return self._locked("data")
        try:
            lo, hi = zoneflow.parse_zones(f"{request.query.get('lo', '')}-{request.query.get('hi', '')}")[0]
        except ValueError as e:
            return web.json_response({"error": str(e)}, status=400)
        w = request.query.get("w", "5m")
        d = zoneflow.footprint(self.collectors, sym, lo, hi, w if w in zoneflow.WINDOWS else "5m")
        if d is None:
            return web.json_response({"error": "This coin has no live trades on this server right now."}, status=404)
        return web.json_response(d, dumps=dumps, headers={"Cache-Control": "no-store"})

    TRUTH_FREE = 3  # checks a day without a plan

    async def truth_api(self, request: web.Request) -> web.Response:
        """Truth Check: {"text": pasted tip} reads it; {"tip": {...}, "posted": ms?} checks it. The text is not stored."""
        b = await _json(request)
        full = self._access(request).has("data")
        user = await self._user(request)
        who = user["id"] if user else hashlib.sha256(f"{client_ip(request)}|{request.headers.get('User-Agent', '')}".encode()).hexdigest()[:16]
        day = int(time.time() // 86400)
        used = self.__dict__.setdefault("_truth_used", {})
        for k in [k for k in used if k[0] != day]:
            del used[k]
        left = None if full else max(0, self.TRUTH_FREE - used.get((day, who), 0))
        if "tip" not in b:
            bases = [c["base"] for c in self.btc.coin_list()] if self.btc else []
            tip = truth.parse_tip(str(b.get("text") or ""), bases)
            return web.json_response({"tip": tip, "missing": truth.missing(tip), "left": left}, dumps=dumps)
        if left == 0:
            return web.json_response({"error": f"You used your {self.TRUTH_FREE} free checks for today. New ones come tomorrow, or get unlimited checks.",
                                      "locked": True, "feature": "data"}, status=402)
        now = now_ms()
        try:
            tip = truth.clean_tip(b["tip"] if isinstance(b["tip"], dict) else {})
            need = truth.missing(tip)
            if need:
                return web.json_response({"tip": tip, "missing": need, "left": left}, dumps=dumps)
            posted = int(b.get("posted") or 0)
            if posted and not now - 366 * 86_400_000 < posted < now - 60_000:
                raise ValueError("The posting time must be in the past, and not older than one year.")
        except (ValueError, TypeError) as e:
            return web.json_response({"error": str(e) if isinstance(e, ValueError) else "Check the numbers."}, status=400)
        sym = tip["symbol"]
        if self.btc and not self.btc.valid(sym):
            return web.json_response({"error": f"{sym.removesuffix('USDT')} was not found. Truth Check works for crypto coins on Binance, not yet for forex or gold."}, status=404)
        slots = self.__dict__.setdefault("_truth_slots", asyncio.Semaphore(2))
        try:
            async with slots:
                out = await self._truth(tip, posted, now)
        except ValueError as e:
            return web.json_response({"error": str(e)}, status=400)
        except Exception as e:
            log.warning("truth check %s: %s", sym, e)
            return web.json_response({"error": "The price history is not reachable right now. Try again in a minute."}, status=503)
        if left is not None:
            used[(day, who)] = used.get((day, who), 0) + 1
            left -= 1
        if full or sym in self.payments.free_coins:
            seen = [w for w in self.whales if w.get("symbol") == sym and now - int(w.get("time") or 0) <= 3_600_000]
            out["whales"] = {"buy": round(sum(float(w["usd"]) for w in seen if w["side"] == "BUY")), "sell": round(sum(float(w["usd"]) for w in seen if w["side"] == "SELL")),
                             "trades": len(seen), "minutes": min(60, max(1, int((now / 1000 - self.started) / 60)))}
        return web.json_response({**out, "missing": [], "left": left}, dumps=dumps)

    async def _truth_rows(self, sym: str, tf: str) -> list[list[float]]:
        """The newest 2,000 closed candles, kept for half an hour (at most 10 coins and sizes)."""
        cache = self.__dict__.setdefault("_truth_cache", {})
        hit = cache.get((sym, tf))
        if hit and time.time() - hit[0] < 1800:
            return hit[1]
        rows = await self.feed.klines(sym, tf, start_ms=now_ms() - 2000 * STEP_MS[tf])
        rows = [r[:5] for r in rows if r[0] + STEP_MS[tf] <= now_ms()][-2000:]
        cache.pop((sym, tf), None)
        cache[(sym, tf)] = (time.time(), rows)
        while len(cache) > 10:
            cache.pop(next(iter(cache)))
        return rows

    async def _truth(self, tip: dict, posted: int, now: int) -> dict:
        sym, up = tip["symbol"], tip["side"] == "long"
        after: list[list[float]] = []
        ptf = ""
        if posted:
            age = (now - posted) / 86_400_000
            ptf = "1m" if age <= 1.3 else "5m" if age <= 7 else "15m" if age <= 25 else "1h" if age <= 100 else "4h"
            after = [r[:5] for r in await self.feed.klines(sym, ptf, start_ms=posted) if r[0] >= posted and r[0] + STEP_MS[ptf] <= now]
            if not after:
                raise ValueError("This tip is too new to judge as an old tip. Leave the time empty.")
        hours = await self._truth_rows(sym, "1h")
        if len(hours) < 300:
            raise ValueError("This coin is too new: there is not enough price history to check it.")
        price = self._alert_price(sym)["price"] or hours[-1][4]
        guessed = tip["entry"] is None
        if guessed:  # no price in the tip: the price at that moment
            tip["entry"] = after[0][1] if after else price
        entry = tip["entry"]
        truth.fits(tip, entry)
        tp, sl = abs(tip["targets"][0] / entry - 1), abs(tip["stop"] / entry - 1)
        tf = truth.pick_tf(truth.median_range(hours), tp, sl)
        rows = hours if tf == "1h" else await self._truth_rows(sym, tf)
        if len(rows) < 300:
            rows, tf = hours, "1h"
        lk = await asyncio.to_thread(truth.luck, rows, up, tp, sl)
        if posted:
            lk["similar"] = None  # "moments like now" says nothing about an old tip
        liq = truth.liquidation(entry, up, tip["leverage"])
        first = liq is not None and (liq >= tip["stop"] if up else liq <= tip["stop"])
        return {"tip": tip, "guessed": guessed, "price": price, "tp": round(tp, 5), "sl": round(sl, 5), "luck": {**lk, "tf": tf},
                "leverage": None if liq is None else {"price": liq, "away": round(abs(liq / entry - 1), 5), "before_stop": first},
                "past": {**truth.past(after, tip, liq), "tf": ptf} if posted else None, "whales": None, "headline": truth.headline(tip, lk, first)}

    async def practice_api(self, request: web.Request) -> web.Response:
        """One round of "up or down next?": a random spot in a coin's real price history. Free coins without a plan."""
        from .learn import practice_round
        if self.feed is None:
            return web.json_response({"error": "Practice is not available right now."}, status=503)
        coins = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "BNBUSDT", "DOGEUSDT", "ADAUSDT", "LINKUSDT"]
        if not self._access(request).has("learn"):
            coins = [c for c in coins if c in self.payments.free_coins] or ["BTCUSDT"]
        cache = self.__dict__.setdefault("_practice_cache", {})
        rng = random.Random()
        for _ in range(3):
            sym, tf = rng.choice(coins), rng.choice(("1h", "4h", "1d"))
            hit = cache.get((sym, tf))
            if hit is None or time.time() - hit[0] > 6 * 3600:
                try:
                    rows = await self.feed.klines(sym, tf, limit=1000)
                except Exception:
                    if hit is None:
                        continue
                    rows = hit[1]
                now = int(time.time() * 1000)
                hit = (time.time(), [r[:5] for r in rows if r[0] + STEP_MS[tf] <= now])
                cache.pop((sym, tf), None)
                cache[(sym, tf)] = hit
                while len(cache) > 8:  # small server: a few histories are plenty of rounds
                    cache.pop(next(iter(cache)))
            r = practice_round(hit[1], rng)
            if r:
                return web.json_response({**r, "symbol": sym, "tf": tf}, dumps=dumps, headers={"Cache-Control": "no-store"})
        return web.json_response({"error": "Price history is not reachable right now. Try again in a minute."}, status=503)

    async def _learn_data(self, sym: str, tf: str) -> dict:
        """Patterns, levels, zones and order blocks of one coin and time frame, shared by every page that draws them."""
        from .learn import analyze
        step = STEP_MS[tf]
        now_ms = int(time.time() * 1000)
        cache = self.__dict__.setdefault("_learn_cache", {})
        hit = cache.get((sym, tf))
        if hit is None or now_ms - hit[0] > min(60_000, step // 4) or (hit[1]["candles"] and now_ms - hit[1]["candles"][-1][0] >= 2 * step):
            try:
                closed = await self.feed.klines(sym, tf, limit=1000)
            except Exception as e:
                if hit is None:
                    raise LookupError(f"Price history is not reachable right now ({str(e)[:80]}).") from None
                closed = None
            if closed is not None:
                closed = [r for r in closed if r[0] + step <= now_ms]  # finished candles only
                if not closed:
                    raise LookupError("No price history for this coin.")
                hit = (now_ms, analyze(closed))
                cache[(sym, tf)] = hit
                while len(cache) > 40:  # a few coins and time frames are enough to keep
                    cache.pop(next(iter(cache)))
        return hit[1]

    async def zones_api(self, request: web.Request) -> web.Response:
        """Only the zones of a chart (?tf=5m..1d), to draw on any chart. The same plan rule as Chart school."""
        sym = request.match_info["symbol"].upper()
        if not sym.endswith("USDT"):
            sym += "USDT"
        tf = {"1m": "5m", "3m": "5m", "30m": "1h"}.get(str(request.query.get("tf")), str(request.query.get("tf") or "1h"))
        if tf not in ("5m", "15m", "1h", "4h", "1d") or self.feed is None:
            return web.json_response({"error": "Unknown time frame."}, status=400)
        full = self._access(request).has("learn")
        if not full and sym not in self.payments.free_coins:
            return self._locked("learn")
        try:
            d = await self._learn_data(sym, tf)
        except LookupError as e:
            return web.json_response({"error": str(e)}, status=503)
        out = {k: d.get(k, []) if full or k in ("support", "resistance") else [] for k in ("support", "resistance", "zones", "gaps", "blocks")}
        if full and request.query.get("structure") == "1":
            out["candles"] = [row[:5] for row in d["candles"][-160:]]
        return web.json_response({**out, "atr": d.get("atr", 0), "price": d["candles"][-1][4], "tf": tf, "symbol": sym, "limited": not full}, dumps=dumps)

    async def learn_api(self, request: web.Request) -> web.Response:
        """Chart school: live candles with patterns, levels, zones, gaps and the liquidity estimate for one coin."""
        from .learn import PATTERNS, STRUCT_INFO
        sym = request.match_info["symbol"].upper()
        if not sym.endswith("USDT"):
            sym += "USDT"
        tf = str(request.query.get("tf") or "1h")
        if tf not in ("5m", "15m", "1h", "4h", "1d") or self.feed is None:
            return web.json_response({"error": "Unknown time frame."}, status=400)
        full = self._access(request).has("learn")  # trial, Lite and Pro: everything; free: candle patterns and support / resistance
        if not full and sym not in self.payments.free_coins:
            return self._locked("learn")
        try:
            d, now_ms = dict(await self._learn_data(sym, tf)), int(time.time() * 1000)
        except LookupError as e:
            return web.json_response({"error": str(e)}, status=404 if "No price" in str(e) else 503)
        step = STEP_MS[tf]
        # the candle that is still forming, from the live trade feed (or the last price)
        col = self.collectors.get("spot")
        f = col.flows.get(sym) if col else None
        start = now_ms // step * step
        last = d["candles"][-1] if d["candles"] else None
        live = None
        if f is not None and f.last_price > 0:
            mine = [x for x in f.candles(step // 1000, limit=2) if x[0] * 1000 == start]
            if mine:
                x = mine[-1]
                live = [start, x[1], x[2], x[3], x[4], 0.0, float(x[5])]
            else:
                live = [start, f.last_price, f.last_price, f.last_price, f.last_price, 0.0, 0.0]
            if last is not None and live is not None and last[0] < start and not mine:
                live[1] = last[4]  # opens where the last candle closed
                live[2], live[3] = max(live[1], f.last_price), min(live[1], f.last_price)
        try:  # Binance's own forming candle is exact for every time frame (the live feed only remembers the last hour)
            for k in await self.klines.get("spot", sym, tf, 2):
                if (k[0] if k[0] > 1e12 else k[0] * 1000) == start:
                    live = [start, k[1], k[2], k[3], k[4], 0.0, float(k[6])]  # in dollars, like the finished candles
                    if f is not None and f.last_price > 0:  # newer than Binance's few-seconds cache
                        live[4] = f.last_price
                        live[2], live[3] = max(live[2], f.last_price), min(live[3], f.last_price)
        except Exception:
            pass  # Binance busy or not reachable: keep the candle built from the live feed
        d["live"] = live if (last is None or start > last[0]) else None
        if not full:
            d.update(zones=[], gaps=[], blocks=[], liquidity={"bands": [], "top": []}, ind=None, limited=True)
        d.update(symbol=sym, tf=tf, info={"patterns": {k: {"name": v[0], "side": v[1], "meaning": v[2]} for k, v in PATTERNS.items()},
                                          "structs": {k: {"name": v[0], "meaning": v[1]} for k, v in STRUCT_INFO.items()}})
        return web.json_response(d, dumps=dumps, headers={"Cache-Control": "no-store"})

    async def signals_coin_api(self, request: web.Request) -> web.Response:
        sym = request.match_info["symbol"].upper()
        d = self.signals.coin(sym) if self.signals else None
        if d is None:
            return web.json_response({"error": "No signal data for this coin yet."}, status=404)
        return web.json_response(d, dumps=dumps)

    async def meme_api(self, request: web.Request) -> web.Response:
        return await self.memes.handle(request)

    async def strategy_lab_api(self, request: web.Request) -> web.Response:
        lab = self.lab
        if not lab:
            return web.json_response({"error": "Strategy tests are unavailable."}, status=503)
        user = await self._user(request)
        uid = user["id"] if user else ""
        access = self._access(request)
        allowed = access.has("signals")
        if request.method == "POST":
            if not uid:
                return web.json_response({"error": "Sign in to manage paper bots."}, status=403)
            body = await _json(request)
            key, enabled = body.get("id"), body.get("enabled")
            if not isinstance(key, str) or not isinstance(enabled, bool):
                return web.json_response({"error": "Choose a strategy and action."}, status=400)
            if enabled and not allowed:
                return self._locked("signals")
            async with lab.lock:
                now = now_ms()
                row = lab.board.get(key)
                if enabled and (not row or row["excluded"] or lab_signal(row, now) == "STALE"
                                or not lab.prices(now).get(row["symbol"])):
                    return web.json_response({"error": "Waiting for an eligible model and fresh spot price."}, status=409)
                await asyncio.to_thread(lab.book.toggle, uid, key, enabled, access.exp, now)
            await lab.step()
            return web.json_response({"ok": True})
        data = await lab.view(uid, allowed, request.query.get("id", ""))
        return web.json_response(data, dumps=dumps, headers={"Cache-Control": "private, no-store"})

    # ---------- strategies on any coin ----------
    def _strat_symbol(self, request: web.Request) -> str | None:
        sym = str(request.query.get("symbol") or "BTCUSDT").upper()
        if not sym.endswith("USDT"):
            sym += "USDT"
        return sym if self.btc and self.btc.valid(sym) else None

    async def btc_api(self, request: web.Request) -> web.Response:
        if not self.btc:
            return web.json_response({"error": "Spot market is off on this server."}, status=503)
        sym = self._strat_symbol(request)
        if sym is None:
            return web.json_response({"error": "Unknown coin."}, status=404)
        self.btc.start_loading(sym)  # first look: downloads the coin's history in the background
        return web.json_response(self.btc.view(sym), dumps=dumps)

    async def btc_detail_api(self, request: web.Request) -> web.Response:
        k = request.match_info["key"]
        sym = self._strat_symbol(request)
        if not self.btc or k not in self.btc.strats or sym is None:
            return web.json_response({"error": "Unknown strategy or coin."}, status=404)
        self.btc.start_loading(sym)
        return web.json_response(self.btc.detail(sym, k), dumps=dumps)

    async def strats_board_api(self, request: web.Request) -> web.Response:
        if not self.btc:
            return web.json_response({"error": "Spot market is off on this server."}, status=503)
        return web.json_response(self.btc.board(), dumps=dumps)

    async def strats_coins_api(self, request: web.Request) -> web.Response:
        return web.json_response({"coins": self.btc.coin_list() if self.btc else []}, dumps=dumps)

    async def strats_test_api(self, request: web.Request) -> web.Response:
        """A visitor's own buy rule tested on a coin's real history. Free coins without a plan. Nothing is saved here."""
        b = await _json(request)
        if not self.btc:
            return web.json_response({"error": "Spot market is off on this server."}, status=503)
        sym = str(b.get("symbol") or "").upper().strip()
        if sym and not sym.endswith("USDT"):
            sym += "USDT"
        if not self.btc.valid(sym):
            return web.json_response({"error": "This coin was not found. Try BTC, ETH or SOL."}, status=404)
        if sym not in self.payments.free_coins and not self._access(request).has("data"):
            return self._locked("data")
        try:
            rule = clean_rule(b)
        except ValueError as e:
            return web.json_response({"error": str(e)}, status=400)
        rows = await self.btc.candles_for(sym, rule["tf"])
        if rows is None:
            err = self.btc.coins[sym].error
            return web.json_response({"error": err}, status=503) if err else web.json_response({"loading": True, "symbol": sym})
        slots = self.__dict__.setdefault("_test_slots", asyncio.Semaphore(1))  # one at a time: the live data comes first
        async with slots:
            try:
                out = await asyncio.to_thread(rule_report, rows, rule)
            except ValueError as e:
                return web.json_response({"error": str(e)}, status=400)
        return web.json_response({"symbol": sym, **out}, dumps=dumps)

    async def btc_params_api(self, request: web.Request) -> web.Response:
        """Owner only: change a strategy's settings for every coin ({"params": {...}}) or reset them ({"reset": true})."""
        if not self._is_owner(request):
            return web.json_response({"error": "Owner login needed."}, status=403)
        k = request.match_info["key"]
        if not self.btc or k not in self.btc.strats:
            return web.json_response({"error": "Unknown strategy."}, status=404)
        b = await _json(request)
        try:
            p = self.btc.set_params(k, None if b.get("reset") else dict(b.get("params") or {}))
        except ValueError as e:
            return web.json_response({"error": str(e)}, status=400)
        return web.json_response({"ok": True, "params": p})

    # ---------- MT5 strategy bots ----------
    async def mt5_desk_api(self, request: web.Request) -> web.Response:
        """Bots and their paper results for everyone; the account, positions and log for the owner only."""
        return web.json_response(self.mt5desk.view(owner=self._is_owner(request)), dumps=dumps)

    async def mt5_stop_api(self, request: web.Request) -> web.Response:
        if not self._is_owner(request):
            return web.json_response({"error": "Owner login needed."}, status=403)
        res = await self.mt5desk.stop_all(request.remote or "owner")
        log.warning("MT5 bots stopped by the owner (%s)", request.remote)
        return web.json_response({"ok": bool(res.get("ok")), "closed": res.get("closed", 0), "error": res.get("error")})

    async def mt5_start_api(self, request: web.Request) -> web.Response:
        if not self._is_owner(request):
            return web.json_response({"error": "Owner login needed."}, status=403)
        self.mt5desk.start(request.remote or "owner")
        return web.json_response({"ok": True})

    async def billing_issue(self, request: web.Request) -> web.Response:
        """Owner only: give someone a license (paid by UPI / bank / gift)."""
        if not self._is_owner(request):
            return web.json_response({"error": "Owner login needed."}, status=403)
        b = await _json(request)
        plan = str(b.get("plan", "pro"))
        if plan not in self.payments.plans and plan != "trial":
            return web.json_response({"error": "Unknown plan."}, status=400)
        try:
            days = max(0.04, min(float(b.get("days", 30)), 3660))
        except (TypeError, ValueError):
            return web.json_response({"ok": False, "error": "days must be a number"}, status=400)
        lic, d = self.payments.issue(plan, days, note=str(b.get("note", "")))
        log.warning("license %s issued by owner: %s for %s days (%s)", d["id"], plan, days, b.get("note", ""))
        return web.json_response({"ok": True, "license": lic, "until": d["exp"] * 1000, "id": d["id"]})

    async def billing_settings(self, request: web.Request) -> web.Response:
        """Owner only: wallet addresses, Binance read-only key, prices, trial - saved on the server."""
        if not self._is_owner(request):
            return web.json_response({"error": "Owner login needed."}, status=403)
        if request.method == "POST":
            try:
                view = await self.payments.update_settings(await _json(request))
            except ValueError as e:
                return web.json_response({"ok": False, "error": str(e)}, status=400)
            log.warning("business settings changed by owner")
            return web.json_response({"ok": True, **view})
        return web.json_response({"ok": True, **self.payments.settings_view()})

    async def billing_admin(self, request: web.Request) -> web.Response:
        if not self._is_owner(request):
            return web.json_response({"error": "Owner login needed."}, status=403)
        return web.json_response({**self.payments.public_state(), "payments": self.payments.paid_log[-1000:][::-1],
                                  "payments_kept": self.payments._db is not None and bool(self.cfg.database_url),
                                  "secret_set": bool(self.cfg.license_secret),
                                  "online": sum(1 for _ in self.clients),
                                  "online_paid": sum(1 for c in list(self.clients) if c.access.tier in ("lite", "pro")),
                                  "online_trial": sum(1 for c in list(self.clients) if c.access.tier == "trial")})

    # ---------- accounts added from the website (Binance DEMO keys only) ----------
    def _account(self, request: web.Request) -> tuple[str, dict] | None:
        return self.accounts.lookup(request.headers.get("X-FR-Account")) if self.cfg.allow_web_keys else None

    def _real_money_guard(self, request: web.Request) -> None:
        """Real money is refused unless REAL_TRADING_ENABLED=1, whoever calls (checked on the server, not in the page)."""
        acct = self._account(request)
        live = (acct is not None and acct[1].get("kind") == "live") or (acct is None and self.cfg.trading_mode == "live")
        if not live:
            return
        if not self.cfg.real_trading_enabled:
            raise web.HTTPForbidden(text='{"error": "Real-money trading is turned off on this server."}', content_type="application/json")
        if acct is None and not (self.auth.required and self.auth.check(_token(request))):
            raise web.HTTPForbidden(text='{"error": "Owner login needed."}', content_type="application/json")

    def _trader(self, request: web.Request) -> Trader:
        self._real_money_guard(request)
        acct = self._account(request)
        if not acct:
            return self.trader
        aid = acct[0]
        t = self.web_traders.get(aid)
        if t is None:
            keys = self.accounts.keys(aid)
            if not keys:
                raise web.HTTPUnauthorized(text="This connected key can't be read any more - please connect it again.")
            t = self.web_traders[aid] = (self._live_trader(aid, *keys) if acct[1].get("kind") == "live"
                                         else self._demo_trader(aid, *keys))
        return t

    def _live_trader(self, aid: str, key: str, secret: str) -> Trader:
        """Real money: Binance's live API, with the stricter limits for website-connected keys."""
        c = self.cfg
        live_cfg = dataclasses.replace(
            c, trading_enabled=True, trading_mode="live", app_password=c.app_password or "pin-protected",
            binance_api_key=key, binance_api_secret=secret, binance_futures_api_key=key, binance_futures_api_secret=secret,
            max_order_usd=c.web_real_max_order_usd, max_orders_per_day=c.web_real_max_orders_per_day,
            max_leverage=c.web_real_max_leverage, trade_symbols=[],
            trade_log=str(Path(c.bot_data_dir).parent / "accounts" / f"live-orders-{aid[:12]}.jsonl"),
        )
        return Trader(self.session, live_cfg,
                      lambda m: self.collectors[m].symbols if m in self.collectors else {},
                      lambda m, sym: (self.collectors[m].flows[sym].last_price if m in self.collectors and sym in self.collectors[m].flows else 0.0))

    def _pin_problem(self, request: web.Request, body: dict) -> web.Response | None:
        """Real-money orders from a website-connected key need the account's PIN."""
        acct = self._account(request)
        if not acct or acct[1].get("kind") != "live":
            return None
        try:
            ok = self.accounts.check_pin(acct[0], str(body.get("pin", "")))
        except ValueError as e:
            return web.json_response({"error": str(e)}, status=429)
        return None if ok else web.json_response({"error": "Wrong PIN."}, status=403)

    def _demo_trader(self, aid: str, key: str, secret: str) -> Trader:
        return demo_trader(
            self.cfg, self.session, key, secret,
            lambda m: self.collectors[m].symbols if m in self.collectors else {},
            lambda m, sym: (self.collectors[m].flows[sym].last_price if m in self.collectors and sym in self.collectors[m].flows else 0.0),
            str(Path(self.cfg.bot_data_dir).parent / "accounts" / f"orders-{aid[:12]}.jsonl"),
            self.cfg.web_max_order_usd, self.cfg.bot_max_orders_per_day,
        )

    async def account_add(self, request: web.Request) -> web.Response:
        if not self.cfg.allow_web_keys:
            return web.json_response({"ok": False, "error": "Adding keys from the website is turned off on this server."}, status=403)
        ip = client_ip(request)
        if len(self._key_attempts) > 10_000:
            self._key_attempts.clear()
        hits = [t for t in self._key_attempts.get(ip, []) if time.time() - t < 600]
        if len(hits) >= 8:
            return web.json_response({"ok": False, "error": "Too many tries - wait 10 minutes."}, status=429)
        self._key_attempts[ip] = hits + [time.time()]
        b = await _json(request)
        key, secret = str(b.get("api_key", "")).strip(), str(b.get("api_secret", "")).strip()
        if not (16 <= len(key) <= 128 and 16 <= len(secret) <= 128) or not key.isalnum() or not secret.isalnum():
            return web.json_response({"ok": False, "error": "That doesn't look like a Binance API key and secret (letters and numbers, 64 characters)."}, status=400)
        if b.get("kind") == "live":
            return await self._add_live(request, b, key, secret)
        # test the key on Binance's DEMO servers - real-money keys fail here and are refused
        t = self._demo_trader("check", key, secret)
        works, errs = [], []
        for market, path in (("futures", "/fapi/v2/balance"), ("spot", "/api/v3/account")):
            try:
                await t.accounts[market].request("GET", path, {"omitZeroBalances": "true"} if market == "spot" else None)
                works.append(market)
            except Exception as e:
                errs.append(f"{market}: {e}")
        if not works:
            return web.json_response({"ok": False, "error": "Binance DEMO did not accept this key. Make sure it was created on "
                                      "demo.binance.com (Demo Trading API), not on the normal Binance site. Details: " + " | ".join(errs)}, status=400)
        try:
            token, aid = self.accounts.add(key, secret, str(b.get("label", "")))
        except ValueError as e:
            return web.json_response({"ok": False, "error": str(e)}, status=400)
        if self.bot:
            self.bot.add_runner(aid, key, secret)
        log.info("web account %s connected (demo: %s)", aid[:6], ", ".join(works))
        return web.json_response({"ok": True, "token": token, "account": self.accounts.public(aid), "markets": works})

    async def _add_live(self, request: web.Request, b: dict, key: str, secret: str) -> web.Response:
        def no(msg: str, status: int = 400) -> web.Response:
            return web.json_response({"ok": False, "error": msg}, status=status)

        policy = self.cfg.allow_real_keys
        if not self.cfg.real_trading_enabled:
            return no("Real-money trading is turned off on this server.", 403)
        if policy not in ("owner", "all"):
            return no("Real-money keys can't be added on this server (ALLOW_REAL_KEYS=off).", 403)
        if policy == "owner" and not (self.auth.required and self.auth.check(_token(request))):
            return no("Only the owner of this server can connect a real-money key here. Log in with the owner password first"
                      + ("" if self.auth.required else " (set APP_PASSWORD on the server)") + ".", 403)
        if b.get("accept_terms") is not True or b.get("terms_version") != TERMS_VERSION:
            return no("Please read and accept the Terms & Conditions first.")
        pin = str(b.get("pin", ""))
        if not (pin.isdigit() and 6 <= len(pin) <= 12):
            return no("Choose a PIN of 6 to 12 digits. You will type it for every real order.")
        # check the key on the REAL Binance API, and refuse keys that can withdraw money
        acc = BinanceAccount(self.session, self.cfg.spot_trade_rest_live, key, secret, "spot")
        try:
            r = await acc.request("GET", "/sapi/v1/account/apiRestrictions")
        except Exception as e:
            return no(f"Binance did not accept this key: {e}")
        if r.get("enableWithdrawals"):
            return no("This key has WITHDRAWALS enabled. For your safety FlowRadar refuses it. On Binance → API Management → "
                      "Edit restrictions, untick 'Enable Withdrawals' (or create a new key without it), then try again.")
        spot_ok, fut_ok = bool(r.get("enableSpotAndMarginTrading")), bool(r.get("enableFutures"))
        if not (spot_ok or fut_ok):
            return no("This key can only read. On Binance → API Management, tick 'Enable Spot & Margin Trading' and/or 'Enable Futures'.")
        info = {"spot": spot_ok, "futures": fut_ok, "ip_restricted": bool(r.get("ipRestrict"))}
        try:
            token, aid = self.accounts.add(key, secret, str(b.get("label", "")), kind="live", pin=pin,
                                           terms_version=TERMS_VERSION, info=info)
        except ValueError as e:
            return no(str(e))
        log.warning("REAL-MONEY web account %s connected (spot=%s futures=%s ip_restricted=%s)", aid[:6], spot_ok, fut_ok, info["ip_restricted"])
        return web.json_response({"ok": True, "token": token, "account": self.accounts.public(aid), "kind": "live"})

    async def terms_api(self, request: web.Request) -> web.Response:
        c = self.cfg
        return web.json_response({"version": TERMS_VERSION, "real_keys": c.allow_real_keys if c.real_trading_enabled else "off",
                                  "max_order_usd": c.web_real_max_order_usd, "max_orders_per_day": c.web_real_max_orders_per_day,
                                  "max_leverage": c.web_real_max_leverage, "owner_logged_in": self.auth.required and self.auth.check(_token(request))})

    async def account_me(self, request: web.Request) -> web.Response:
        acct = self._account(request)
        return web.json_response({"connected": bool(acct), "account": self.accounts.public(acct[0]) if acct else None,
                                  "allowed": self.cfg.allow_web_keys})

    async def account_remove(self, request: web.Request) -> web.Response:
        acct = self._account(request)
        if acct:
            aid = acct[0]
            if self.bot:
                await self.bot.remove_runner(aid)
            self.web_traders.pop(aid, None)
            self.accounts.remove(aid)
        return web.json_response({"ok": True})

    # ---------- AI bot (demo money only) ----------
    def _runner(self, request: web.Request) -> Runner:
        if not self.bot:
            raise web.HTTPServiceUnavailable(text="The bot is turned off on this server (BOT_ENABLED=0).")
        acct = self._account(request)
        if not acct:
            return self.bot.owner
        if acct[1].get("kind") == "live":
            raise web.HTTPConflict(text="The AI bot only trades demo money. Switch the Trade page to Demo to use it.")
        r = self.bot.runners.get(acct[0])
        if r is None:
            keys = self.accounts.keys(acct[0])
            if not keys:
                raise web.HTTPUnauthorized(text="Please connect your key again.")
            r = self.bot.add_runner(acct[0], *keys)
        return r

    async def arena_api(self, request: web.Request) -> web.Response:
        if not self.bot:
            return web.json_response({"available": False})
        v = self.bot.arena.view()
        if self.volume_trial:
            v["volume_trial"] = self.volume_trial.view()
        v["backup"] = self.backup.view()
        v["database"] = self.bot.db.view()
        if not self._access(request).has("signals"):
            # the leaderboard stays public (it shows how good the bots are); live signals are for paid plans
            v["master"] = {}
            for r in v["board"]:
                r["signals_now"] = {}
            v["signals_locked"] = True
        return web.json_response({"available": True, "market": self.bot.market, **v}, dumps=dumps)

    async def bot_status(self, request: web.Request) -> web.Response:
        if not self.bot:
            return web.json_response({"available": False})
        r = self._runner(request)
        return web.json_response({"available": True, "owner": r.rid == "owner", **r.view()}, dumps=dumps)

    async def bot_action(self, request: web.Request) -> web.Response:
        r = self._runner(request)
        bot = self.bot
        assert bot is not None
        action = request.match_info["action"]
        body = await _json(request)
        try:
            if action == "start":
                r.start()
            elif action == "stop":
                r.stop()
            elif action == "settings":
                r.update_settings(body)
            elif action == "reset":
                if r.rid != "owner":
                    raise TradeError("Only the owner of this server can reset the shared learning.")
                bot.brain.reset()
            elif action == "close":
                async with bot._lock:
                    key = str(body.get("key") or body.get("symbol", ""))
                    sym, _, mk = key.partition("@")
                    await r.close(sym.upper() + (f"@{mk.lower()}" if mk else ""), "Closed by you")
            elif action == "close-all":
                async with bot._lock:
                    for sym in list(r.open):
                        await r.close(sym, "Closed by you")
            else:
                raise web.HTTPNotFound()
        except TradeError as e:
            return web.json_response({"ok": False, "error": str(e)}, status=400)
        return web.json_response({"ok": True, "owner": r.rid == "owner", **r.view()}, dumps=dumps)

    async def trade_leverage(self, request: web.Request) -> web.Response:
        b = await _json(request)
        trader = self._trader(request)
        self._require_live_plan(request, trader)
        bad = self._pin_problem(request, b)
        if bad is not None:
            return bad
        return await self._trade(trader.set_leverage(str(b.get("symbol", "")).upper(), _num(b.get("leverage", 1), 1, 1, 125)))

    async def metals_api(self, request: web.Request) -> web.Response:
        if not self._access(request).has("forex"):
            return self._locked("forex")
        return web.json_response(self.metals_view(900), dumps=dumps)


def _token(request: web.Request) -> str | None:
    h = request.headers.get("Authorization", "")
    if h.startswith("Bearer "):
        return h[7:].strip()
    return request.query.get("token")


async def _json(request: web.Request) -> dict:
    try:
        b = await request.json()
        return b if isinstance(b, dict) else {}
    except Exception:
        return {}


# paths that work without logging in
PUBLIC_API = {"/api/login", "/api/auth", "/api/health", "/api/billing", "/api/clientlog"}


# Sites (besides this server's own address) allowed to call the API from a browser. Extra ones: ALLOWED_ORIGINS.
DEFAULT_ORIGINS = {"https://flowradar.dpdns.org", "https://flowradar-sqiv.onrender.com", "https://localhost", "capacitor://localhost"}


def _allowed_origin(request: web.Request) -> str | None:
    origin = request.headers.get("Origin", "")
    if not origin:
        return None
    proto = request.headers.get("X-Forwarded-Proto", request.scheme)
    extra = {o.strip().rstrip("/") for o in os.environ.get("ALLOWED_ORIGINS", "").split(",") if o.strip()}
    if origin == f"{proto}://{request.host}" or origin in DEFAULT_ORIGINS or origin in extra:
        return origin
    return None


def security_headers(request: web.Request, resp: web.StreamResponse) -> None:
    h = resp.headers
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=(), usb=()")
    h.setdefault("X-Frame-Options", "DENY")
    if request.headers.get("X-Forwarded-Proto", request.scheme) == "https":
        h.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")


@web.middleware
async def cors(request: web.Request, handler):  # type: ignore[no-untyped-def]
    if request.method == "OPTIONS" and request.path.startswith("/api/"):
        resp: web.StreamResponse = web.Response(status=204)
    else:
        resp = await handler(request)
    security_headers(request, resp)
    if request.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "private, no-store"  # answers can depend on who asks: never cached
        origin = _allowed_origin(request)
        if origin:  # only our own sites may read API answers from a browser (others: the browser blocks it)
            resp.headers["Access-Control-Allow-Origin"] = origin
            resp.headers["Vary"] = "Origin"
        resp.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type, X-FR-Account, X-FR-License, X-FR-User"
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, DELETE, OPTIONS"
        if isinstance(resp, web.Response) and resp.body is not None and len(resp.body) > 1024:
            resp.enable_compression()
    elif request.path.startswith("/assets/"):
        # file names contain a content hash -> safe to cache for a year
        resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif request.path.startswith(("/shots/",)) or request.path in ("/og.png", "/favicon.ico", "/favicon-32.png", "/icon.svg",
                                                                  "/icon-192.png", "/icon-512.png", "/apple-touch-icon.png"):
        resp.headers["Cache-Control"] = "public, max-age=86400" if resp.status == 200 else "no-cache"
    elif request.path.startswith(("/coins/", "/flags/")):
        # coin logos and flags: cache for a week, they almost never change
        resp.headers["Cache-Control"] = "public, max-age=604800" if resp.status == 200 else "public, max-age=3600"
    elif request.path == "/ws" or request.path.startswith("/ingest/"):
        resp.headers["Cache-Control"] = "private, no-store"
    elif "Cache-Control" not in resp.headers:
        resp.headers["Cache-Control"] = "no-cache"
    return resp


@web.middleware
async def require_login(request: web.Request, handler):  # type: ignore[no-untyped-def]
    fr: FlowRadar = request.app[FR_KEY]
    path = request.path
    if path.startswith(("/api/trade/", "/api/bot")):
        if fr._account(request) and (fr.cfg.public_view or fr.auth.check(_token(request))):
            needs = False  # the visitor's own DEMO key (added on the website) - no password needed
        else:
            needs = True  # the server owner's keys from .env: password (if one is set)
    elif fr.cfg.public_view or path.startswith("/api/user/"):
        needs = False  # public mode: anyone can view (customer sign-in has its own checks)
    else:
        needs = (path.startswith("/api/") and path not in PUBLIC_API) or path == "/ws"
    if needs and request.method != "OPTIONS" and not fr.auth.check(_token(request)):
        if path == "/api/trade/status":
            # a normal visitor without the owner login: not an error, just "trading needs a login here"
            return web.json_response({"enabled": False, "login": True})
        if path == "/api/bot" and request.method == "GET":
            return web.json_response({"available": True, "need_key": True})  # "connect your demo key first"
        return web.json_response({"error": "Please log in."}, status=401)
    # The login token travels in a header (not a cookie), so other websites can't trade for you.
    return await handler(request)


FR_KEY: "web.AppKey[FlowRadar]" = web.AppKey("flowradar")

# Public pages (home shell, topic pages, guides, pricing, about...), robots.txt and sitemap.xml: short browser cache,
# longer shared cache, so Cloudflare can serve them while the server wakes up. Nothing here depends on who asks.
PUBLIC_CACHE = "public, max-age=300, s-maxage=3600"
SITE_URL = "https://flowradar.dpdns.org"


def _h(v: object) -> str:
    return (str(v).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;"))


def _fmt_usd(v: float) -> str:
    v = float(v)
    for unit, n in (("B", 1e9), ("M", 1e6), ("K", 1e3)):
        if abs(v) >= n:
            return f"${v / n:.2f}{unit}"
    return f"${v:,.0f}"


def app_ld(state: dict) -> dict:
    """WebApplication with offers that match the live plans (the free plan at price 0)."""
    offers = [{"@type": "Offer", "name": "Free", "price": "0", "priceCurrency": "USD",
               "description": "Bitcoin and Ethereum order flow, heatmaps and whale trades, live, no account"}]
    for p in state.get("plans", []):
        offers.append({"@type": "Offer", "name": p["name"], "price": f"{float(p['price']):.2f}", "priceCurrency": "USDT",
                       "description": f"{p['about']} ({p['days']} days, no auto-renewal)"})
    return {"@context": "https://schema.org", "@type": "WebApplication", "name": "FlowRadar", "url": SITE_URL + "/",
            "applicationCategory": "FinanceApplication", "operatingSystem": "Web",
            "description": "Live crypto order flow: buy and sell pressure, whale trades, order book heatmaps and AI trading bots tested with paper money.",
            "offers": offers}


def trial_length(days: float) -> str:
    """30 days reads as "1 month" (what the pricing says), any other length as days."""
    return "1 month" if days == 30 else f"{days:g} day" + ("" if days == 1 else "s")


def plans_html(state: dict, upi: dict | None = None) -> str:
    """The plan cards on /pricing, from the live plans (the same numbers the checkout uses)."""
    names = {f["key"]: f["name"] for f in state.get("features", [])}
    cards = ['<div class="plan"><h2>Free</h2><p class="price">0</p><p>No account, no email.</p><ul>'
             '<li>Bitcoin and Ethereum live: order flow, heatmaps, whale trades</li>'
             '<li>Delayed preview of whale trades and forex prices</li><li>Bot Arena and guides</li></ul></div>']
    prices = upi.get("prices", {}) if upi and upi.get("enabled") else {}
    for p in state.get("plans", []):
        rupees = int(prices.get(p.get("key"), 0))
        local = f'<p>India · ₹{rupees:,} by UPI</p>' if rupees > 0 else ""
        feats = "".join(f"<li>{_h(names.get(k, k))}</li>" for k in p.get("features", []))
        cards.append(f'<div class="plan"><h2>{_h(p["name"])}</h2><p class="price">{float(p["price"]):.2f} USDT</p>{local}'
                     f'<p>For {int(p["days"])} days. Never renews by itself.</p><ul>{feats}</ul></div>')
    trial = state.get("trial_days")
    note = (f'<p>Try every paid feature free for {trial_length(trial)}, no payment needed. Nothing is charged when it ends.</p>'
            if trial else "")
    return f'<div class="plans">{"".join(cards)}</div>{note}'


def whales_html(preview: dict, now: float | None = None) -> str:
    """The delayed whale trades on /whales (the same free preview the app shows)."""
    items = preview.get("items") or []
    if not items:
        return ('<p><strong>No whale trades older than 15 minutes yet.</strong> They appear here once the server has been '
                'running for a little while. The live feed shows them the moment they print.</p>')
    rows = []
    for w in items:
        t = time.strftime("%H:%M:%S", time.gmtime(w["time"] / 1000))
        buy = w.get("side") == "BUY"
        rows.append(f'<tr><td>{t}</td><td>{_h(str(w["symbol"]).removesuffix("USDT"))}</td><td>{_h(w.get("market", "").title())}</td>'
                    f'<td class="{"buy" if buy else "sell"}">{"Market buy" if buy else "Market sell"}</td>'
                    f'<td>{_fmt_usd(w["usd"])}</td><td>{fmt_price(w["price"])}</td></tr>')
    stamp = time.strftime("%d %b %Y, %H:%M UTC", time.gmtime(time.time() if now is None else now))
    return ('<table><caption class="sr">Latest whale trades</caption><thead><tr><th>Time (UTC)</th><th>Coin</th><th>Market</th>'
            '<th>Side</th><th>Size</th><th>Price</th></tr></thead><tbody>' + "".join(rows) + '</tbody></table>'
            f'<p class="byline">Trades at least {preview.get("delay_min", 15)} minutes old, as of {stamp}.</p>')


def build_app(cfg: Settings = settings) -> web.Application:
    app = web.Application(middlewares=[cors, rate_limit, require_login], client_max_size=256 * 1024)
    fr = FlowRadar(cfg)
    app[FR_KEY] = fr
    app.on_startup.append(fr.startup)
    app.on_cleanup.append(fr.cleanup)
    app.router.add_get("/api/health", fr.health)
    app.router.add_get("/healthz", fr.healthz)
    app.router.add_get("/healthz/deep", fr.healthz_deep)
    app.router.add_get("/api/desk", fr.desk_api)
    app.router.add_post("/api/desk", fr.desk_api)
    app.router.add_get("/api/desk/listings", fr.listing_api)
    app.router.add_get("/api/scanner", fr.scanner)
    app.router.add_get("/api/symbol/{market}/{symbol}", fr.symbol)
    app.router.add_get("/api/heatmap/{market}/{symbol}", fr.heatmap)
    app.router.add_get("/api/whales", fr.whales_api)
    app.router.add_get("/api/derivs/{symbol}", fr.derivs_api)
    app.router.add_get("/api/trade/journal", fr.journal_api)
    app.router.add_get("/api/note", fr.note_api)
    app.router.add_get("/api/onchain", fr.onchain_api)
    app.router.add_get("/api/onchain/labels", fr.onchain_labels_api)
    app.router.add_post("/api/onchain/labels", fr.onchain_labels_api)
    app.router.add_get("/api/preview/whales", fr.whales_preview_api)
    app.router.add_get("/api/app", fr.app_info_api)
    app.router.add_get("/api/preview/forex", fr.forex_preview_api)
    app.router.add_get("/api/metals", fr.metals_api)
    app.router.add_get("/api/today", fr.today_api)
    app.router.add_get("/api/klines/{market}/{symbol}", fr.klines_api)
    app.router.add_get("/api/bigorders", fr.bigorders_api)
    app.router.add_get("/api/positions", fr.positions_api)
    app.router.add_get("/api/bigtraders", fr.bigtraders_api)
    app.router.add_get("/api/flow", fr.flow_api)
    app.router.add_get("/api/traders", fr.traders_api)
    app.router.add_get("/api/traders/moves", fr.trader_moves_api)
    app.router.add_get("/api/traders/{addr}", fr.trader_api)
    app.router.add_post("/api/login", fr.login_api)
    app.router.add_get("/api/auth", fr.auth_api)
    app.router.add_get("/api/trade/status", fr.trade_status)
    app.router.add_get("/api/trade/account", fr.trade_account)
    app.router.add_get("/api/trade/orders", fr.trade_orders)
    app.router.add_post("/api/trade/order", fr.trade_order)
    app.router.add_get("/api/trade/guard", fr.trade_guard)
    app.router.add_post("/api/trade/guard", fr.trade_guard)
    app.router.add_post("/api/trade/cancel", fr.trade_cancel)
    app.router.add_post("/api/trade/close", fr.trade_close)
    app.router.add_post("/api/trade/leverage", fr.trade_leverage)
    app.router.add_get("/api/bot", fr.bot_status)
    app.router.add_get("/api/arena", fr.arena_api)
    app.router.add_post("/api/accounts", fr.account_add)
    app.router.add_get("/api/terms", fr.terms_api)
    app.router.add_get("/api/user/me", fr.user_api)
    app.router.add_post("/api/user/{action}", fr.user_api)
    app.router.add_get("/api/billing", fr.billing_api)
    app.router.add_post("/api/billing/trial", fr.billing_trial)
    app.router.add_post("/api/billing/invoice", fr.billing_invoice)
    app.router.add_post("/api/billing/check", fr.billing_check)
    app.router.add_post("/api/billing/issue", fr.billing_issue)
    app.router.add_get("/api/billing/admin", fr.billing_admin)
    app.router.add_get("/api/billing/settings", fr.billing_settings)
    app.router.add_post("/api/billing/settings", fr.billing_settings)
    app.router.add_post("/api/billing/upi/request", fr.upi_request)
    app.router.add_post("/api/billing/upi/status", fr.upi_status)
    app.router.add_get("/api/billing/upi/admin", fr.upi_admin)
    app.router.add_post("/api/billing/upi/admin", fr.upi_admin)
    app.router.add_get("/api/accounts/me", fr.account_me)
    app.router.add_delete("/api/accounts/me", fr.account_remove)
    app.router.add_post("/api/bot/{action}", fr.bot_action)
    app.router.add_get("/ws", fr.ws_handler)
    app.router.add_post("/api/poll", fr.poll_api)
    app.router.add_post("/api/clientlog", fr.client_log)
    app.router.add_get("/ingest/mt5", fr.mt5_ingest)
    app.router.add_get("/api/mt5/desk", fr.mt5_desk_api)
    app.router.add_get("/api/btc", fr.btc_api)  # older address: same as /api/strats?symbol=BTCUSDT
    app.router.add_get("/api/btc/{key}", fr.btc_detail_api)
    app.router.add_post("/api/btc/{key}/params", fr.btc_params_api)
    app.router.add_get("/api/signals", fr.signals_api)
    app.router.add_get("/api/signals/record", fr.signals_record_api)
    app.router.add_get("/api/signals/movers", fr.signals_movers_api)
    app.router.add_get("/api/signals/test-rules", fr.signals_test_rules_api)
    app.router.add_get("/api/signals/coin/{symbol}", fr.signals_coin_api)
    app.router.add_get("/api/learn/{symbol}", fr.learn_api)
    app.router.add_get("/api/zones/{symbol}", fr.zones_api)
    app.router.add_get("/api/zoneflow/{symbol}", fr.zoneflow_api)
    app.router.add_get("/api/footprint/{symbol}", fr.footprint_api)
    app.router.add_post("/api/truth", fr.truth_api)
    app.router.add_get("/api/practice", fr.practice_api)
    app.router.add_get("/api/memes", fr.meme_api)
    app.router.add_get("/api/strategy-lab", fr.strategy_lab_api)
    app.router.add_post("/api/strategy-lab", fr.strategy_lab_api)
    app.router.add_get("/api/strats", fr.btc_api)
    app.router.add_get("/api/strats/board", fr.strats_board_api)
    app.router.add_get("/api/strats/coins", fr.strats_coins_api)
    app.router.add_get("/api/strats/{key}", fr.btc_detail_api)
    app.router.add_post("/api/strats/test", fr.strats_test_api)
    app.router.add_post("/api/strats/{key}/params", fr.btc_params_api)
    app.router.add_post("/api/mt5/stop", fr.mt5_stop_api)
    app.router.add_post("/api/mt5/start", fr.mt5_start_api)
    app.router.add_get("/api/liqmap/{symbol}", fr.liqmap_api)
    app.router.add_post("/api/alerts/inbox", fr.alert_inbox_api)
    app.router.add_post("/api/alerts/external/{address}", fr.external_alert_api)
    app.router.add_get("/api/alerts/feed", fr.alerts_feed_api)
    app.router.add_get("/api/telegram", fr.telegram_api)
    app.router.add_post("/api/telegram/{action}", fr.telegram_api)
    app.router.add_get("/api/visits", fr.visits_api)

    dist = Path(cfg.web_dist)
    if (dist / "index.html").is_file():
        index = dist / "index.html"
        if (dist / "assets").is_dir():
            app.router.add_static("/assets", dist / "assets", append_version=False)

        page_cache: dict[str, str] = {}

        def csp_for(html: str, request: web.Request) -> str:
            # scripts: only our own files + the exact inline preload script (by its hash); no eval, no outside code
            hashes = " ".join("'sha256-" + base64.b64encode(hashlib.sha256(m.encode()).digest()).decode() + "'"
                              for m in re.findall(r"<script>(.*?)</script>", html, re.S))
            ws = f"wss://{request.host} ws://{request.host}"
            return ("default-src 'self'; script-src 'self' " + hashes + "; style-src 'self' 'unsafe-inline'; "
                    "img-src 'self' data: blob:; font-src 'self'; connect-src 'self' " + ws + " " + BINANCE_FUTURES_DATA + " " + HYPERLIQUID_INFO + "; "
                    "manifest-src 'self'; worker-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; "
                    "frame-ancestors 'none'")

        def page(request: web.Request, status: int = 200) -> web.Response:
            # link previews (WhatsApp, X) need full addresses: fill in this site's own address
            proto = request.headers.get("X-Forwarded-Proto", request.scheme)
            origin = f"{proto}://{request.host}"
            state = fr.payments.public_state()
            app_json = json.dumps(app_ld(state)).replace("<", "\\u003c")
            key = f"{origin}|{index.stat().st_mtime_ns}|{hash(app_json)}"  # a rebuilt web app or new prices: re-read
            if key not in page_cache:
                page_cache.clear()
                page_cache[key] = index.read_text().replace("__ORIGIN__", origin).replace("__APP_LD__", app_json)
            resp = web.Response(text=page_cache[key], content_type="text/html", status=status,
                                headers={"Cache-Control": PUBLIC_CACHE if status == 200 else "no-cache",
                                         "Content-Security-Policy": csp_for(page_cache[key], request)})
            resp.enable_compression()
            return resp

        async def spa(request: web.Request) -> web.StreamResponse:
            rel = request.match_info.get("tail", "")
            if rel.endswith("/"):  # one address per page: no trailing slash
                target = "/" + rel.rstrip("/")
                raise web.HTTPMovedPermanently(target + (f"?{request.query_string}" if request.query_string else ""))
            candidate = (dist / rel).resolve()
            if rel and candidate.is_file() and dist.resolve() in candidate.parents:
                if rel in ("robots.txt", "sitemap.xml"):
                    return web.Response(body=candidate.read_bytes(), headers={"Cache-Control": PUBLIC_CACHE},
                                        content_type="text/plain" if rel == "robots.txt" else "application/xml", charset="utf-8")
                return web.FileResponse(candidate)
            guide = (dist / rel / "index.html").resolve() if rel else None
            if guide is not None and guide.is_file() and dist.resolve() in guide.parents:
                # a plain page made at build time (scripts/seo-pages.mjs): no scripts, fast, crawlable
                html = guide.read_text()
                if "<!--PLANS-->" in html or "__APP_LD__" in html:
                    state = fr.payments.public_state()
                    html = html.replace("<!--PLANS-->", plans_html(state, fr.upi.public_view())).replace(
                        "__APP_LD__", json.dumps(app_ld(state)).replace("<", "\\u003c"))
                if "<!--WHALES-->" in html:
                    html = html.replace("<!--WHALES-->", whales_html(fr.whales_preview()))
                resp = web.Response(text=html, content_type="text/html", headers={
                    "Cache-Control": PUBLIC_CACHE,
                    "Content-Security-Policy": "default-src 'self'; script-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:; "
                                               "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"})
                resp.enable_compression()
                return resp
            if rel.startswith(("coins/", "flags/", "assets/")) or "." in rel.rsplit("/", 1)[-1]:
                raise web.HTTPNotFound()  # a missing file must fail, not return the page
            if rel not in ("", "index.html"):
                return page(request, 404)  # the app shows its "Page not found" view
            return page(request)

        app.router.add_get("/{tail:.*}", spa)
    else:
        log.warning("Web app not built (%s missing). API still works. Run: cd web && npm install && npm run build", dist / "index.html")
    return app


def main() -> None:
    setup_logging(settings.log_level)
    if not settings.mt5_token:
        log.warning("MT5_BRIDGE_TOKEN is empty - the MT5 bridge endpoint is disabled")
    web.run_app(build_app(settings), host=settings.host, port=settings.port, access_log=None)


if __name__ == "__main__":
    main()
