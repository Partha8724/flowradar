# MT5 bridge (forex, gold & silver)

Sends live **forex** (EURUSD, GBPUSD, USDJPY, AUDUSD, USDCAD, USDCHF, NZDUSD, popular crosses, USDINR),
**gold (XAUUSD)**, **silver (XAGUSD)**, and oil / US indices (if your broker offers them) from MetaTrader 5 to FlowRadar.
Choose your own list with `SYMBOLS=` in `.env`; anything your broker doesn't have is skipped.

> The `MetaTrader5` Python package only works on **Windows**, on the same machine as an open MT5 terminal.
> Use your own PC or a small Windows VPS. The main FlowRadar server can stay on Linux.

## What you get (and what you don't)

| Data | Source | Real? |
|---|---|---|
| Bid / ask price, spread | your broker | yes, your broker's live quotes |
| Tick activity (ticks per minute) | your broker | real ticks, but **not traded volume** |
| Up-tick share (% of price moves that were up) | your broker | real, a direction gauge — not buy/sell volume |
| Market depth (DOM) | your broker | only if your broker provides it (most forex brokers don't) |
| Real buy/sell order flow for gold & silver | Binance `XAUUSDT` / `XAGUSDT` perpetuals (FlowRadar server) | yes, real exchange trades |

Spot gold is traded over the counter, so no single source sees all of it. FlowRadar shows your MT5 price next to the
Binance gold/silver order flow and the price difference between them (basis).

## Setup

1. Install MetaTrader 5, log in to your broker, and keep it open. Make sure XAUUSD/XAGUSD are visible in Market Watch.
2. Install Python 3.10+ for Windows (tick "Add Python to PATH").
3. In this folder:
   ```powershell
   pip install -r requirements.txt
   copy .env.example .env
   notepad .env
   ```
   Set `SERVER_URL` to your FlowRadar server and `BRIDGE_TOKEN` to the same value as `MT5_BRIDGE_TOKEN` on the server.
4. Run it:
   ```powershell
   python bridge.py
   ```
   You should see `Connected to MT5 ...` and `Connected to FlowRadar ...`.

To run it automatically at start-up, create a Windows Task Scheduler task that runs `python bridge.py` in this folder.

## Send MT5 to your website too

The bridge can stream to several FlowRadar servers at once, for example your website and your PC:

1. On Render, open your service > **Environment** and add `MT5_BRIDGE_TOKEN` with the **same value** as
   `MT5_BRIDGE_TOKEN` in `flowradar\.env` on your PC. Save (Render restarts the site).
2. In `mt5_bridge\.env` set
   `SERVER_URL=wss://flowradar-sqiv.onrender.com/ingest/mt5,ws://127.0.0.1:8080/ingest/mt5`
3. Restart the bridge. It prints one `Connected to FlowRadar at ...` line per server.

Only one server may send orders (`MT5_TRADE_FROM`, default 1 = the first in the list), so a trade is never doubled.
The other server shows prices and paper results only.

## Let FlowRadar's bots trade your MT5 DEMO account (optional)

Off by default. Three strategy bots (Trend Follower, Range Breakout, Range Reversion) run on the hourly candles of
your MT5 symbols. With trading on, their decisions go to MT5 as real orders on your **demo** account.

1. In MT5, open a **demo** account (File > Open an Account) and log in to it.
2. In `mt5_bridge/.env` set `MT5_TRADING=demo`, then restart the bridge.
3. Open the Forex page on FlowRadar while logged in as the owner: "Strategy bots on MT5" shows the account,
   open positions, every order and a **Stop and close all** button.

Safety rules, checked on your PC before every order:

| Rule | Setting |
|---|---|
| Trades only a DEMO account | `MT5_TRADING=demo` |
| Real account: only if YOU set it on the PC **and** on the server | `MT5_TRADING=real` here + `MT5_ALLOW_REAL=1` in the server `.env` |
| Every order has a stop-loss | always |
| Risk per trade (share of equity) | `MT5_RISK_PER_TRADE=0.005` (0.5%) in the server `.env` |
| Biggest order | `MT5_MAX_LOTS=0.10` |
| Orders per day | `MT5_MAX_ORDERS_DAY=20` |
| Only FlowRadar's own positions are changed or closed | magic number `MT5_MAGIC=880017` |

Swap and commission are not in the paper results unless you set `MT5_COMMISSION_BPS` in the server `.env`.

## Troubleshooting

- `MT5 initialize failed` — the terminal is closed, not logged in, or Python is 32-bit. Use 64-bit Python and an open terminal.
- `Symbol XAUUSD not found` — your broker uses another name. Put the exact name in `SYMBOLS` (for example `GOLD`).
- `401` from the server — `BRIDGE_TOKEN` doesn't match `MT5_BRIDGE_TOKEN`.
