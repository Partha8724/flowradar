---
title: How to Read an Order Book Heatmap (Crypto Guide)
description: Learn to read an order book heatmap: bright bands, thin zones, absorption, pulled orders and how trades interact with resting liquidity.
h1: How to read an order book heatmap
nav: How to read an order book heatmap
kind: guide
updated: 2026-12-17
published: 2026-12-17
lede: An order book heatmap shows where limit orders were waiting at every price over time: bright bands are large resting orders and dark areas are thin. You read it by watching what happens when price and trades reach those bands: filled, refilled or pulled.
cta_url: /#/coin/spot/BTCUSDT
cta_text: Open the live BTC heatmap
related: /order-book-heatmap, /learn/what-is-order-flow-trading, /learn/how-to-track-crypto-whales
---
## What you are looking at

A heatmap has three things on it. The horizontal axis is time, with the newest data on the right. The vertical axis is price. The colour at each point shows how much money was waiting in the order book at that price at that moment: the brighter, the more.

On top of the colours you usually see the price line and the trades. On FlowRadar, market buys and market sells appear as bubbles sized by their dollar value, so you can see trades hitting the orders that are waiting.

Bids, the buy orders, sit below the price. Asks, the sell orders, sit above it. As price moves, the bands it reaches either get used up by trades, stay in place, or vanish.

## The four things to look for

### 1. Bright bands that stay

A long, bright, horizontal band is a large order, or many orders, sitting at one price for a long time. These are the levels where price is most likely to slow down, because the orders there must be filled before price can pass. A bright bid band under the price acts like a floor; a bright ask band above it acts like a ceiling.

### 2. Thin areas

Dark areas have little waiting. When price enters a thin area, a small amount of aggressive trading can move it a long way, so moves through thin areas are often fast.

### 3. Bands that get eaten

When trade bubbles land on a band and the band gets smaller, the order is being filled. If the band disappears and price moves through, the level broke for a real reason: someone traded through it.

### 4. Bands that vanish before price arrives

When a band disappears with no trades hitting it, the orders were cancelled. A large order that is always pulled just before price arrives was probably never meant to be filled. It may have been placed to make others think there was support or resistance.

## Absorption and refills

One of the most useful patterns is a band that refills. Aggressive sellers hit a bid band, it shrinks, and then it grows back straight away, again and again. Someone is adding orders at that price as fast as they are filled. This is called absorption: a large participant is happy to take everything sellers will give at that level.

Absorption shows up as a mismatch between flow and price. Delta is strongly negative, but price does not fall. Once the sellers run out, price often moves away from the level. If the refilling stops and the band is used up, the level usually breaks quickly.

## Step-by-step: reading the FlowRadar heatmap

1. **Open a coin page.** Bitcoin and Ethereum are free and the best to learn on.
2. **Start wide.** Choose a wide range, such as ±2%, and a long zoom, such as 15 minutes. Note the brightest bands that have stayed the longest. These are your main levels.
3. **Go tight for detail.** Switch to ±0.25% and 1 to 5 minutes to watch what happens near the price.
4. **Leave Real orders only on.** FlowRadar only draws a large amount bright once it has stayed at the same price for 10 seconds, so orders that flash in and out do not clutter the picture.
5. **Watch the bubbles.** See whether trades are hitting a band, and whether the band shrinks, refills or disappears.
6. **Check the flow windows.** The 1 minute and 5 minute net flow on the same page tells you whether buyers or sellers are pushing.

## A worked example

> This is an example to show the reasoning, not a real trade.

Price has been rising and is approaching a bright ask band that has stayed in place for twenty minutes. As price arrives, large buy bubbles start landing on the band. The band shrinks, then refills twice, while 1 minute net flow stays strongly positive. On the third push the band does not refill, it disappears under the trades, and price moves quickly into the dark area above.

Reading: a seller was defending the level and absorbing buyers. When that seller stopped refilling, the buyers used up what was left, and price ran through the thin zone above. If instead the buy bubbles had stopped and net flow had turned negative while the band held, the seller would have won and price would likely have turned down.

## Settings that change what you see

- **Price range.** Tight ranges show the orders that matter in the next few minutes. Wide ranges show the large, slow levels. A band that looks huge at ±0.1% can be minor at ±2%.
- **Time zoom.** Short zooms show reactions in detail. Long zooms show which levels lasted.
- **Order size.** Compare a band's dollar size with the coin's big order size shown at the top of the coin page. On small coins a modest order can look bright.

## Common mistakes

- **Treating every band as a wall.** Orders can be cancelled at any moment. A band is interest, not a promise.
- **Ignoring how the band behaves.** Filled, refilled and pulled all look like "the band got smaller" at a glance. Watch the trades to tell them apart.
- **Using only one range.** Always check a wide view before zooming in.
- **Forgetting other venues.** The heatmap shows one exchange's visible book. Large traders can hold orders elsewhere.

## Limits of the heatmap

The heatmap shows only visible orders on one exchange. Some orders show only part of their size. Market makers move orders constantly, and fast news can sweep through every level at once. Use the heatmap to see where liquidity is and how it behaves, together with order flow and your own risk limits.

## Questions

### What do the colours on a heatmap mean?

Brighter colours mean more money waiting in the order book at that price. Dark areas mean little is waiting.

### Are big orders on the heatmap real?

They were really in the book, but they can be cancelled before they are filled. Watching whether trades fill them tells you how real they were.

### What is absorption on a heatmap?

A band that keeps refilling as aggressive orders hit it. A large participant is taking everything at that price.

### Which settings should a beginner use?

Start with Bitcoin, a ±0.5% range, a 5 minute zoom and Real orders only switched on.

> FlowRadar is a data and software tool, not financial advice. Crypto trading is risky and you can lose money.
