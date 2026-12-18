---
title: Crypto Whale Alerts: Big Trades on Binance, Live
description: Live whale trades on Binance: single trades far bigger than normal for each coin, with side, size and price, plus sound and desktop alerts.
h1: Crypto whale alerts, the moment they happen
nav: Whale alerts
kind: topic
updated: 2026-12-18
lede: A whale trade is one single trade far bigger than normal for that coin. FlowRadar spots them on Binance as they print and can alert you straight away.
cta_url: /#/whales
cta_text: Open the live whale feed
related: /whales, /crypto-order-flow, /learn/how-to-track-crypto-whales
---
## What counts as a whale trade

There is no single dollar amount that makes a trade a whale. $200,000 is a normal trade on Bitcoin and an enormous one on a small coin. FlowRadar therefore sets the whale size separately for every coin, as a fixed share of that coin's 24 hour trading volume, with a floor so tiny coins do not flood the feed and a cap so the biggest coins still show their large trades. The current whale size for a coin is shown at the top of its page.

A whale trade is a single aggressive trade at or above that size: someone bought or sold at market, all at once. That is different from a big resting order in the order book, which FlowRadar tracks separately as a big order, with whether it was placed, filled or pulled.

![The FlowRadar whale feed: a table of big trades with time, coin, market, side, size and price](/shots/whales-live.webp 1280x800)
The live whale feed on 18 December 2026, with the 15 minute whale buy and sell totals above the table.

## How to read the whale feed, step by step

1. **Choose what to show.** Filter by spot or futures, by buys or sells, by minimum size, or search for one coin.
2. **Read each row.** Every row has the time, the coin, the market, whether it was a market buy or a market sell, its size in dollars and the price.
3. **Look at the running total.** Above the table you see the total whale buying and whale selling for the last 15 minutes, for the trades that match your filters. One trade means little; a one-sided total means more.
4. **Turn on alerts.** In the alert settings you can choose a message, a sound, or a desktop notification when the tab is hidden, for every coin or only the coins you starred.
5. **Open the coin.** Click a row to see where the whale trade hit the order book heatmap, and whether price held or reversed after it.

## A worked example

> This is an example to show how to read the feed, not a real trade.
> Three market buys of $400k to $600k print on one coin within two minutes, and its 15 minute whale total turns strongly positive. On the coin page, the trades land right on a bright band of resting sell orders, which shrinks after each one.
> That reads as a large buyer deliberately taking out a wall of sellers. If price then holds above the old wall, the buying had follow-through. If price falls back under it within minutes, the whale was likely closing a short or was simply absorbed.

## Common mistakes

- **Treating one whale trade as a signal.** A single big buy can be a short being closed, a hedge, or one side of an arbitrage. Look for several trades on the same side.
- **Ignoring the other side.** Whale buys mean less if whale sells on the same coin are just as large. Use the buy and sell totals.
- **Forgetting other exchanges.** FlowRadar sees Binance. A whale on another exchange will not appear here.
- **Reacting to stale trades.** On the free preview, whale trades are at least 15 minutes old. Use them to learn, not to time entries.

## When whale alerts fail

Big players often split orders into many small trades precisely so they do not show up as whales. Those trades still count in the order flow totals but not in the whale feed, so check net flow as well. Whale trades can also cluster at the end of a move, when large traders take profit. A burst of whale buying right at a fresh high can mean sellers are being handed what they wanted.

## Questions

### What counts as a whale trade?

A single trade at or above that coin's whale size, which FlowRadar sets from the coin's daily trading volume. The current size is shown on each coin page.

### Can I get whale alerts on my phone or desktop?

Yes, in the browser: a message on screen, a sound, or a desktop notification when the tab is in the background. You can limit alerts to the coins you starred.

### Is the whale feed free?

Free visitors see the last few whale trades with a 15 minute delay. The live feed and alerts are in the paid plans, and the free trial includes them.

### What is the difference between a whale trade and a big order?

A whale trade already happened: someone bought or sold at market. A big order is waiting in the order book and can still be filled or pulled.

### Do whales always move the price?

No. A big trade can be fully absorbed by resting orders on the other side. Check the heatmap to see whether the orders it hit were refilled.

### Which exchanges are covered?

Binance, from its public live trade feed. Trades on other exchanges are not included.
