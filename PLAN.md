# PLAN: strategy bots, regime detector, risk layer and the Leader

Status: plan only. No code for this work exists yet.

## What is there today (Step 0 map)

| Piece | Where | How it works now |
|---|---|---|
| Language, framework | `backend/flowradar` (Python 3.12, aiohttp), `web/` (React 18 + Vite + TypeScript, hash routes) | one server process, WebSocket + polling to the browser |
| Database | `tradedb.py`: SQLite (`data/flowradar.db`) or Postgres via `DATABASE_URL` (pg8000) | table `arena_trades` (append-only closed trades) + `kv` (bot state files) |
| Arena bots | `arena.py`: `STRATEGIES` list of 9 order-flow bots, `Arena.step()` every second, `PaperPos`, `Stats` | signals from live aggTrades and the order book, paper fills, fees + slippage, maker entries fill only when price trades through |
| Results on the site | `/api/arena` -> `web/src/components/BotArena.tsx`, `MasterTrader.tsx`, Today box | ranking rule `MIN_TRADES_FOR_RANKING = 20` |
| Binance data | `collector.py` (live streams), `today.py` `KlineCache` (REST klines, `[t,o,h,l,c,quote_vol,taker_buy_quote]`), `binance_rest.py` | on Render, futures REST is blocked and klines can fail; live-built candles are the fallback |
| Funding | `positions.py` reads `/fapi/v1/premiumIndex` (futures only) | not reachable on Render today |
| MT5 bridge | `mt5_bridge/bridge.py` -> `metals.py` | streams ticks and symbol info only. **It cannot send orders today.** |
| Real money | `trading.py`, `REAL_TRADING_ENABLED=0` | untouched by this work |

## Hard limits this plan keeps

- No change to prices, plans, payments, wallets, accounts, auth, secrets or the existing 9 arena bots.
- Every new bot and the Leader are **paper only**. New flag `STRATEGY_LIVE_ENABLED` defaults to `false`.
  No order path reads it in this change.
- MT5: until the bridge can place **demo** orders (a later step, only with the owner's OK), forex bots
  paper-trade on MT5 ticks with the broker's real spread, plus swap where the bridge reports it.
- Database: only new tables. Nothing existing is altered or deleted.

## Files to add (all new modules)

```
backend/flowradar/strategies/
  __init__.py        registry of strategy bots
  base.py            Strategy interface, Signal, Params (defaults + allowed ranges), closed-candle guard
  indicators.py      SMA/EMA, ATR, ADX, RSI, Bollinger, Donchian (pure functions)
  costs.py           fees (maker/taker), slippage, funding, fill rules
  trend.py           1. MA crossover / Donchian, trailing-stop exit
  momentum.py        2. rotation: rank liquid coins by return, hold top K, fixed rebalance
  breakout.py        3. range breakout + volume filter, stop inside the range
  meanrev.py         4. Bollinger/RSI extremes, 1h+, only in RANGE
  grid.py            5. grid inside a range, RANGE only, hard stop, coin cap, unrealised PnL reported
  dca.py             6. capped safety orders, max position, hard stop
  carry.py           7. funding carry (paper): long spot / short perp, funding, fees, margin, liq distance
  mm.py              8. market making (paper, EXPERIMENTAL badge)
  mlfilter.py        9. walk-forward-trained filter for bots 1-4 (never trades alone)
backend/flowradar/regime.py       TREND_UP / TREND_DOWN / RANGE / HIGH_VOL + the numbers behind it
backend/flowradar/candle_arena.py runs the strategy bots on closed candles, paper book per bot
backend/flowradar/report.py       standard bot report (metrics after costs)
backend/flowradar/risk.py         per-trade risk, bot / portfolio drawdown, daily loss limit, kill switch, stale-data guard
backend/flowradar/leader.py       eligibility, score, regime fit, allocation limits, decision log, daily/weekly report
backend/flowradar/tuning.py       walk-forward tuner with a capped number of parameter sets
backend/tools/backtest.py         all bots on historical Binance klines, costs + walk-forward, same report fields
backend/tests/test_strategies_*.py, test_regime.py, test_leader.py, test_risk.py, test_costs.py
web/src/components/StrategyBots.tsx, LeaderPanel.tsx
```

## Files to change (small, additive)

- `server.py`: start `CandleArena` + `Leader` tasks; add `GET /api/strategies`, `GET /api/leader`,
  owner-only `POST /api/strategies/kill`. Same login check as other owner endpoints.
- `tradedb.py`: create the new tables (below). No change to `arena_trades` or `kv`.
- `config.py`: new settings (all with safe defaults, listed in the README section).
- `web/src/pages/Bot.tsx`: a "Strategy bots" section and the Leader panel on the Arena tab only.
- `README.md`: strategies, the Leader's rules, every config value. `CHANGES.md` at the end.

## Data model (new tables only)

| Table | Columns (main) | Rules |
|---|---|---|
| `strategy_trades` | bot, family, market, symbol, timeframe, side, entry, exit, qty, opened, closed, gross_bps, fees, slippage, funding, net, reason, regime, params_id | append-only |
| `bot_reports` | bot, family, market, timeframe, period_start, period_end, trades, win_rate, avg_win, avg_loss, expectancy, profit_factor, max_dd, sharpe, exposure, fees, params (json), regime, kind (trade/daily) | written after every closed trade and daily |
| `regime_log` | market, symbol, time, label, adx, ma_slope, atr_pct_rank | append-only |
| `leader_weights` | bot, weight, since, cooldown_until, status (active/min/paused) | current state |
| `leader_log` | time, bot, inputs (json), score, regime, old_weight, new_weight, reason | append-only, never deleted |
| `leader_reports` | time, kind (daily/weekly), body (json) | append-only |
| `param_sets` | bot, params (json), combos_tried, oos_trades, oos_expectancy, status, created | for tuning |
| `kill_log` | time, who, action, reason | append-only |

## How it plugs into the existing arena

- The 9 order-flow bots stay exactly as they are. The new family runs **beside** them in `CandleArena`,
  on closed candles (1h default; momentum rebalances daily on 4h/1d data).
- Candles come from `KlineCache` (Binance REST). If REST is blocked, live-built candles from `SymbolFlow`
  are used, and a bot does not trade when its candles are stale or missing (`risk.py`).
- Each bot has paper capital (default 10,000 USDT), position sizing from `risk_per_trade` and the stop
  distance, and the Leader's weight.

## Costs and fill rules

- Fees: maker 0.02% / taker 0.05% (futures) or 0.1% / 0.1% (spot), configurable.
- Slippage: 2 bps default on market fills. Funding charged or earned on perp positions every 8 h from `premiumIndex`.
- A limit order fills only if price trades **through** it, not on a touch.
- If stop and target are both inside one candle, the stop is assumed hit first.

## Regime detector (`regime.py`)

On 1h candles per market: ADX(14), slope of EMA(100) over 24 bars as % per day, ATR(14) percentile over 30 days.
- `HIGH_VOL` if the ATR percentile is at or above 90
- else `TREND_UP` / `TREND_DOWN` if ADX is at or above 25 and the slope is above +0.3% or below -0.3% per day
- else `RANGE`

Every label is logged with its numbers. Bots and the Leader only read it.

## The Leader

Every cycle (default daily, `LEADER_EVERY_H = 24`):
1. Read the latest report of every bot.
2. **Eligible** only with `LEADER_MIN_TRADES = 100` closed trades, and expectancy after costs above zero both
   in-sample and on the latest out-of-sample walk-forward window.
3. **Score** (win rate is never used):
   `score = E_oos x min(PF, 3) x C x (1 - D) x N / (N + 100)`
   where E_oos = out-of-sample expectancy per trade after costs (bps), PF = profit factor,
   C = share of walk-forward windows with positive expectancy, D = max drawdown / the bot's drawdown limit,
   N = out-of-sample trades.
4. **Regime fit**: `R = clamp(E_in_this_regime / E_all, 0.5, 1.5)` when the bot has 30+ trades in the current
   regime, else 1. Target weight is proportional to `max(score, 0) x R`.
5. **Allocate** with limits: max 30% per bot (`LEADER_MAX_WEIGHT`), at most 10 percentage points of change per
   cycle (`LEADER_MAX_STEP`), 7-day cooldown after a raise (`LEADER_COOLDOWN_D`), and 2% minimum for bots that are
   not eligible (`LEADER_MIN_WEIGHT`) so they keep collecting data.
6. **Demote or pause** on a drawdown past the limit, or when out-of-sample expectancy turns negative.
7. **Log** every change in `leader_log`, with a plain-language reason. Entries are never deleted.
8. **Report** daily and weekly: ranking table, what fits the current regime, the changes and why, risks,
   and what is still unproven.

## Tuning without overfitting (`tuning.py`)

- Walk-forward only: train window (default 60 days), then the next unseen 15 days, then roll forward.
  Only out-of-sample results count.
- At most `TUNE_MAX_COMBOS = 24` parameter sets per bot per run; the count is stored in `param_sets` and in
  the report.
- A new set replaces the old one only if it beats it out of sample over `LEADER_MIN_TRADES` trades. It then
  waits through the cooldown in paper. Tuning never uses the window that judges the bot.

## Risk limits and kill switch (`risk.py`)

| Limit | Default | Setting |
|---|---|---|
| Risk per trade | 1% of the bot's capital | `RISK_PER_TRADE` |
| Bot drawdown, then the bot pauses | 15% | `RISK_BOT_MAX_DD` |
| Portfolio drawdown, then all bots pause | 20% | `RISK_PORTFOLIO_MAX_DD` |
| Daily loss limit for the whole system | 3% | `RISK_DAILY_LOSS` |
| Stale data, then no new trades | candles older than 2 intervals | none |

Kill switch: the config flag `STRATEGY_KILL_SWITCH=1`, or the owner-only `POST /api/strategies/kill`. Either
stops new orders and cancels open paper orders at once, and is logged in `kill_log` with who and when.

## Site changes (Arena only)

- A "Strategy bots" table: trades, win rate, expectancy after costs, profit factor, max drawdown, Sharpe,
  exposure and fees, with a PAPER, DEMO or EXPERIMENTAL badge.
- A Leader panel: current regime per market, current weights, the latest Leader report and the decision log.
- A note: "Results are simulated. Past results do not predict future results. This is not financial advice."

## Testing

- **Unit tests** for every strategy, the regime detector, costs and fill rules, the score formula,
  the allocation limits, the risk limits and the kill switch.
- **A look-ahead test for every strategy**: the signal on bar t is identical when future bars are appended.
- **`tools/backtest.py`**: downloads public Binance klines into a local cache, runs every bot walk-forward with
  costs, and prints the same report fields.
- **Commands**: `cd backend && python -m pytest -q` and `cd web && npm test`.

## What will be limited, said up front

- **Funding carry (7)** needs Binance futures data. Futures data is blocked on the Render server today, so the bot
  only runs where futures data is reachable (for example on the owner's PC). The page says so.
- **Grid (5) and market making (8)**: paper fills are optimistic for these. Market making carries an
  EXPERIMENTAL badge, and the grid shows unrealised PnL next to its grid profit.
- **Forex DEMO orders through MT5** need new order code in the bridge. I will ask the owner before writing it.
  Until then, forex bots paper-trade on real MT5 prices and spreads.
- **History on Render**: it survives redeploys only with `DATABASE_URL` set (a free Postgres). Without it,
  Render's disk is wiped on every deploy.

## Build order (one commit each)

1. Interface, indicators, costs, look-ahead tests
2. Regime detector
3. Strategies 1-4
4. Strategies 5-8, then the ML filter
5. Report and new tables
6. CandleArena and the risk layer, including the kill switch
7. The Leader and tuning
8. API and the Arena UI
9. Backtest script, README section, CHANGES.md
