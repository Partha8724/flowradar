---
title: Live Crypto Order Flow Scanner for Every Coin | FlowRadar
description: See who is buying and who is selling on Binance right now: market buys vs market sells in USD over 1m, 5m, 15m and 1h for every coin, live.
h1: Live crypto order flow, for every coin
nav: Crypto order flow
kind: topic
updated: 2026-12-18
lede: Order flow is the money that hits the market right now. FlowRadar adds up every Binance trade per coin and shows the buying, the selling and the difference, live.
cta_url: /#/
cta_text: Open the live scanner
related: /bitcoin-buy-sell-pressure, /whale-alerts, /learn/what-is-order-flow-trading
---
## What order flow is, in plain words

Every trade has two sides: someone who was waiting in the order book, and someone who did not want to wait and hit the market. The person who hit the market is the aggressor. When aggressive buyers spend more than aggressive sellers, price usually has to rise to find enough sellers. When aggressive sellers dominate, price has to fall to find buyers.

Order flow is simply that money, counted. Instead of looking only at where the price went, you look at how much was bought with market orders, how much was sold with market orders, and which side is pushing harder right now.

FlowRadar reads every trade on Binance as it happens. For each coin it adds up the dollars bought and sold over four time windows (1 minute, 5 minutes, 15 minutes and 1 hour), the difference between them (net flow), the share of volume that was buying, and how the current volume compares with normal for that coin.

![The FlowRadar order flow scanner: money bought and sold in 5 minutes, the coins with the heaviest buying and selling, and the live coin table](/shots/scanner-live.webp 1280x800)
The live scanner on 18 December 2026 (5 minute window, popular coins). Numbers change every second.

## How to read the scanner, step by step

1. **Pick a time window.** 1 minute shows the fastest bursts; 1 hour shows the money behind the bigger move. Most people start with 5 minutes.
2. **Look at the totals first.** At the top you see all money bought and sold in that window across every coin, and the net flow. It tells you whether the whole market leans one way.
3. **Read the two lists.** Heaviest buying shows the coins where market buys most outweigh market sells; heaviest selling shows the opposite. Each row gives the net flow in dollars, volume compared with normal (for example ×3.5 means three and a half times the usual volume) and the share of volume that was buying.
4. **Check the tag.** A coin is tagged Buying or Selling when its flow clearly leans one way, and Heavy buying or Heavy selling only when it is very one-sided on volume well above normal. Otherwise it says Neutral.
5. **Open the coin.** Click any coin to see all four windows side by side, the order book heatmap, the live trades and the whale trades for that coin.

## A worked example

> This is an example to show how to read the numbers, not a real trade.
> Say a coin shows +$1.8M net flow over 5 minutes, 57% of volume buying and volume at ×4 normal. The 1 hour window is also positive. On the coin page, the heatmap shows a band of resting sell orders just above the price that is getting smaller as buyers trade into it.
> That combination says buyers are active, they are doing it on unusual volume, and they are eating through the sellers in their way. If the band is filled and the flow stays positive, the move has real money behind it. If the flow flips negative while the band holds, buyers ran out before the sellers did.

## Common mistakes

- **Reading one window alone.** A big 1 minute burst inside a falling 1 hour flow is often just a bounce. Compare at least two windows.
- **Ignoring volume.** 70% buying on tiny volume means little. Net flow in dollars and volume compared with normal matter more than the percentage.
- **Chasing after the move.** Heavy buying often shows up after price has already jumped. Flow tells you who is in control now, not that the move will continue.
- **Forgetting the book.** Market orders hit resting orders. A big wall can absorb heavy buying without the price moving at all.

## When order flow fails

Order flow is a record of what traders did. It cannot see news that has not happened yet, and it does not show trades on other exchanges. A large buyer can also buy with limit orders that never show up as aggressive buying. In thin, quiet markets a single trade can swing the numbers, which is why FlowRadar shows volume compared with normal and keeps the Heavy tags for moves on above-normal volume. Use flow as evidence about the present, together with price levels and your own risk rules, never as a prediction.

## Questions

### What is crypto order flow?

It is the money buying or selling at market right now. FlowRadar counts market buys and market sells in US dollars for every coin it follows on Binance, and shows the difference.

### How is net flow calculated?

Net flow is dollars bought with market orders minus dollars sold with market orders in the chosen window. A positive number means buyers were more aggressive; a negative number means sellers were.

### Is the data live?

Yes. Trades are counted as they happen from Binance's public trade feed, and the page refreshes every second. After a server restart the windows are refilled from Binance's one-minute history so they are complete.

### Which coins can I see for free?

Bitcoin and Ethereum are live for free with no account. Every other coin is included in the paid plans, and there is a free trial.

### What does volume compared with normal mean?

It compares the volume in the current window with that coin's usual volume for the same length of time. ×1 is normal, ×3 is three times normal. It helps you tell a real move from a quiet drift.

### Is order flow a buy or sell signal?

No. It shows what traders did, not what the price will do. Treat it as one piece of evidence and always decide your own entry, stop and size.
