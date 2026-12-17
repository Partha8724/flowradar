---
title: What Is Order Flow Trading? A Plain-English Guide
description: Order flow trading means reading the buy and sell orders behind a price move. Learn market vs limit orders, delta, the book, and its limits.
h1: What is order flow trading?
nav: What is order flow trading?
kind: guide
updated: 2026-12-17
published: 2026-12-17
lede: Order flow trading means making decisions from the orders behind a price move: who bought or sold at market, and where limit orders are waiting. Instead of guessing from the chart alone, you look at the money that actually moved the price.
cta_url: /#/
cta_text: See live order flow
related: /crypto-order-flow, /learn/cumulative-volume-delta-explained, /learn/how-to-read-an-order-book-heatmap
---
## The two kinds of orders

Every market is built from two kinds of orders, and order flow is about the difference between them.

A **limit order** says: I will buy (or sell) at this price or better, and I am willing to wait. Limit orders sit in the order book until someone trades with them or until they are cancelled. Buy limit orders below the price are called bids; sell limit orders above the price are called asks.

A **market order** says: I want to trade now, at whatever price is available. A market buy takes the cheapest ask; a market sell takes the highest bid. If the order is big, it can take several price levels in one go.

Trades only happen when a market order meets a limit order. The limit order was passive, waiting. The market order was aggressive, in a hurry. Order flow trading pays close attention to the aggressive side, because it shows who is willing to pay to get in or out right now.

## Why aggressive orders move price

Imagine the best ask is 100, with 2 coins waiting, and the next ask is 101 with 5 coins. A trader sends a market buy for 4 coins. The first 2 fill at 100, the rest at 101, and the last traded price is now 101. The buyer moved the price up by using up the sellers at 100.

That is the basic mechanism. Price rises when aggressive buyers use up the asks faster than new sellers arrive, and falls when aggressive sellers use up the bids. If aggressive buying is heavy but price does not rise, someone is refilling the asks: a seller is absorbing the buyers. That situation, called absorption, is one of the most useful things order flow can show.

## The main order flow measures

### Buy and sell volume

Each trade is labelled by its aggressive side. Adding up the dollars of market buys and market sells over a window, such as 5 minutes, gives buy volume and sell volume. FlowRadar shows these in US dollars so you can compare coins with very different prices.

### Delta and net flow

Delta is buy volume minus sell volume. Positive delta means buyers were more aggressive in that window; negative means sellers were. FlowRadar calls the dollar delta net flow and shows it for 1 minute, 5 minutes, 15 minutes and 1 hour.

### Cumulative delta (CVD)

Adding delta up over time gives cumulative volume delta. Plotted under the price, it shows whether the running balance of aggressive buying and selling is rising with price, falling with it, or disagreeing with it. The [CVD guide](/learn/cumulative-volume-delta-explained) covers this in detail.

### The order book and heatmap

The order book shows the limit orders waiting at each price right now. A heatmap records the book over time, so you can see where large orders stayed, and whether they were filled or cancelled when price arrived. See [how to read an order book heatmap](/learn/how-to-read-an-order-book-heatmap).

### Large trades

Single trades far bigger than normal for a market, often called whale trades, show when a large participant acted all at once. See [how to track crypto whales](/learn/how-to-track-crypto-whales).

## Putting it together: four common situations

> These are examples to show the reasoning, not trading advice.

1. **Continuation.** Price breaks above a level, buy volume is well above normal, delta is strongly positive and the ask band at the level is filled. Buyers did the work, and the sellers in the way are gone.
2. **Absorption.** Delta is strongly negative for several minutes but price holds above a bright bid band that keeps refilling. Sellers are hitting a buyer who is happy to take everything at that price.
3. **Exhaustion.** After a long rise, a final burst of very heavy buying prints right at the high, then buying dries up and delta turns negative. The last buyers arrived and nobody followed.
4. **Divergence.** Price makes a new high but cumulative delta does not. The new high was made on weaker aggressive buying than the last one.

None of these is a guarantee. They are ways of describing who is in control, which you then combine with price levels and your own risk rules.

## How to start reading order flow

1. **Pick one liquid market.** Bitcoin or Ethereum are good to learn on: they are busy, and on FlowRadar they are free to watch live.
2. **Watch without trading.** Spend a few sessions just matching what you see in the flow to what price does next. Note when heavy flow moved price and when it did not.
3. **Use two time windows.** A short window for timing (1 or 5 minutes) and a longer one for context (15 minutes or 1 hour).
4. **Mark the big levels.** Before the session, look at the heatmap with a wide range and note where large orders have stayed for a long time.
5. **Write down what you expected.** Before price reaches a level, write what you think will happen and why. This is how you find out whether your reading is any good.

## Where order flow comes from in crypto

Crypto exchanges publish every trade and their order book in public live feeds, with each trade marked as a buy or a sell. That makes crypto one of the easiest markets to read order flow in. FlowRadar reads Binance's public feeds and does the adding up itself.

Spot forex is different, because it has no central exchange. Forex platforms usually show tick volume, which counts price changes rather than money. That is why FlowRadar's [gold order flow](/gold-order-flow) puts MT5 prices next to real exchange flow from Binance.

## The limits of order flow

- **It describes the present.** It shows what traders did, not what they will do next.
- **It sees one venue at a time.** Binance is large, but trading also happens on other exchanges and in derivatives.
- **Patient traders hide.** A big buyer using limit orders, or splitting an order into small pieces, may not show up as aggressive buying at all.
- **Orders can be pulled.** A large order in the book can be cancelled the moment before price reaches it.
- **News beats everything.** A surprise announcement can overwhelm any reading in seconds.

Order flow is best used as evidence next to price, levels and risk management, not as a standalone signal.

## Questions

### Is order flow trading profitable?

It can help you understand a market better, but it does not guarantee profits. Many traders who read order flow still lose money. Test your reading before risking money.

### What is the difference between order flow and volume?

Volume counts all trades. Order flow splits them by which side was aggressive, so you can see whether buyers or sellers were in a hurry.

### Do I need expensive software to read order flow?

Not for crypto. Exchanges publish the data for free, and tools such as FlowRadar add it up for you. Bitcoin and Ethereum are free to watch live on FlowRadar.

### Which time window is best?

There is no best window. Many traders use a short window such as 1 or 5 minutes for timing and a longer one such as 1 hour for direction.

> FlowRadar is a data and software tool, not financial advice. Crypto trading is risky and you can lose money.
