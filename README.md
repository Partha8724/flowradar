# FlowRadar — real-time crypto & gold order flow

FlowRadar shows **who is buying and who is selling right now** across the Binance top 100 coins, plus gold and silver:

- **Today** — the top 10 coins of the day: most buying, most selling, most active, highest volume, top gainers and losers, plus forex movers. Numbers come from Binance's own daily candle (real bought vs sold money since 00:00 UTC / 05:30 IST), so they are complete even if you started FlowRadar later. Includes a **money flow map**: every coin as a tile, size = money traded, green = buyers winning, red = sellers winning.
- **Scanner** — the top 100 USDT coins (spot and futures) plus popular coins that are always included (BTC, ETH, XRP, SOL, BNB, DOGE, gold, silver…). For every coin you see net buying/selling for **1m, 5m, 15m and 1h side by side**, and the amount **bought and sold in USD and in coins** (e.g. "Bought $2.6M · 1.10M XRP"), plus volume vs normal, whale trades, order-book imbalance and the biggest wall. A **Popular** switch shows just the well-known coins. **Orders waiting** shows how many coins are waiting to be bought vs sold near the price. Futures are crypto-only by default (Binance's US-stock futures are skipped; set `INCLUDE_STOCK_FUTURES=1` to include them), gold and silver are always kept, and meme coins like SHIB/PEPE are matched to their `1000SHIB`/`1000PEPE` futures. A "Heavy buying / Heavy selling" tag flags coins where strong one-sided flow and a volume spike happen together.
- **Coin view** — **candles** (1m–1d) with real bought vs sold volume under every candle, an order-book **heatmap** with a **"Real orders only"** mode (big orders must stay 10s+ to show, so quickly flashed fake orders are hidden), a list of the real big orders waiting near the price, order-book (big resting orders show as bright bands, aggressive trades as bubbles), live **order book ladder**, **trade tape** with whale trades highlighted, and **price + cumulative delta** chart.
- **Whales & big orders** — every single trade above a coin's whale size, and every **big limit order**: when a real one is placed (stayed 10s+), when it gets **filled** by the market, or when it gets **pulled** (cancelled before price reached it).
- **Alerts with sound** — click the bell: pop-ups, sound (rising tone = buy, falling = sell) and desktop notifications for big buys/sells and big orders, with your own size limits and coin list.
- **Forex & Gold** — live forex (EURUSD, GBPUSD, USDJPY, majors and crosses, USDINR, oil and indices if your broker has them), gold and silver from your MT5 broker: bid/ask, spread in pips, today's change, ticks per minute and up-tick share. Gold and silver also show real exchange buy/sell flow from Binance's XAUUSDT / XAGUSDT perpetuals.
- **Telegram alerts** (optional) — very large trades and new heavy buying/selling signals.
- **Binance trading** (optional, off by default) — buy/sell spot and futures from the coin page, see balances, positions and open orders, close positions and cancel orders. Starts in **test mode** (Binance test network, fake money). The server enforces a max order size, max orders per day and max leverage, keeps your API keys on the server only, and logs every order.
- **Password login** — set `APP_PASSWORD` and the whole site (and trading) needs it. Or set `PUBLIC_VIEW=1` to let **anyone with your link view** FlowRadar while **trading stays owner-only** (`MAX_CLIENTS` limits how many people can be connected at once).
- **Installable web app** — works on desktop and phone (Add to Home Screen).

All data is live from Binance's public market feeds and your MT5 broker. There is no demo or simulated mode.

![architecture](docs/architecture.svg)

## How it works

| Piece | What it does |
|---|---|
| `backend/flowradar/universe.py` | Every hour picks the top 100 USDT pairs by 24h volume (stablecoins and leveraged tokens removed), separately for spot and USD-M futures, and always adds XAUUSDT / XAGUSDT. |
| `backend/flowradar/streams.py` | Resilient Binance WebSocket connections: ≤100 streams per connection, auto-reconnect with backoff, rotation before Binance's 24h cut-off, control messages throttled under Binance's 5 msg/s limit. |
| `backend/flowradar/engine.py` | Turns every `aggTrade` into per-second buy/sell buckets → rolling 1m / 5m / 15m / 1h delta, buy %, volume spike, whale counts and CVD. |
| `backend/flowradar/orderbook.py` | Full local order books synced exactly as Binance documents (snapshot + diff stream, sequence checks, automatic resync). Used for the heatmap and ladder. |
| `backend/flowradar/collector.py` | Runs everything for one market: scanner streams (`aggTrade` + `depth20`) for 100 coins, full books for a few "focus" coins (more open on demand), heatmap history. |
| `backend/flowradar/server.py` | REST API + one WebSocket that pushes live data to the web app, plus the MT5 ingest endpoint. Serves the built web app. |
| `mt5_bridge/bridge.py` | Runs on Windows next to MetaTrader 5 and streams XAUUSD / XAGUSD ticks (and depth, if your broker has it) to the server. |
| `web/` | React + Vite dashboard (scanner, coin view with canvas heatmap, whales, metals). |

### What the numbers mean

- **Delta** = aggressive buy volume − aggressive sell volume (market orders). Binance marks each trade with who was the taker, so this is exact for Binance.
- **Volume vs normal** = volume in the window ÷ the coin's average volume for the same length of time over the last 24h.
- **Whale trade** = one taker order bigger than `0.02% × 24h volume`, kept between $25K and $500K (all configurable).
- **Heavy buying** = net buys ≥ 30% of the window's volume **and** volume ≥ 2× normal (configurable).
- **Book imbalance** = bid size vs ask size in the top 20 levels. **Wall** = a level at least 5× the median level size.

### Honest limits

- It shows Binance only. Other exchanges see different flow. (Adding Bybit/OKX is a natural next step; the engine is exchange-agnostic.)
- Resting orders can be pulled before they fill (spoofing), so walls are information, not promises.
- MT5 gold/silver "volume" is your broker's tick count, not traded volume — that is why real order flow for metals comes from Binance's XAU/XAG perps. Real-time COMEX GC/SI data needs a paid CME feed.
- Order flow describes what traders did; it does not predict price. Nothing here is financial advice.

## AI bot (Binance demo money only)

The **AI Bot** page runs a bot on the server that:

1. Every 5 seconds saves a snapshot of each bot coin: order book imbalance (top 20, within 0.25%, within 1%), wall bias, buy/sell pressure (10s / 60s / 5m), price moves, activity, whales, spread, open interest and top-trader long %.
2. Guesses the chance that the price is higher in `BOT_HORIZON_SEC` (default 5 min) with an online logistic-regression model. It **learns continuously**: each guess is checked against what really happened and the model is corrected. Its own wrong-direction trades are learned again with `BOT_MISTAKE_WEIGHT` (3x).
3. Trades only after `BOT_MIN_SAMPLES` samples and while its confident guesses are right more than half the time. It uses take-profit, stop-loss, a time limit and max open trades, and pauses for 30 minutes after `BOT_PAUSE_AFTER_LOSSES` losses in a row.

**Orders always go to Binance's demo servers** (`demo-fapi.binance.com` / `demo-api.binance.com`), never the live API. Create a key at demo.binance.com → Demo Trading API, then set `BOT_API_KEY` / `BOT_API_SECRET` (in demo mode the normal `BINANCE_API_KEY` is reused if these are empty). The model, settings and trade history are saved in `data/bot/`, so learning survives restarts. Learning does not guarantee profit.

### Connect a Binance demo key from the website

Anyone can open **Trade** (or **AI Bot**) → **Connect Binance**, paste a demo API key and secret, and trade / run the bot with it - no .env, no password:

- The key is first tested on Binance's **demo** servers; keys that don't work there (e.g. real-money keys) are refused.
- The secret is stored encrypted (`data/accounts/`, key in `data/accounts/secret.key`). The browser only keeps a random token, so each visitor sees and controls only their own key, bot, trades and history. **Disconnect** deletes it.
- All bots share one brain: it learns from the market and from every connected account's trades.
- Settings: `ALLOW_WEB_KEYS=0` turns this off, `MAX_WEB_ACCOUNTS` (50), `WEB_MAX_ORDER_USD` (1000).
- Keys in the server's `.env` (the owner's) still need the password, and real-money trading always does.
- On Render's free plan the disk is wiped on every restart, so visitors have to connect again after a restart.

### Real-money keys from the website

Trade → **Real money** → connect a real Binance key:

- `ALLOW_REAL_KEYS=owner` (default): only the owner, after logging in with `APP_PASSWORD`. `all`: any visitor. `off`: disabled.
- The visitor must accept the **Terms & Conditions** (`#/terms`, text in `web/src/pages/Terms.tsx`; bump `TERMS_VERSION` in both places when you change it) and choose a **PIN** (6-12 digits, stored as a scrypt hash). Every real order and leverage change needs the PIN; 5 wrong PINs lock real trading for 15 minutes.
- The key is checked on the real Binance API (`/sapi/v1/account/apiRestrictions`). Keys with **withdrawals enabled are refused**; keys without trading permission are refused.
- Limits for website real-money keys: `WEB_REAL_MAX_ORDER_USD` (100), `WEB_REAL_MAX_ORDERS_PER_DAY` (50), `WEB_REAL_MAX_LEVERAGE` (5).
- The AI bot never trades real money.
- Binance blocks its trading API from US servers, so real trading works when FlowRadar runs outside the US (e.g. your PC in India), not on Render's free plan.
- If you open this to other people (`all`), you are running a service that holds their keys: have the Terms reviewed by a lawyer and check the rules in your country first.

## Business: subscriptions paid in USDT

`PAYMENTS_ENABLED=1` turns FlowRadar into a paid service (see `backend/flowradar/payments.py`):

- **Free**: only `FREE_COINS` (BTC, ETH) live, 1 alert, 2 charts on one screen. **7-day free trial** (`TRIAL_DAYS`, maximum 7) unlocks everything once per account (once per browser and network without accounts); no payment, it ends by itself.
- **Lite ₹99 or 0.99 USDT / 30 days**: all coins live (scanner, heatmaps, liquidation map, 4 charts on one screen, whales, big orders, Today, 5 alerts). Pro has 20 alerts.
  **Pro ₹199 or 1.99 USDT / 30 days**: Lite + gold/forex, big-trader longs/shorts, Master Trader & bot live signals. Change with `PLANS`.
- **Checkout** (`#/pricing`): the customer pays an exact amount (unique last digits) of USDT TRC20 or BEP20 **straight to your wallet**
  (`USDT_TRC20_ADDRESS`, `USDT_BEP20_ADDRESS`). FlowRadar checks the blockchain (TronGrid / BSC RPC) every 15 s and unlocks the plan.
  No payment company, no fees, no custody. Paying again extends the plan.
- **Default prices** (Dec 2026): Lite 0.99 USDT or ₹99 by UPI, Pro 1.99 USDT or ₹199 by UPI, 30 days each.
- **UPI with owner approval** (`UPI_ID`, or the owner page → Business → UPI payments): the customer scans your UPI QR for the
  rupee price (`UPI_PRICE_LITE` 99, `UPI_PRICE_PRO` 199), pays in any UPI app and types the 12-digit UTR from the receipt.
  You find the payment in your bank app and press **Approve** (plan unlocks) or **Reject** (the customer sees your reason).
  No gateway; FlowRadar keeps only the UTR, plan, amount and time, never bank account numbers.
- **Licenses** are signed keys (`LICENSE_SECRET`) kept in the browser, so nothing is lost when a free server restarts.
  Customers can copy the key to other devices (Pricing → "I have a license key").
- **Owner page** `#/admin` (after owner login): who is online / paying, payments received with blockchain links,
  and "Give a license" for customers who paid by UPI/bank or as gifts.
- Gating is enforced by the server (WebSocket and REST), not only hidden in the page.
- Before selling: talk to a chartered accountant about GST, income tax and TDS on crypto received, and keep the Terms page accurate.

## AI engine v2

- **22 readings** per coin: order book (top 20, within 0.25% / 1%), walls, buy/sell pressure 10s/60s/5m, price moves, activity, whales, spread, open interest, top-trader longs, volatility 5m/1h, trend, trend cleanness (efficiency ratio), time of day, funding rate.
- **Triple-barrier labels**: each snapshot is followed until a volatility-scaled profit target or stop is hit (or time runs out), separately for a long and a short.
- **Model team**: for each target a linear model and a small neural network (24 hidden units, Adam) learn online; a Hedge combiner gives more trust to whichever had lower log-loss lately.
- **Honest self-checks**: every prediction is scored before learning; calibration buckets + Brier score; a Page-Hinkley detector notices when the market changes and relearns 3x faster for a while.
- **Decisions by expected value**: trade only if chance x target - (1 - chance) x stop - fees > `BOT_MIN_EV_BPS`; size by a fraction of the Kelly bet.
- **Limit-order entries** (`BOT_ENTRY=maker`, post-only GTX / LIMIT_MAKER, cancelled after `BOT_MAKER_WAIT_SEC`): ~0.02% instead of ~0.05% fee.
- Saved in `data/bot/brain.json`; changing the feature list starts a fresh brain automatically.
- **Futures and spot together**: My bot → Settings → *Trade on*. By default the bot trades every market the server has. The signals come from the main market's data; a LONG opens on futures and spot, a SHORT only on futures (spot can only buy). Each market's trade is tracked, closed and shown separately.

## Master Trader (team of 8 analysts)

AI Bot → **👑 Master Trader**: for every coin, 8 analysts give their confirmation at the same moment, shown as a live checklist:
order book / big order, trend follower (1-min EMA 10/30), support & resistance (swing highs/lows + real big orders), candle pattern
(engulfing, hammer, shooting star, strong close), RSI(14), order flow, volume, AI brain. The master trades when at least
`MASTER_MIN_CONFIRM` (5) agree and at most 1 disagrees, unless blocked (RSI extreme against, level right in front).

- **HOLD**: `MASTER_MIN_CONFIRM + 2` or more agree **and** the trend analyst agrees -> full size, target at the next level (>= 2.5x stop),
  up to 2 hours, stop moves to break-even after +1x stop and then keeps half of the best move.
- **QUICK**: normal agreement or against the trend -> half size, small target (1.2x stop), out within 10 minutes.
- The stop sits just beyond the support/resistance. It is ranked in the Bot Arena like every other bot, and your demo bot can copy it.

## Bot Arena (9 strategy bots, public leaderboard)

AI Bot → **Bot Arena** shows a team of bots that all paper-trade the live order book 24/7 (no keys needed), ranked after fees:

| Bot | Idea |
|---|---|
| AI Learner | online model on 15 order-book/flow features (the brain above) |
| Wall Bounce | bounce off a real big order (stayed 20s+) just below/above the price |
| Book Pressure | much more money waiting on one side near the price + flow on the same side |
| Whale Follow | whales hit one side hard in the last minute |
| Volume Breakout | break of the 15-min high/low on a volume spike with flow agreeing (only in trending markets) |
| Exhaustion Fade | fade a sharp 5-min move when the pushing side runs out of steam (only in choppy markets) |
| Trend Rider | clean 1-hour trend (fast EMA above slow, high efficiency) with the order book agreeing; wide target |
| Master Trader | 8 analysts must confirm (see above); HOLD or QUICK trades |
| Team | votes of all bots, weighted by each bot's recent win rate |

Each bot has its own AI filter (linear + neural network team, meta-labeling): after 30 results it only takes the kind of signals that won before; the rest keep being tested in the background ("shadow" trades) so it keeps learning. Leaderboard: win rate, direction accuracy, profit after fees, profit factor, worst drawdown, equity curve, live signals. Your demo bot can copy any arena bot or "always the best bot" (needs 30+ trades and profit). Today shows the top 3. Data: `data/bot/arena.json`.

## Big traders: longs, shorts, liquidations (futures)

Real Binance futures data, shown on every futures coin page ("Big traders" card), in the scanner ("Big traders 5m" column) and on Whales → "Longs & shorts":

- **Open interest** (`/fapi/v1/openInterest`, polled every ~30s, every ~5s for coins someone is watching). When it jumps while market buyers are in control, big traders opened **longs**. When it jumps while sellers are in control, they opened **shorts**. When it falls, positions are closing.
- **Top traders vs all traders**: long % of the biggest Binance accounts next to everyone else (`topLongShortPositionRatio`, `globalLongShortAccountRatio`, 5-minute data).
- **Liquidations** from the `!forceOrder@arr` stream.

A move counts as "big" when open interest changes by at least the coin's whale size × `POSITION_MULTIPLE` (default 2). This needs Binance futures, so it works on your PC but not on Render (Binance blocks futures from Render's servers).

## Run it free on your own PC

### Easiest: one PowerShell command (Windows 10/11)

Open **PowerShell** and paste:

```powershell
irm https://raw.githubusercontent.com/Partha8724/flowradar/main/install-windows.ps1 | iex
```

It installs Git, Python, Node.js and cloudflared (only what's missing), downloads FlowRadar to your user folder, sets everything up,
creates **FlowRadar**, **FlowRadar MT5 Bridge** and **FlowRadar Phone Link** shortcuts on your Desktop, and opens http://localhost:8080.
Run the same command again any time to update.

### Manual

1. Install [Python](https://www.python.org/downloads/) (tick **Add Python to PATH**), [Node.js LTS](https://nodejs.org/) and [Git](https://git-scm.com/).
2. Download this repo: `git clone https://github.com/Partha8724/flowradar.git` (or **Code → Download ZIP** and unzip).
3. **Windows:** double-click `start-windows.bat`. **Mac/Linux:** run `./start.sh`.
4. Your browser opens http://localhost:8080. Keep the window open while you use it.

With the PowerShell installer you get one **FlowRadar START ALL** icon: it starts the server, the free phone link and
(if MetaTrader 5 is open) the MT5 bridge. The installer can also make it start automatically when Windows starts.

On a slower PC, open `.env` in Notepad and set `TOP_N=30`.

**Login password:** the installer creates one and saves it in `PASSWORD.txt` (change it with `APP_PASSWORD=` in `.env`).

**Free phone access from anywhere:** double-click **FlowRadar Phone Link**. It opens a free Cloudflare link
(`https://….trycloudflare.com`, no account or card needed), copies it to the clipboard and - if `TELEGRAM_BOT_TOKEN` and
`TELEGRAM_CHAT_ID` are set in `.env` - sends it to your Telegram. The address changes each time the link restarts, and
works only while your PC and FlowRadar are on.
To open it on your phone, install [cloudflared](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/) and run `cloudflared tunnel --url http://localhost:8080` — it prints a free `https://….trycloudflare.com` address.

## Quick start (local)

Needs Python 3.11+ and Node 20+.

```bash
git clone https://github.com/Partha8724/flowradar.git
cd flowradar
cp .env.example .env            # edit MT5_BRIDGE_TOKEN if you'll use MT5

# web app
cd web && npm install && npm run build && cd ..

# server
cd backend
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m flowradar
```

Open http://localhost:8080. The scanner fills within a few seconds; heatmaps fill as history builds.

During web development run `npm run dev` in `web/` (http://localhost:5173, proxied to the server on :8080).

## Free public website on Render (no credit card)

Render dashboard → **New → Blueprint** → choose this repo. `render.yaml` sets everything up (Singapore region, public viewing,
light settings for the free server). You get a fixed `https://….onrender.com` address. Guide: **[deploy/RENDER.md](deploy/RENDER.md)**.
The free server sleeps after 15 minutes without visitors and wakes in about a minute on the next visit.

## Run it 24/7 for free on Oracle Cloud

Step-by-step guide: **[deploy/ORACLE.md](deploy/ORACLE.md)**. On the server it's one command:

```bash
curl -fsSL https://raw.githubusercontent.com/Partha8724/flowradar/main/deploy/oracle-setup.sh | bash
```

It installs Docker, opens the firewall, sets a login password and starts FlowRadar with free HTTPS at `https://<your-ip>.sslip.io`.

## Binance trading

1. Practise first: create one test key at **demo.binance.com** (profile icon → Demo Trading API). It works for spot and futures with fake money.
2. On the server run `bash ~/flowradar/deploy/set-binance-keys.sh` (or set the `TRADING_*` / `BINANCE_*` values in `.env`).
3. Open **Trade** in FlowRadar: a banner shows **TEST** or **LIVE**. Buy/sell from any coin page; every order needs a second "Confirm" click.
4. For real money, use a Binance key with trading enabled, **withdrawals disabled**, restricted to your server's IP, then choose `live`.

Trading is never automatic: FlowRadar only places an order when you click Confirm. Nothing here is financial advice.

## Deploy on a VPS

Binance must be reachable from the server, and **api.binance.com blocks some regions (for example the USA)**. A VPS in Singapore or Tokyo is close to Binance's servers and works well. 2 vCPU / 2 GB RAM is enough for the default settings.

```bash
git clone https://github.com/Partha8724/flowradar.git && cd flowradar
cp .env.example .env && nano .env
docker compose up -d --build
docker compose logs -f
```

For HTTPS with your own domain, use the included `deploy/Caddyfile` (automatic certificates). Without Docker, see `deploy/flowradar.service`.

### Web app on Vercel (optional)

The server must run 24/7 on a VPS (it holds live Binance connections), but the web app can be hosted on Vercel:

1. Put the server behind HTTPS on its own domain, e.g. `https://api.yourdomain.com` (see `deploy/Caddyfile`).
2. On vercel.com → **Add New → Project** → import this GitHub repo.
3. Set **Root Directory** to `web`.
4. Add the environment variable `VITE_SERVER_URL` = `https://api.yourdomain.com`.
5. Deploy. Every push to `main` redeploys automatically.

### Gold & silver from MT5

On a Windows PC or Windows VPS with MetaTrader 5 open and logged in, follow [`mt5_bridge/README.md`](mt5_bridge/README.md). Set the same token in both `.env` files.

### Telegram alerts

1. Create a bot with [@BotFather](https://t.me/BotFather) and copy its token.
2. Send your bot a message, then open `https://api.telegram.org/bot<TOKEN>/getUpdates` to find your chat id.
3. Put both in `.env` (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`) and restart.

## API

- `GET /api/positions` - latest big long/short opens, closes and liquidations

| Endpoint | Description |
|---|---|
| `GET /api/health` | Status of every Binance connection and the MT5 bridge |
| `GET /api/scanner?market=spot\|futures&window=1m\|5m\|15m\|1h&sort=score` | Scanner rows |
| `GET /api/symbol/{market}/{SYMBOL}` | Full detail incl. order book (if synced) |
| `GET /api/heatmap/{market}/{SYMBOL}?seconds=600` | Heatmap history |
| `GET /api/whales?limit=100` | Recent whale trades |
| `GET /api/metals` | MT5 + Binance metals view |
| `WS /ws` | Live push. Send `{"op":"scanner","market":"futures","window":"5m"}`, `{"op":"focus","market":"spot","symbol":"BTCUSDT"}`, `{"op":"metals","on":true}` |
| `WS /ingest/mt5?token=…` | Used by the MT5 bridge |

## Tests

```bash
cd backend && pip install -r requirements-dev.txt && python -m pytest -q
```

The tests cover order-book sync rules (spot and futures), the delta/whale/spike engine, coin selection, and an end-to-end run of the whole server against a local stand-in that speaks Binance's message formats. GitHub Actions runs them, builds the web app and builds the Docker image on every push.

## Roadmap

- Bybit and OKX feeds, combined into one view
- Futures extras: open interest, funding, liquidations
- History storage (TimescaleDB) and replay
- User accounts, custom alerts per user, paid plan
- Native mobile app (the current web app already installs on phones)

## Credits

Coin logos: [@web3icons/core](https://github.com/0xa3k5/web3icons) (MIT) and [cryptocurrency-icons](https://github.com/spothq/cryptocurrency-icons) (CC0). Currency flags: [flag-icons](https://github.com/lipis/flag-icons) (MIT). They are copied into the site at build time (`web/scripts/coin-icons.mjs`), so no outside image server is used. Logos belong to their projects.
