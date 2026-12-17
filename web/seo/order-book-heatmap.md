---
title: Order Book Heatmap for Bitcoin and Altcoins, Live
description: A live order book heatmap for Binance coins: bright bands show where big buy and sell orders wait, with live trades drawn on top.
h1: Order book heatmap: see where orders are waiting
nav: Order book heatmap
kind: topic
updated: 2026-12-17
lede: An order book heatmap paints the orders waiting to buy and sell at every price, over time. Bright bands are big resting orders; dark areas are thin.
cta_url: /#/coin/spot/BTCUSDT
cta_text: Open the BTC heatmap
related: /crypto-order-flow, /bitcoin-buy-sell-pressure, /learn/how-to-read-an-order-book-heatmap
---
## What an order book heatmap shows

The order book is the list of limit orders waiting to be filled: bids below the price from people who want to buy, asks above it from people who want to sell. A normal order book only shows this moment. A heatmap keeps a record of it. Time runs from left to right, price runs from bottom to top, and the colour at each spot shows how much money was waiting at that price at that moment. Bright, long bands are large orders that stayed in place.

Price tends to slow down when it reaches a bright band, because the orders there have to be filled before it can pass. It tends to move quickly through dark areas, where little is waiting. Watching the bands over time shows you where support and resistance really are, and whether they are being filled, refilled or pulled.

FlowRadar builds the heatmap from Binance's live order book and draws the price line and the trades on top, so you can see a band get eaten by market orders, or disappear before price reaches it.

![The FlowRadar coin page with the money heatmap, order book and live trades for ETH](/shots/heatmap.webp 1280x800)
Example: the coin page with test data from a local test server, not live market numbers.

## How to read the FlowRadar heatmap, step by step

1. **Open a coin.** Each coin page has the money heatmap next to the grouped order book, the live trades and the four order flow windows.
2. **Set the price range.** The buttons from ±0.1% to ±5% choose how far above and below the price the heatmap shows. Tight ranges show the orders that matter for the next minutes; wide ranges show the big levels.
3. **Set the time zoom.** 1 minute to 15 minutes controls how much history is on screen. Press Live to follow the newest data.
4. **Keep Real orders only on.** With it on, a large amount is only drawn bright after it has stayed at the same price for 10 seconds. Orders that flash in and out are dimmed, so you see orders that were really there.
5. **Watch the trades.** Market buys and sells appear as bubbles sized by their dollar value, and large ones are labelled. When bubbles land on a band and the band shrinks, that order is being filled.

## A worked example

> This is an example to show how to read the screen, not a real trade.
> Price is falling towards a bright bid band that has stayed in place for several minutes. Sell bubbles hit it, the band thins out, then refills straight away, and the 1 minute flow turns from selling to neutral.
> The refill says a buyer keeps adding at that price: the level is being defended. If the band had disappeared a moment before price arrived instead, it was likely an order placed for show, and price would usually fall straight through the gap it left.

## Common mistakes

- **Trusting every bright band.** Large orders can be cancelled at any time. A band is only proof of interest until price reaches it.
- **Using one range for everything.** A wall that looks huge at ±0.1% can be minor at ±2%. Check more than one range.
- **Forgetting the trades.** A band that shrinks without trades hitting it was pulled, not filled. Those two mean very different things.
- **Reading a thin market like a deep one.** On small coins a modest order can look bright. Compare its dollar size with the coin's whale and big order sizes shown at the top of the page.

## When the heatmap fails

The heatmap shows one exchange's visible book. Large traders can hide size with orders that only show a small part, place orders on other exchanges, or move orders just before price reaches them. Fast news can sweep through every band at once. Use the heatmap to see where liquidity is and how it behaves, not as a promise that a level will hold.

## Questions

### What does a bright band on the heatmap mean?

Many orders were waiting at that price for a while. It often acts like a floor or a ceiling until it is filled or pulled.

### How is this different from a normal order book?

A normal order book shows only this second. The heatmap keeps the history, so you can see how long orders stayed and what happened when price reached them.

### What does Real orders only do?

It only draws a large order bright once it has stayed at the same price for 10 seconds, which hides orders that are placed and cancelled almost straight away.

### Which coins have a heatmap?

Coins with a full order book on the server. Bitcoin and Ethereum are free; the others are in the paid plans.

### Can big orders be fake?

They can be cancelled before they are filled, which is why the heatmap shows how long they stayed and whether trades actually filled them.

### Does the heatmap predict where price will go?

No. It shows where orders are waiting now and how they behaved. Orders can be added or removed at any moment.
