---
title: Bitcoin Buy and Sell Pressure Indicator: How It Works
description: How a Bitcoin buy and sell pressure indicator works: taker buys vs sells, net flow, buy share, volume vs normal, the book balance, and pitfalls.
h1: The Bitcoin buy and sell pressure indicator
nav: BTC buy and sell pressure indicator
kind: guide
updated: 2026-12-17
published: 2026-12-17
lede: A buy and sell pressure indicator for Bitcoin counts how many dollars were bought with market orders and how many were sold, over a chosen window. The gap between them, and how it compares with normal volume, shows which side is in a hurry right now.
cta_url: /#/coin/spot/BTCUSDT
cta_text: See live BTC buy and sell pressure
related: /bitcoin-buy-sell-pressure, /learn/cumulative-volume-delta-explained, /learn/what-is-order-flow-trading
---
## What the indicator measures

Exchanges mark every trade with its aggressive side, called the taker. A taker buy is someone who bought at market; a taker sell is someone who sold at market. Buy pressure is the total of taker buys; sell pressure is the total of taker sells.

From those two numbers come the readings you will see on most buy and sell pressure tools:

- **Bought and sold in dollars.** The raw totals for the window.
- **Net flow.** Dollars bought minus dollars sold. Positive means buyers were more aggressive.
- **Buy share.** Dollars bought as a share of all volume in the window. 50% is balanced.
- **Volume compared with normal.** The window's volume divided by the usual volume for that length of time. It tells you whether the reading comes from a busy or a quiet market.

FlowRadar calculates all four for Bitcoin from every trade on Binance, for 1 minute, 5 minutes, 15 minutes and 1 hour.

## How it differs from other indicators

Most popular indicators, such as moving averages or RSI, are calculated from price alone. They tell you what price did. A pressure indicator is calculated from the trades themselves, so it tells you who was pushing. That makes it useful for questions price cannot answer: is this breakout backed by real buying? Is this drop sellers dumping, or buyers stepping away?

The order book is a separate measure. **Book balance** compares the money waiting to buy near the price with the money waiting to sell. It shows intent, while pressure shows action. FlowRadar averages the book balance over 10 seconds so it does not flicker with every order change.

## How to read it

### Read the window that fits your trade

Short windows react quickly and are useful for timing. Long windows are slower and show the money behind the bigger move. A scalper might watch 1 minute and 5 minutes; a swing trader might care more about 15 minutes and 1 hour.

### Use dollars and volume, not just the percentage

60% buying sounds strong, but in a quiet minute it might be a few hundred thousand dollars. 54% buying on three times normal volume can be far more money. Always read net flow and volume compared with normal alongside the buy share.

### Compare with price

- **Pressure up, price up:** buyers are moving price. The move has participation.
- **Pressure up, price flat:** a seller is absorbing the buyers. Look at the heatmap for a refilling ask band.
- **Pressure flat, price up:** price is drifting up without aggressive buying, often because sellers stepped away.
- **Pressure up, price down:** unusual and worth a closer look: often a large sell is happening in another market, such as futures.

## Step-by-step: on FlowRadar

1. **Open the Bitcoin page.** It is free and needs no account.
2. **Read the four window cards.** Each shows net flow, the bought versus sold bar, dollars and BTC bought and sold, volume compared with normal and whale buys and sells.
3. **Read the tags.** Buying or Selling means the flow clearly leans one way; Heavy buying or Heavy selling also needs volume well above normal.
4. **Look at the CVD chart.** It shows the running total of pressure under price for the last 15 minutes.
5. **Check the heatmap and book.** See whether the pressure is running into big resting orders.

## A worked example

> This is an example to show the reasoning, not a real trade.

Bitcoin drops 1.5% in ten minutes. The 5 minute window shows −$9M net flow with 38% buying on volume four times normal, and several whale sells. Then the 1 minute window turns neutral, while price sits on a bright bid band on the heatmap. A few minutes later, the 1 minute window shows buying again and the bid band is still there.

Reading: the drop was driven by aggressive selling on heavy volume. The selling then stopped at a level where buyers were waiting, and buyers started to step in. That suggests the sellers have finished for now. It does not mean the drop is over: if the 5 minute window turns negative again and the band is used up, the next leg down can be fast.

## Common pitfalls

- **Treating pressure as a forecast.** It measures what happened in the window. The next window can be completely different.
- **Reading one exchange as the whole market.** Bitcoin trades on many exchanges and in futures. Binance is the largest single venue but not all of it.
- **Missing patient traders.** Large buyers often use limit orders, which add to the book, not to buy pressure. Accumulation can look like neutral flow.
- **Over-reacting to 1 minute.** One large trade can swing a short window. Confirm with a longer one.
- **Ignoring fees and spread.** Even a correct reading has to beat trading costs to be worth acting on.

## Building your own rules

If you want to use pressure in a plan, write the rule down before you trade and test it. For example: only take a breakout long if 5 minute net flow is positive on at least twice normal volume, and the ask band at the level is filled rather than pulled. Then check, over many cases, how often that rule worked after fees. The [guide to testing a bot](/learn/how-to-test-a-trading-bot-before-using-real-money) explains how to test rules like this honestly.

## Questions

### What is a good buy and sell pressure reading?

There is no fixed good number. Strong readings combine clearly one-sided net flow with volume well above normal, ideally agreeing across two windows.

### Where does the Bitcoin pressure data come from?

On FlowRadar, from Binance's public live trade feed, where every trade is marked as a buy or a sell.

### What is the difference between buy pressure and the order book?

Buy pressure counts trades that already happened. The order book shows orders still waiting, which can be filled or cancelled.

### Is the indicator free?

Yes for Bitcoin and Ethereum on FlowRadar, live, with no account.

> FlowRadar is a data and software tool, not financial advice. Crypto trading is risky and you can lose money.
