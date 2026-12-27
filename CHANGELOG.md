# Changelog

## An easier chart, like a trading terminal

- Big chart: top bar with time frames, chart type (Candles, Heikin Ashi, Line, Area), Indicators, Price line, Trend line, Latest, Full screen.
- Open, High, Low, Close and volume of the candle under the pointer. Up to 1000 candles of history.
- Zones show a short name by default; the big number boxes are now an option in Indicators.
- Your own lines are saved in the browser for each coin.
- Fix: the volume of the forming candle on the zone chart was in coins instead of dollars.

## Indicators and price action on the big chart

- New **Indicators** button on the big chart (Charts and Live Zones). The choice is saved in the browser.
- FlowRadar Price Action, drawn automatically: market structure (BOS, CHoCH) with zig-zag, trend lines, liquidity levels and sweeps.
- EMA, SMA, VWAP, Supertrend, Ichimoku, RSI, MACD, Stochastic, Bollinger Bands, ATR, volume profile, automatic Fibonacci.
- Free: EMA, SMA, RSI and volume (BTC and ETH). Everything else: trial, Lite and Pro.

## Big live chart in Charts, longs and shorts, footprint

- #/charts now opens one big chart with every zone; the small charts are under "Several charts".
- Each zone shows estimated new longs, new shorts and closing positions (from futures open interest; Pro and trial), with a plain signal.
- Footprint: real buys and sells at each price inside a zone.

## 2026-12-22: the big Live Zones chart and order blocks

- **Live Zones** (`#/zones/BTC/15m`): one big chart with the real buys and sells inside each zone written on it, updated every second.
  Filters for one kind of zone (support and resistance, demand and supply, order blocks, gaps), last minute / 5 minutes / 1 hour, and
  a headline for the zone the price is in now.
- **Order blocks** (`learn.order_blocks`): the last candle of the other colour before a strong move that closes beyond the high or low of
  the 20 candles before it; gone when a candle closes through it. On every chart, in the dictionary, and in a new lesson (paid).
- **Live zones on every chart**: a menu on the coin page's candles and on each Charts pane (`GET /api/zones/{symbol}?tf=`).
- Buys and sells are counted separately from the live trades. For minutes filled in from candles after a restart the split is not known, so
  only the money is shown.
- Free: support and resistance on BTC and ETH. The rest with the trial, Lite and Pro (the same rule as Chart school).

## 2026-12-22: live zones, volume, louder alerts

- **Live zones** (`GET /api/zoneflow/{symbol}?z=low-high,...`, `backend/flowradar/zoneflow.py`): for every support, resistance, demand
  and supply zone and gap: how many trades and how much money (bought, sold) are inside it in the last minute, 5 minutes and
  hour, spot and futures together, updated every 2 seconds, with visits, whale trades, waiting orders where the order book reaches,
  and a one-hour volume chart. On the learning chart, every coin page and open signals. One tap sets an alert at a zone; a switch
  rings when the price enters one. It counts trades, never "traders": exchanges do not publish who trades. Free: BTC and ETH.
- **Volume** on the learning chart (green = bought, red = sold) and a free lesson about it.
- **Alerts**: a richer, louder ring with Soft / Loud / Very loud and a test button. A visitor's own alerts ring three times (on by
  default, separate from the market pop-ups), are bigger, stay 20 seconds and stay on top.

## 2026-12-22: bar replay

- **Bar replay** on the coin page's Candles chart and on every Charts pane (`⏪ Replay`, `web/src/components/Replay.tsx`,
  `web/src/replay.ts`), like TradingView's: click a candle, pick a date and time, or take a random start; then play the
  candles after it one at a time (play, pause, next candle, 0.5x to 10x) without seeing what comes next. Timeframe can be
  changed mid-replay (stays at the same moment). Only finished candles are played; it stops at the newest one.
- **Practice trading** during a replay: buy, sell and close with a pretend $10,000 account, filled at the close of the
  last candle shown, 0.05% fee each way, up to 10x the account. Shows the open position's profit or loss, the account,
  closed trades, win rate and net result, with buy/sell arrows on the candles. Nothing reaches an exchange.
  Keys: space plays or pauses, right arrow shows the next candle, B buys, S sells, C closes.
- **`GET /api/klines/...&end=<unix seconds>`**: the candles up to a past time (Binance `endTime`), so a replay can start
  far back. Backup sources only have recent candles; for an older `end` the server says so (502).

## 2026-12-22: Truth Check

- **Truth Check** (`#/truth`, `POST /api/truth`, `backend/flowradar/truth.py`): paste a trading tip from a chat. It reads the coin,
  side, entry, targets, stop and leverage (the visitor can correct them) and shows: what really happened to an old tip, the
  **luck score** (how often random trades with the same target and stop won in the newest 2,000 candles), how often it won in
  moments like now, the move that loses everything at that leverage, and big buyers and sellers in the last hour. A share picture is
  drawn in the browser. It judges numbers, never a person or channel, and the pasted text is not saved. Free: 3 checks a day;
  unlimited with the trial, Lite and Pro.

## 2026-12-22: test your own strategy

- **Test your own strategy** (`#/strategies/test`, `POST /api/strats/test`, `backend/flowradar/strat_test.py`): a visitor picks a
  buy rule (trend, breakout or dip), a stop-loss and optional exits, and sees the result on real closed candles next to just
  holding. Buys at the next candle's open, checks stops inside candles (both touched = loss, gaps = the worse price), and takes
  fees and slippage. Warns about few trades, weak recent years and trying many versions. BTC and ETH free, every coin with the
  trial, Lite and Pro. Rules stay in the visitor's browser.

## 2026-12-22: the learning section, Telegram alerts, visitor count

- **Chart school** (`#/learn`) now starts with **11 short lessons** (one idea and one moving drawing per step, a build-a-candle
  toy, a risk slider, a question at the end, saved progress). Free: the first 5 (candles, trend,
  support and resistance, turning candles, staying safe). Trial, Lite and Pro: all 11.
- **Practice** (`#/learn/practice`, `GET /api/practice`): "Up or down next?" on a random moment of a coin's real history.
  Hints are worked out only from candles before that moment. Free: BTC and ETH.
- **Live chart** starts with only candle patterns and support / resistance on; the other layers are one tap away. The word
  list and the pattern library moved to **Dictionary** (`#/learn/words`).
- **Alerts on Telegram** (`backend/flowradar/tgalerts.py`, `/api/telegram`): a signed-in visitor connects a chat with a
  one-time link; the server then checks their alerts every 5 s, also while FlowRadar is closed, within the same plan
  limits. Daily summary at 03:00 UTC (8:30 in India), can be turned off. Needs `TELEGRAM_BOT_TOKEN` and accounts; without
  them the page shows nothing about it. Only one server may run with the same bot token.
- **Visitors** on the owner page (`GET /api/visits`): people, new accounts, trials and payments per day. No cookies; today's
  one-way hashes are deleted when the day ends.

## 2026-12-22: one month free

- **Free trial is now 1 month** (`TRIAL_DAYS`, default 30, was 3): every paid feature, no payment, once per account and
  email (a deleted account can't claim it again), and it ends by itself to the free view; nothing renews or is charged.
  A server still on the old 3-day value (from `.env.example` or the owner page) switches to 30 once at start-up
  (`trial_month_v1` in `business.json`); a length the owner picks after that stays.
- **Pricing and app say "1 month free"**: a line at the top of Pricing, the trial card ($0 / 1 month, everything in
  Pro), trial buttons, the top-bar chip, paywalls, Terms and the static /pricing page.
- **Shared mobile networks**: with accounts on, up to 5 trials a day from one network address (one per account still
  applies); without accounts it stays 2 per network in 30 days.

## 2026-12-19: alerts, liquidation map, several charts on one screen

- **Alerts** (`#/alerts`, also from the bell): price goes above / below a level, price moves N% within 15 minutes,
  a whale trade of at least $X, a liquidation of at least $X (longs or shorts), and heavy buying or selling on the
  5-minute order flow. On any coin; Free 1 alert on BTC/ETH, Lite 5, Pro and the trial 20. Rules are saved in the
  browser and checked every 5 s while FlowRadar is open (`GET /api/alerts/feed?symbols=&since=`: price, 5-min signal,
  whale trades and real liquidations for just those coins). A closed app does not check them yet (no push service).
- **Liquidation map** (`#/liquidations/BTCUSDT`, `GET /api/liqmap/{symbol}?range=1d|3d|7d`): an ESTIMATED heatmap of
  where leveraged positions would be liquidated, built from Binance open interest history and candles (OKX when
  Binance refuses the server), with an assumed leverage mix (30% 10x, 30% 25x, 25% 50x, 15% 100x); levels price has
  traded through are removed. Real liquidations from Binance's force-order stream and OKX's channel are drawn as dots.
  The page says plainly which part is an estimate. BTC/ETH free, every coin in Lite and Pro.
- **Charts** (`#/charts`): 1, 2 or 4 live candle charts on one screen, each its own coin, market and timeframe,
  saved in the browser. Free: 2 charts on BTC/ETH. Lite and Pro: 4 charts, every coin.
- Phones and the app keep the five tabs; Charts, Liquidation map and Alerts are under More.

## 2026-12-19: ready for app stores

- **Android 16 (API level 36)**: the app moves to Capacitor 8 (compile and target SDK 36, min SDK 24, AGP 8.13,
  Gradle 8.14.3, Java 21). Google Play has required API 36 for new apps and updates since 31 Aug 2026. Inside the app
  the top bar, bell panel and full-screen heatmap keep clear of the status bar now that Android draws edge to edge.
- **Signed AAB for stores**: with the four signing secrets, `android.yml` builds a signed `FlowRadar.aab` next to the
  APK (kept as a run artifact, not on the public release page). Signing moved into Gradle (`FR_KEYSTORE_*` env vars).
  Pull requests that touch `mobile/` now build the app to check it compiles; nothing is published from them.
- **Delete my account** on Your account (`POST /api/user/delete`, password asked again): removes the account, every
  sign-in, pending codes and linked-license rows. A license key keeps working where it is saved.
- Privacy policy covers optional accounts and deletion; new public page `/delete-account` for store forms.
- `mobile/store/`: listing text, icon, feature graphic, phone screenshots and the step-by-step store guide.

## 2026-12-18: top traders to follow

- **Top traders to follow** (`#/whales/traders`): the most profitable accounts worth $250K+ on Hyperliquid, where
  every account is public. List from Hyperliquid's leaderboard (every 15 min); each trader's card shows account value,
  profit and return over 7 days, 30 days and all time, win rate from their real fills (a trade counts when the position
  goes back to zero, fees included), worst drop in 30 days (trading profit only), open positions with entry, leverage,
  stop / take-profit orders and liquidation price, latest closed trades and fills (`hltraders.py`).
- **Follow and alerts:** positions of the top 25 and of every followed trader are read every 20 seconds; each change
  (opened, added, cut, closed, flipped) is an in-app alert with sound / desktop notification for the traders you follow.
- **Copy** puts a position's details (side, coin, entry, leverage, stop, take profit, liquidation, trader) on the
  clipboard, with links to the coin on Binance and Hyperliquid. Users place the trade themselves; nothing trades by itself.
- Free: full cards for the top 5 and following 1 trader. Pro: every card and any address. Alerts plan: follow 20.
- `/api/traders`, `/api/traders/{address}`, `/api/traders/moves`; `TOP_TRADERS_ENABLED`, `HL_INFO_URL`, `HL_BOARD_URL`.
  `tools/hl_live_check.py` reads the real Hyperliquid data through the same code.

## 2026-12-18: big traders and live big-money flow

- **Big traders board** (`#/whales/bigtraders`): for each coin, Binance USD-M futures top traders' long share by
  position size and by accounts, all traders' long share, the gap between big traders and the crowd, 1h and 24h change
  and a 24-hour line. Server reads `/futures/data/*` every 5 minutes (`bigtraders.py`). Where Binance refuses the
  server (HTTP 451), the visitor's browser reads the same public endpoints directly. BTC and ETH free, other coins Pro.
- **Live big-money flow** on that tab and on the dashboard: each dot is one real big trade from the whale stream,
  buys flowing into a coin and sells flowing out. It never shows money moving coin to coin, because exchange data
  cannot show that. Live / last-update badge, and a plain offline or empty message instead of numbers.
  New `/api/flow`, `/api/bigtraders` and WS op `flow` (also in `/api/poll`).

## 2026-12-17: price history backups

- **Signals, strategies and charts no longer stop when Binance refuses the server** (HTTP 418/429 on shared cloud
  addresses). `candles.py` tries Binance, then OKX, then Gate.io, then Coinbase (USD pairs), one row format for all.
- Backups do not say how much of a candle was bought at market. The server records that split itself from the live
  trades every hour and uses it; for older backup candles the buyers-versus-sellers check is skipped and the signal
  says so. The Signals page and charts show where the history came from.
- One coin failing no longer stops the others, and the "Binance busy" case no longer leaves the page silently empty.

## 2026-12-17: search engines and live signals

1. **Live signals** (`#/signals`): breakouts, breakdowns, zone bounces and rejections, and fair value gap retests on the
   top coins, each with entry, stop-loss, two targets, reasons and the measured win rate of the same setup (target 1
   before the stop within 48 hours, stop first if both in one candle). Spot big movers with each coin's own history.
   Copy button; nothing trades by itself. Android app banner on phone browsers (hidden inside the app).
2. **Crawlable pages.** Pages are written in `web/seo/*.md` and built by `scripts/seo-pages.mjs` into plain HTML that
   needs no JavaScript: 6 topic pages (700-1,000 words, screenshot, FAQ), `/learn` with 6 guides (1,000-1,500 words,
   author and "Last updated"), `/pricing`, `/about`, `/terms`, `/privacy`, `/whales`. The home page HTML carries
   ~630 words the app shows below the scanner. The build fails on long or duplicate titles and descriptions, short
   pages, missing images and broken links.
3. **Live numbers only.** `/pricing` plan cards and the WebApplication offers are filled in by the server from the
   live plans; `/whales` shows the same delayed free preview as the app.
4. **Structured data.** Organization, WebSite and WebApplication on home; BreadcrumbList on every subpage; FAQPage
   from the questions shown on the page; Article on guides. Checked by a JSON-LD processor in `seo.test.mjs`.
5. **Crawl and cache.** Trailing slashes 301 to one address. Public pages, robots.txt and sitemap.xml send
   `public, max-age=300, s-maxage=3600`; `/api/`, `/ws` and `/ingest/` send `private, no-store`. sitemap.xml is
   `application/xml` with each page's own "updated" date. Screenshots in 640/960/1280 widths. A tab left open
   across a deploy reloads once instead of failing to load new files.

## 2026-12-16: trust and clarity pass

1. **Bot history and an honest "best bot".** Open paper trades are saved and restored; closed trades stay append-only.
   "Tracking since <date>" on the Arena and Master Trader. A bot is ranked or called best only with
   `MIN_TRADES_FOR_RANKING = 20` closed trades and a total above zero; others show "Warming up: N of 20 trades".
2. **Numbers that agree.** One status pill (Live / Live, 2s updates / Connecting / Reconnecting). Every price change
   says its window (24h or Today (UTC)). 15m and 1h are backfilled from Binance klines after a restart, or say
   "Collecting, N of 60 min". Order-book buyers vs sellers averaged over 10 s. One whale-trade size per coin,
   labelled apart from big orders. Live trades strictly newest first. "(light mode)" removed.
3. **Free previews.** Whales: last 5 whale trades, 15 minutes late. Forex: prices 15 minutes late, order flow behind
   one "Unlock with Pro" card. Both enforced by the server (`FREE_PREVIEW_DELAY_MIN = 15`). Scanner upgrade note once.
4. **Demo first.** The Trade page and coin Trade box always open on Demo money; Real money is greyed out while it is off.
5. **Support address and legal pages.** `SUPPORT_EMAIL` (default support@flowradar.dpdns.org) everywhere; the build fails
   if a Gmail address ships. New #/privacy and #/refunds draft pages.
6. **First-visit tour.** Four skippable steps, keyboard and screen-reader friendly; "Show the tour again" in Help.
7. **Watchlist.** Stars on coin rows and coin pages, starred first, "My coins" filter, alerts for starred coins only.
8. **Pricing words.** What you get without a plan, what the trial needs, and a three-question FAQ. No price or plan changed.
9. **Safer Android download.** Release signing when the owner adds a key, SHA-256, version and size on the new #/app page.

