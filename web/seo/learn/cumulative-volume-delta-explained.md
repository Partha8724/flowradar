---
title: Cumulative Volume Delta (CVD) Explained for Crypto
description: Cumulative volume delta (CVD) explained: how delta and CVD are calculated, how to read divergences and absorption, and where CVD misleads.
h1: Cumulative volume delta (CVD) explained
nav: CVD explained
kind: guide
updated: 2026-12-17
published: 2026-12-17
lede: Cumulative volume delta (CVD) is the running total of market buys minus market sells. It shows whether aggressive buyers or sellers have been in control over time, and whether that agrees with what price is doing.
cta_url: /#/coin/spot/BTCUSDT
cta_text: See live CVD for Bitcoin
related: /bitcoin-buy-sell-pressure, /learn/what-is-order-flow-trading, /learn/bitcoin-buy-sell-pressure-indicator
---
## Delta first

Every trade has an aggressive side: the trader who sent a market order. If that trader bought, the trade is a buy; if they sold, it is a sell. Delta is the volume of market buys minus the volume of market sells over some stretch of time.

> Example numbers, not real data: in one minute, market buys total 120 BTC and market sells total 90 BTC. Delta for that minute is +30 BTC. If the next minute has 70 bought and 100 sold, delta is −30 BTC.

Delta can be counted in coins or in dollars. FlowRadar shows it in dollars (net flow), so coins with very different prices can be compared.

## From delta to CVD

Cumulative volume delta adds up delta over time. Starting from zero at some point, each new trade adds its size if it was a buy and subtracts it if it was a sell. Using the example above, CVD would go from 0 to +30, then back to 0.

The level of CVD depends on where you start counting, so the number itself means little. What matters is its direction and how it moves compared with price.

## How to read CVD with price

### When they agree

Price rising with CVD rising means aggressive buyers are driving the move. Price falling with CVD falling means aggressive sellers are. This is the normal case and it tells you the move has participation.

### When they disagree: divergence

- **Price makes a higher high, CVD makes a lower high.** The new high came with less aggressive buying than the last one. Buyers may be tiring.
- **Price makes a lower low, CVD makes a higher low.** The new low came with less aggressive selling. Sellers may be tiring.

Divergence is a warning, not a turning signal. Price can keep going on weaker flow for a long time.

### When CVD moves and price does not: absorption

If CVD falls steeply but price stays flat, sellers are hitting the bids hard and someone is buying everything they sell. A passive buyer is absorbing them. The same thing in reverse, with CVD rising and price flat, means a passive seller is absorbing buyers. Check the order book heatmap: you will often see a band at that price that keeps refilling.

### When price moves and CVD does not

If price rises with flat CVD, the move is not being driven by aggressive buyers. It might be sellers stepping away, so the asks thin out and price drifts up. Such moves can reverse easily once sellers return.

## Step-by-step: reading CVD on FlowRadar

1. **Open a coin page.** Bitcoin and Ethereum are free.
2. **Find the CVD chart.** It shows price on top and cumulative volume delta underneath for the last 15 minutes.
3. **Compare the shapes.** Do the two lines rise and fall together? Mark any place where price makes a new high or low and CVD does not.
4. **Check the windows.** The 1 minute and 5 minute net flow cards above show the same information as numbers.
5. **Check the book.** If CVD and price disagree, look at the heatmap for a refilling band that would explain absorption.

## A worked example

> This is an example to show the reasoning, not a real trade.

Bitcoin pushes to a new high for the session. On the CVD chart, the first push came with a steep rise in CVD. The second push, to a slightly higher price, comes with CVD barely moving. On the heatmap, a bright ask band sits just above the new high and refills each time it is hit.

Reading: the second high was made with far less aggressive buying than the first, and a seller is absorbing what buying there is. The move is weakening. That does not mean price must fall; buyers could return in force and take out the band. But a trader already long might tighten their stop, and a trader thinking of buying here would want to see CVD turn up strongly first.

## How traders use CVD in practice

Most traders use CVD as a filter rather than a trigger. Before acting on a breakout, they check that CVD broke out too, so the move has aggressive buying behind it. Before fading a move, they look for a divergence or for absorption at a level they already marked on the heatmap. And when they are in a trade, a sharp turn in CVD against them is a reason to look again at their stop. In each case CVD answers one question: is the money behind this move growing or shrinking? The decision still comes from price levels and a plan for risk.

## CVD on spot and futures

CVD can be calculated for spot markets and futures markets separately, and they can tell different stories. Futures allow leverage and shorting, so futures CVD often moves more sharply. When spot CVD rises while futures CVD falls, spot buyers are buying while futures traders are selling or shorting. Comparing them shows who is behind a move, if both are available.

## Where CVD misleads

- **Starting point.** CVD's level depends on where counting started. Compare its direction and shape, not its value.
- **One exchange only.** CVD from one exchange shows that exchange's aggressive trading. Other venues can tell a different story.
- **Hidden buyers and sellers.** Patient traders using limit orders do not appear in delta at all. Big accumulation can happen with flat CVD.
- **Short windows are noisy.** A single large trade can swing a 1 minute CVD sharply.
- **Divergences can last.** Price can make several higher highs on falling CVD before anything happens.

## Questions

### What does CVD stand for?

Cumulative volume delta: the running total of market buy volume minus market sell volume.

### Is a rising CVD bullish?

It means aggressive buyers have been in control over that period. Whether price follows depends on the sellers in the order book.

### What is a CVD divergence?

When price makes a new high or low but CVD does not, meaning the new extreme came with less aggressive trading than the last one.

### Where can I see CVD for free?

On FlowRadar, the Bitcoin and Ethereum coin pages show live CVD under price for free, with no account.

> FlowRadar is a data and software tool, not financial advice. Crypto trading is risky and you can lose money.
