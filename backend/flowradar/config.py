"""All settings come from environment variables (or a .env file) so nothing is hard-coded."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _load_dotenv() -> None:
    """Tiny .env loader (no extra dependency). Existing env vars win."""
    for candidate in (Path.cwd() / ".env", Path(__file__).resolve().parents[2] / ".env"):
        if candidate.is_file():
            for raw in candidate.read_text(encoding="utf-8").splitlines():
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                val = val.split(" #", 1)[0]  # allow trailing comments
                os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))
            break


_load_dotenv()


DEFAULT_SUPPORT_EMAIL = "supportflowrader@gmail.com"


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


def _env_int(name: str, default: int) -> int:
    return int(_env(name, str(default)))


def _env_float(name: str, default: float) -> float:
    return float(_env(name, str(default)))


def _env_list(name: str, default: str) -> list[str]:
    return [s.strip().upper() for s in _env(name, default).split(",") if s.strip()]


@dataclass
class Settings:
    # --- server ---
    host: str = field(default_factory=lambda: _env("HOST", "0.0.0.0"))
    port: int = field(default_factory=lambda: _env_int("PORT", 8080))
    web_dist: str = field(default_factory=lambda: _env("WEB_DIST", str(Path(__file__).resolve().parents[2] / "web" / "dist")))
    log_level: str = field(default_factory=lambda: _env("LOG_LEVEL", "INFO"))

    # --- Binance endpoints (public market data, no API key needed) ---
    spot_rest: str = field(default_factory=lambda: _env("SPOT_REST", "https://api.binance.com"))
    spot_ws: str = field(default_factory=lambda: _env("SPOT_WS", "wss://stream.binance.com:9443"))
    futures_rest: str = field(default_factory=lambda: _env("FUTURES_REST", "https://fapi.binance.com"))
    # USD-M futures uses routed endpoints: depth streams on /public, trades & tickers on /market
    futures_ws_public: str = field(default_factory=lambda: _env("FUTURES_WS_PUBLIC", "wss://fstream.binance.com/public"))
    futures_ws_market: str = field(default_factory=lambda: _env("FUTURES_WS_MARKET", "wss://fstream.binance.com/market"))

    # --- universe ---
    top_n: int = field(default_factory=lambda: _env_int("TOP_N", 100))
    enable_spot: bool = field(default_factory=lambda: _env("ENABLE_SPOT", "1") == "1")
    enable_futures: bool = field(default_factory=lambda: _env("ENABLE_FUTURES", "1") == "1")
    universe_refresh_sec: int = field(default_factory=lambda: _env_int("UNIVERSE_REFRESH_SEC", 3600))
    # Popular coins that are ALWAYS tracked, even if they fall out of the top N
    popular: list[str] = field(default_factory=lambda: _env_list(
        "POPULAR_SYMBOLS",
        "BTCUSDT,ETHUSDT,XRPUSDT,SOLUSDT,BNBUSDT,DOGEUSDT,ADAUSDT,TRXUSDT,LINKUSDT,AVAXUSDT,"
        "SUIUSDT,DOTUSDT,LTCUSDT,BCHUSDT,SHIBUSDT,TONUSDT,PEPEUSDT,XLMUSDT,HBARUSDT,UNIUSDT,PAXGUSDT",
    ))
    futures_extra: list[str] = field(default_factory=lambda: _env_list("FUTURES_EXTRA_SYMBOLS", "XAUUSDT,XAGUSDT"))
    # Binance also lists US stocks / ETFs as futures (TradFi perps). Off by default = crypto only
    # (gold & silver in FUTURES_EXTRA_SYMBOLS are always kept).
    include_stock_futures: bool = field(default_factory=lambda: _env("INCLUDE_STOCK_FUTURES", "0") == "1")
    streams_per_connection: int = field(default_factory=lambda: _env_int("STREAMS_PER_CONNECTION", 100))
    # depth20 snapshot speed for the scanner: "1000ms" (light) or "100ms" (heavy)
    scanner_depth_speed: str = field(default_factory=lambda: _env("SCANNER_DEPTH_SPEED", "1000ms"))

    # --- full order books (heatmap / ladder) ---
    focus_spot: list[str] = field(default_factory=lambda: _env_list("FOCUS_SPOT", "BTCUSDT,ETHUSDT,XRPUSDT,SOLUSDT"))
    focus_futures: list[str] = field(default_factory=lambda: _env_list("FOCUS_FUTURES", "BTCUSDT,ETHUSDT,XAUUSDT,XAGUSDT"))
    max_focus_per_market: int = field(default_factory=lambda: _env_int("MAX_FOCUS_PER_MARKET", 10))
    snapshot_limit: int = field(default_factory=lambda: _env_int("SNAPSHOT_LIMIT", 1000))
    heatmap_history_sec: int = field(default_factory=lambda: _env_int("HEATMAP_HISTORY_SEC", 900))
    heatmap_levels: int = field(default_factory=lambda: _env_int("HEATMAP_LEVELS", 150))

    # --- whale / signal logic ---
    whale_fraction: float = field(default_factory=lambda: _env_float("WHALE_FRACTION", 0.0002))
    whale_min_usd: float = field(default_factory=lambda: _env_float("WHALE_MIN_USD", 25_000))
    whale_max_usd: float = field(default_factory=lambda: _env_float("WHALE_MAX_USD", 500_000))
    # big-trader positions (futures): open-interest change must be >= whale size x this to count
    position_multiple: float = field(default_factory=lambda: _env_float("POSITION_MULTIPLE", 2.0))
    oi_cycle_sec: float = field(default_factory=lambda: _env_float("OI_CYCLE_SEC", 30.0))
    heavy_delta_ratio: float = field(default_factory=lambda: _env_float("HEAVY_DELTA_RATIO", 0.30))
    heavy_spike: float = field(default_factory=lambda: _env_float("HEAVY_SPIKE", 2.0))
    lean_delta_ratio: float = field(default_factory=lambda: _env_float("LEAN_DELTA_RATIO", 0.15))
    wall_multiple: float = field(default_factory=lambda: _env_float("WALL_MULTIPLE", 5.0))
    # big limit-order alerts: order must rest >= WALL_PERSIST_SEC to count as real
    wall_persist_sec: float = field(default_factory=lambda: _env_float("WALL_PERSIST_SEC", 10))
    wall_alert_fraction: float = field(default_factory=lambda: _env_float("WALL_ALERT_FRACTION", 0.0005))
    wall_alert_min_usd: float = field(default_factory=lambda: _env_float("WALL_ALERT_MIN_USD", 100_000))
    wall_alert_max_usd: float = field(default_factory=lambda: _env_float("WALL_ALERT_MAX_USD", 5_000_000))
    today_refresh_sec: int = field(default_factory=lambda: _env_int("TODAY_REFRESH_SEC", 30))

    # --- alerts (optional) ---
    telegram_bot_token: str = field(default_factory=lambda: _env("TELEGRAM_BOT_TOKEN", ""))
    telegram_chat_id: str = field(default_factory=lambda: _env("TELEGRAM_CHAT_ID", ""))
    alert_whale_usd: float = field(default_factory=lambda: _env_float("ALERT_WHALE_USD", 1_000_000))
    alert_cooldown_sec: int = field(default_factory=lambda: _env_int("ALERT_COOLDOWN_SEC", 900))
    # --- owner alerts when the site breaks (all optional, see monitor.py) ---
    ops_telegram_chat_id: str = field(default_factory=lambda: _env("OPS_TELEGRAM_CHAT_ID", ""))
    alert_webhook_url: str = field(default_factory=lambda: _env("ALERT_WEBHOOK_URL", ""))
    ops_alert_email: str = field(default_factory=lambda: _env("OPS_ALERT_EMAIL", ""))

    # --- login (protects the whole site + trading) ---
    app_password: str = field(default_factory=lambda: _env("APP_PASSWORD", ""))
    # optional 2-step login for the owner: base32 key from an authenticator app (Google Authenticator, Authy...)
    # bot results survive restarts: private GitHub gist backup (token with "gists" permission only) + keep-awake ping
    # permanent bot trade history: Postgres URL (e.g. a free Neon/Supabase database); empty = SQLite file in data/
    database_url: str = field(default_factory=lambda: _env("DATABASE_URL", ""))
    backup_github_token: str = field(default_factory=lambda: _env("BACKUP_GITHUB_TOKEN", ""))
    backup_gist_id: str = field(default_factory=lambda: _env("BACKUP_GIST_ID", ""))
    keep_awake: bool = field(default_factory=lambda: _env("KEEP_AWAKE", "1") == "1")
    # THE support / receipt email shown everywhere (footer, Pricing, Help, checkout, Terms). One setting: SUPPORT_EMAIL.
    contact_email: str = field(default_factory=lambda: _env("SUPPORT_EMAIL", "") or DEFAULT_SUPPORT_EMAIL)
    support_telegram: str = field(default_factory=lambda: _env("SUPPORT_TELEGRAM", "") or "Flowrader")  # @username or t.me link for the Help page
    owner_totp_secret: str = field(default_factory=lambda: _env("OWNER_TOTP_SECRET", ""))
    session_hours: int = field(default_factory=lambda: _env_int("SESSION_HOURS", 168))
    # 1 = anyone can VIEW FlowRadar without a password; trading still needs APP_PASSWORD
    public_view: bool = field(default_factory=lambda: _env("PUBLIC_VIEW", "0") == "1")
    # protect your PC/server: maximum number of people connected at the same time
    max_clients: int = field(default_factory=lambda: _env_int("MAX_CLIENTS", 50))

    # --- Binance trading (off by default) ---
    trading_enabled: bool = field(default_factory=lambda: _env("TRADING_ENABLED", "0") == "1")
    trading_mode: str = field(default_factory=lambda: _env("TRADING_MODE", "testnet").lower())  # testnet | live
    binance_api_key: str = field(default_factory=lambda: _env("BINANCE_API_KEY", ""))
    binance_api_secret: str = field(default_factory=lambda: _env("BINANCE_API_SECRET", ""))
    # optional separate keys for futures (normally not needed: one Demo Trading key works for spot and futures)
    binance_futures_api_key: str = field(default_factory=lambda: _env("BINANCE_FUTURES_API_KEY", ""))
    binance_futures_api_secret: str = field(default_factory=lambda: _env("BINANCE_FUTURES_API_SECRET", ""))
    max_order_usd: float = field(default_factory=lambda: _env_float("MAX_ORDER_USD", 100))
    max_orders_per_day: int = field(default_factory=lambda: _env_int("MAX_ORDERS_PER_DAY", 50))
    max_leverage: int = field(default_factory=lambda: _env_int("MAX_LEVERAGE", 5))
    # visitors can connect their own Binance DEMO key on the website (stored encrypted in data/accounts)
    allow_web_keys: bool = field(default_factory=lambda: _env("ALLOW_WEB_KEYS", "1") == "1")
    max_web_accounts: int = field(default_factory=lambda: _env_int("MAX_WEB_ACCOUNTS", 50))
    web_max_order_usd: float = field(default_factory=lambda: _env_float("WEB_MAX_ORDER_USD", 1000))
    # real-money keys from the website: owner (only after the owner password login) | all (any visitor) | off
    # Master switch for REAL money (owner's .env live keys and website-connected real keys). Off unless set to 1.
    real_trading_enabled: bool = field(default_factory=lambda: _env("REAL_TRADING_ENABLED", "0") == "1")
    allow_real_keys: str = field(default_factory=lambda: _env("ALLOW_REAL_KEYS", "owner").lower())
    web_real_max_order_usd: float = field(default_factory=lambda: _env_float("WEB_REAL_MAX_ORDER_USD", 100))
    web_real_max_orders_per_day: int = field(default_factory=lambda: _env_int("WEB_REAL_MAX_ORDERS_PER_DAY", 50))
    web_real_max_leverage: int = field(default_factory=lambda: _env_int("WEB_REAL_MAX_LEVERAGE", 5))

    # --- AI bot: ALWAYS uses Binance demo servers ---
    bot_enabled: bool = field(default_factory=lambda: _env("BOT_ENABLED", "1") == "1")
    bot_api_key: str = field(default_factory=lambda: _env("BOT_API_KEY", ""))
    bot_api_secret: str = field(default_factory=lambda: _env("BOT_API_SECRET", ""))
    bot_market: str = field(default_factory=lambda: _env("BOT_MARKET", "futures").lower())
    bot_symbols: list[str] = field(default_factory=lambda: _env_list("BOT_SYMBOLS", "BTCUSDT,ETHUSDT,SOLUSDT,XRPUSDT,BNBUSDT,DOGEUSDT"))
    bot_order_usd: float = field(default_factory=lambda: _env_float("BOT_ORDER_USD", 100))
    bot_max_order_usd: float = field(default_factory=lambda: _env_float("BOT_MAX_ORDER_USD", 1000))
    bot_max_orders_per_day: int = field(default_factory=lambda: _env_int("BOT_MAX_ORDERS_PER_DAY", 300))
    bot_max_leverage: int = field(default_factory=lambda: _env_int("BOT_MAX_LEVERAGE", 5))
    bot_leverage: int = field(default_factory=lambda: _env_int("BOT_LEVERAGE", 2))
    bot_max_open: int = field(default_factory=lambda: _env_int("BOT_MAX_OPEN", 3))
    bot_confidence: float = field(default_factory=lambda: _env_float("BOT_CONFIDENCE", 0.55))
    bot_tp_bps: float = field(default_factory=lambda: _env_float("BOT_TP_BPS", 40))
    bot_sl_bps: float = field(default_factory=lambda: _env_float("BOT_SL_BPS", 25))
    bot_max_hold_sec: int = field(default_factory=lambda: _env_int("BOT_MAX_HOLD_SEC", 600))
    bot_horizon_sec: int = field(default_factory=lambda: _env_int("BOT_HORIZON_SEC", 300))
    bot_sample_sec: int = field(default_factory=lambda: _env_int("BOT_SAMPLE_SEC", 5))
    bot_min_samples: int = field(default_factory=lambda: _env_int("BOT_MIN_SAMPLES", 500))
    bot_min_move_bps: float = field(default_factory=lambda: _env_float("BOT_MIN_MOVE_BPS", 2))
    bot_fee_bps: float = field(default_factory=lambda: _env_float("BOT_FEE_BPS", 5))  # taker fee per side
    bot_maker_fee_bps: float = field(default_factory=lambda: _env_float("BOT_MAKER_FEE_BPS", 2))
    bot_entry: str = field(default_factory=lambda: _env("BOT_ENTRY", "maker").lower())  # maker (limit, post-only) | market
    bot_maker_wait_sec: int = field(default_factory=lambda: _env_int("BOT_MAKER_WAIT_SEC", 20))
    bot_min_tp_bps: float = field(default_factory=lambda: _env_float("BOT_MIN_TP_BPS", 20))
    master_min_confirm: int = field(default_factory=lambda: _env_int("MASTER_MIN_CONFIRM", 5))  # of 8 analysts
    bot_min_ev_bps: float = field(default_factory=lambda: _env_float("BOT_MIN_EV_BPS", 3))
    bot_mistake_weight: float = field(default_factory=lambda: _env_float("BOT_MISTAKE_WEIGHT", 3))
    bot_pause_after_losses: int = field(default_factory=lambda: _env_int("BOT_PAUSE_AFTER_LOSSES", 5))
    bot_close_on_stop: bool = field(default_factory=lambda: _env("BOT_CLOSE_ON_STOP", "1") == "1")
    bot_data_dir: str = field(default_factory=lambda: _env("BOT_DATA_DIR", str(Path(__file__).resolve().parents[2] / "data" / "bot")))

    # --- business: subscriptions paid in USDT straight to your wallet (see payments.py) ---
    payments_enabled: bool = field(default_factory=lambda: _env("PAYMENTS_ENABLED", "0") == "1")
    license_secret: str = field(default_factory=lambda: _env("LICENSE_SECRET", ""))  # keep it the same forever
    usdt_trc20_address: str = field(default_factory=lambda: _env("USDT_TRC20_ADDRESS", ""))
    usdt_bep20_address: str = field(default_factory=lambda: _env("USDT_BEP20_ADDRESS", ""))
    trongrid_url: str = field(default_factory=lambda: _env("TRONGRID_URL", "https://api.trongrid.io"))
    trongrid_api_key: str = field(default_factory=lambda: _env("TRONGRID_API_KEY", ""))
    # whale wallet moves on the blockchains (free public sources; see onchain.py)
    onchain_enabled: bool = field(default_factory=lambda: _env("ONCHAIN_ENABLED", "1") not in ("0", "false", "off", ""))
    onchain_min_usd: float = field(default_factory=lambda: _env_float("ONCHAIN_MIN_USD", 1_000_000))
    onchain_eth_rpc: str = field(default_factory=lambda: _env("ONCHAIN_ETH_RPC", "https://ethereum-rpc.publicnode.com"))
    onchain_xrp_rpc: str = field(default_factory=lambda: _env("ONCHAIN_XRP_RPC", "https://xrplcluster.com"))
    bsc_rpc: str = field(default_factory=lambda: _env("BSC_RPC", "https://bsc-dataseed.binance.org"))
    bsc_lookback_blocks: int = field(default_factory=lambda: _env_int("BSC_LOOKBACK_BLOCKS", 3000))
    # the free trial: one month of everything (Pro), once per account, no payment; ends by itself to the free view
    trial_days: float = field(default_factory=lambda: _env_float("TRIAL_DAYS", 30))
    free_coins: list[str] = field(default_factory=lambda: _env_list("FREE_COINS", "BTCUSDT,ETHUSDT"))
    # big traders board: Binance top-trader long/short (USD-M futures, 5-minute data) for these coins
    top_traders_enabled: bool = field(default_factory=lambda: _env("TOP_TRADERS_ENABLED", "1") == "1")
    hl_info_url: str = field(default_factory=lambda: _env("HL_INFO_URL", "https://api.hyperliquid.xyz/info"))
    hl_board_url: str = field(default_factory=lambda: _env("HL_BOARD_URL", "https://stats-data.hyperliquid.xyz/Mainnet/leaderboard"))
    # gold, silver and EUR/USD from public exchange prices (OKX, Binance) while no MT5 bridge is connected
    public_fx_enabled: bool = field(default_factory=lambda: _env("PUBLIC_FX_ENABLED", "1") == "1")
    big_traders_enabled: bool = field(default_factory=lambda: _env("BIG_TRADERS_ENABLED", "1") == "1")
    big_traders_symbols: list[str] = field(default_factory=lambda: _env_list(
        "BIG_TRADERS_SYMBOLS", "BTCUSDT,ETHUSDT,SOLUSDT,XRPUSDT,BNBUSDT,DOGEUSDT,ADAUSDT,LINKUSDT,AVAXUSDT,SUIUSDT,LTCUSDT,TRXUSDT"))
    # --- customer accounts: email + password, codes sent by email (needs DATABASE_URL on Render) ---
    accounts_enabled: bool = field(default_factory=lambda: _env("ACCOUNTS_ENABLED", "0") == "1")
    brevo_api_key: str = field(default_factory=lambda: _env("BREVO_API_KEY", ""))  # https://brevo.com, free 300 emails/day; used first
    resend_api_key: str = field(default_factory=lambda: _env("RESEND_API_KEY", ""))  # https://resend.com, sending access only
    mail_from: str = field(default_factory=lambda: _env("MAIL_FROM", ""))  # e.g. FlowRadar <login@flowradar.dpdns.org>
    plans_json: str = field(default_factory=lambda: _env("PLANS", ""))  # optional, e.g. {"pro":{"price":7.99}}

    trade_symbols: list[str] = field(default_factory=lambda: _env_list("TRADE_SYMBOLS", ""))  # empty = any tracked coin
    trade_log: str = field(default_factory=lambda: _env("TRADE_LOG", str(Path(__file__).resolve().parents[2] / "data" / "trades.jsonl")))
    spot_trade_rest_live: str = field(default_factory=lambda: _env("SPOT_TRADE_REST", "https://api.binance.com"))
    spot_trade_rest_test: str = field(default_factory=lambda: _env("SPOT_TRADE_REST_TEST", "https://demo-api.binance.com"))
    futures_trade_rest_live: str = field(default_factory=lambda: _env("FUTURES_TRADE_REST", "https://fapi.binance.com"))
    futures_trade_rest_test: str = field(default_factory=lambda: _env("FUTURES_TRADE_REST_TEST", "https://demo-fapi.binance.com"))

    # --- MT5 bridge ---
    mt5_token: str = field(default_factory=lambda: _env("MT5_BRIDGE_TOKEN", ""))
    # MT5 strategy bots: orders only reach MT5 when the bridge allows it (MT5_TRADING=demo on a DEMO account).
    # A real account also needs MT5_ALLOW_REAL=1 here (off by default; FlowRadar never sets it).
    mt5_allow_real: bool = field(default_factory=lambda: _env("MT5_ALLOW_REAL", "0") == "1")
    mt5_risk_per_trade: float = field(default_factory=lambda: max(0.0005, min(0.02, float(_env("MT5_RISK_PER_TRADE", "0.005")))))
    mt5_commission_bps: float = field(default_factory=lambda: float(_env("MT5_COMMISSION_BPS", "0")))
    # MT5 symbol -> Binance futures symbol used for the basis comparison
    mt5_pairs: dict[str, str] = field(default_factory=lambda: {
        k: v for k, v in (p.split(":") for p in _env_list("MT5_PAIRS", "XAUUSD:XAUUSDT,XAGUSD:XAGUSDT"))
    })


settings = Settings()
