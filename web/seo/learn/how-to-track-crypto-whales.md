---
title: How to Track Crypto Whales on Binance, Step by Step
description: How to track crypto whales: what counts as a whale trade, big orders vs big trades, reading whale flow, alerts, and the traps to avoid.
h1: How to track crypto whales
nav: How to track crypto whales
kind: guide
updated: 2026-12-17
published: 2026-12-17
lede: To track crypto whales, watch for single trades far bigger than normal for each coin, and for large orders resting in the order book. Then look at what price does after them, because one big trade on its own tells you much less than a cluster on one side.
cta_url: /#/whales
cta_text: Open the live whale feed
related: /whale-alerts, /whales, /learn/how-to-read-an-order-book-heatmap
---
## What a whale is, in trading terms

A whale is a participant big enough that their trades stand out from everyone else's. On an exchange you cannot see who is trading, but you can see the trades and the orders. So in practice, tracking whales means tracking unusually large trades and unusually large orders.

There are two things to watch, and they mean different things:

- **Whale trades** are single aggressive trades far bigger than normal. They already happened: someone bought or sold at market, all at once.
- **Big orders** are large limit orders resting in the order book. They have not happened yet, and they can still be filled or cancelled.

## Why "big" has to depend on the coin

A $250,000 trade is routine on Bitcoin and enormous on a small coin. A fixed dollar threshold either floods you with Bitcoin trades or misses everything on smaller coins. A better rule sets the whale size per coin from its own trading volume.

FlowRadar does exactly that: each coin's whale size is a fixed share of its 24 hour volume, with a floor so tiny coins do not fill the feed, and a cap so the biggest coins still show their large trades. You can see each coin's current whale size and big order size at the top of its page.

## On-chain whales and exchange whales

People also say "whale tracking" for watching large wallet transfers on a blockchain, such as a big transfer into an exchange. That is useful context, but it is a different thing. A transfer is not a trade: coins moved to an exchange may be sold, used as collateral, or just stored. Exchange whale trades are the moment someone actually bought or sold. This guide covers exchange whales, which is what FlowRadar tracks.

## How to read whale trades

### Look for clusters, not single prints

One big buy can be a short being closed, a hedge, or one side of an arbitrage between two exchanges. Several big buys on the same coin within a few minutes, with few big sells, says much more. That is why FlowRadar shows running whale totals for buys and sells next to the feed.

### Check where they hit the book

Open the coin's heatmap and see where the whale trades landed. A whale buy that takes out a bright ask band and holds above it is very different from a whale buy that hits a band which refills straight away.

### Watch what price does next

The most honest test of a whale trade is the next few minutes. If price holds or continues in the whale's direction, the trade had follow-through. If price reverses quickly, the trade may have been the last of a move, or absorbed by someone bigger.

## How to read big orders

Big orders show intent, not action. Watch three things:

1. **How long they stay.** An order that has stayed at one price for many minutes is more meaningful than one that appeared seconds ago. FlowRadar's heatmap only draws large orders bright after they have stayed 10 seconds.
2. **What happens when price arrives.** Filled, refilled or pulled are three different stories.
3. **Whether they move.** An order that keeps moving away just before price reaches it was likely not meant to be filled.

## Step-by-step: tracking whales on FlowRadar

1. **Open the whale feed.** It lists each whale trade with time, coin, market, side, size and price.
2. **Filter.** Choose buys or sells, a minimum size, or search for one coin. The 15 minute totals follow your filters.
3. **Star your coins.** Add the coins you trade to your watchlist. The scanner can then show only those coins, and alerts can be limited to them.
4. **Turn on alerts.** Choose a message, a sound or a desktop notification for whale trades, for every coin or only your starred coins.
5. **Switch to big orders.** The big orders tab shows large resting orders being placed, filled and pulled.
6. **Click through to the coin.** See the whale trade on the heatmap and in the 1 minute and 5 minute order flow.

## A worked example

> This is an example to show the reasoning, not a real trade.

Over ten minutes, a mid-sized coin prints five whale buys and one whale sell. Its 15 minute whale totals show buying four times larger than selling. On the heatmap, the buys land on an ask band that shrinks each time and is finally used up, and price moves into the thin area above. The 5 minute net flow is strongly positive on volume three times normal.

Reading: a large buyer took out the sellers in their way, on heavy volume, and price followed. That is whale activity with follow-through. Compare it with a single $1M buy at the top of a fast rise, followed by flat flow and a band that refills: that is more often a large trader closing a position into strength.

## Traps to avoid

- **Treating a whale trade as a signal by itself.** You do not know the reason for the trade. It could be closing a position.
- **Ignoring the sell side.** Whale buys mean little if whale sells are just as large.
- **Chasing late.** By the time a cluster is obvious, much of the move may have happened.
- **Missing split orders.** Large traders often split orders into many small trades to stay hidden. Those count in net flow but not in the whale feed, so watch both.
- **Watching one exchange as if it were the whole market.** FlowRadar shows Binance. Whales on other exchanges will not appear.

## Questions

### What is the best way to track crypto whales?

Watch for whale trades and big resting orders on a busy exchange, look for clusters on one side, and check what price does after them. Alerts help you catch them as they happen.

### How big is a whale trade?

It depends on the coin. FlowRadar sets the size per coin from its daily volume, and shows the current size on each coin page.

### Can I get whale alerts for free?

Free visitors see the last few whale trades with a 15 minute delay. Live whale alerts are in the paid plans, and the free trial includes them.

### Do whales manipulate crypto prices?

Large traders can move thin markets and can place orders they never mean to fill. That is why it helps to watch how long orders stay and whether trades actually fill them.

> FlowRadar is a data and software tool, not financial advice. Crypto trading is risky and you can lose money.
