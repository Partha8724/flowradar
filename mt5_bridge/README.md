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

## Troubleshooting

- `MT5 initialize failed` — the terminal is closed, not logged in, or Python is 32-bit. Use 64-bit Python and an open terminal.
- `Symbol XAUUSD not found` — your broker uses another name. Put the exact name in `SYMBOLS` (for example `GOLD`).
- `401` from the server — `BRIDGE_TOKEN` doesn't match `MT5_BRIDGE_TOKEN`.
