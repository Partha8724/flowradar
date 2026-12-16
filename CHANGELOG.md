# Changelog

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

