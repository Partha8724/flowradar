---
title: Gold Order Flow (XAUUSD) and Forex, Live | FlowRadar
description: Live gold, silver and EUR/USD prices (from public exchange prices, or your own MT5 broker) next to real exchange order flow for gold on Binance: buy and sell pressure, the order book and whales.
h1: Gold and forex order flow
nav: Gold order flow
kind: topic
updated: 2026-12-17
lede: Forex has no central exchange, so it has no single volume number. FlowRadar puts live gold and forex prices next to real exchange order flow for gold, so you can see the money as well as the price.
cta_url: /#/forex
cta_text: Open Forex and gold
related: /crypto-order-flow, /order-book-heatmap, /learn/what-is-order-flow-trading
---
## Why gold and forex order flow is different

Bitcoin trades on exchanges, and an exchange sees every trade, so it can tell you exactly how much was bought and sold. Spot forex and spot gold mostly trade over the counter, between banks, brokers and their clients. Each broker only sees its own clients. That is why the volume in a forex platform is usually tick volume: the number of price changes, not the money traded.

FlowRadar handles this in two parts. From MT5, the platform many forex brokers use, it shows the broker's live price, the spread, and tick activity: ticks per minute and the share of ticks that moved the price up. From Binance, it shows real exchange order flow for gold, using tokenised gold (PAXG, where each token is backed by gold) and, where the server has futures, gold perpetual contracts. That gives you counted dollars bought and sold, the order book and whale trades, next to the broker's XAUUSD price.

![The FlowRadar gold panel: buy and sell pressure for gold on Binance over 1m, 5m, 15m and 1h with the order book balance](/shots/forex.webp 1280x800)
Example: the gold panel with test data from a local test server, not live market numbers.

## How to read the Forex and gold page, step by step

1. **Read the MT5 rows.** Each forex pair and metal shows the broker's live bid and ask, the spread and its tick activity. More ticks than usual means the market is active.
2. **Read the gold panel.** For gold you see net flow in dollars on Binance for 1 minute, 5 minutes, 15 minutes and 1 hour, with the bars for bought versus sold and volume compared with normal.
3. **Check the book balance.** Under the windows, the share of resting orders near the price on the buy side versus the sell side tells you which side has more waiting.
4. **Compare the two.** When the broker's gold price is rising and Binance gold flow is strongly positive, real money is behind the move. When they disagree, be careful.
5. **Open the heatmap.** The link opens the gold coin page with the full heatmap and live trades.

## A worked example

> This is an example to show how to read the page, not a real trade.
> XAUUSD on MT5 climbs steadily through the morning with ticks per minute above normal. On Binance, gold flow is positive in every window and the book balance leans to buyers.
> Price, activity and exchange money agree, which is the strongest picture this page can show. If MT5 gold kept rising while Binance gold flow turned negative, the move would have less money behind it, at least on the exchange side.

## Common mistakes

- **Treating tick volume as money.** Ticks count price changes, not dollars. Use them for activity, and use the Binance panel for money.
- **Expecting Binance gold to be the whole gold market.** Tokenised gold on Binance is a small part of world gold trading. It is real, counted money, but only one slice.
- **Comparing prices too exactly.** Broker prices, tokenised gold and futures can differ slightly because of fees, funding and the way each is priced.
- **Ignoring the spread.** During news or quiet hours the broker spread can widen a lot, which changes what a trade really costs.

## When gold order flow fails

The biggest gold flows happen in futures markets and between banks that FlowRadar cannot see. Big economic news can move gold before any crypto exchange reacts. Without an MT5 bridge, gold, silver and EUR/USD come from public exchange prices (OKX gold and silver perpetuals, Binance EUR/USDT), which follow the real markets closely but are priced in USDT and keep trading on weekends; other pairs need a running MT5 bridge on a Windows PC. Use this page as extra evidence next to your own analysis, not as the full picture of the gold market.

## Questions

### Why combine MT5 and Binance for gold?

MT5 gives the broker's forex and gold prices; Binance gives real counted buying and selling for gold on an exchange. Together they show more than either alone.

### Is forex volume real volume?

Not in MT5. Forex volume there is tick volume, the number of price changes, because spot forex has no central exchange that counts every trade.

### What is PAXG?

PAX Gold, a token where each unit is backed by physical gold. It trades on Binance, so its trades and order book can be counted like any other coin.

### Is gold order flow free?

Free visitors see forex and gold prices with a 15 minute delay. Live order flow for gold and forex is in the Pro plan, and the free trial includes it.

### Which pairs are shown?

Gold, silver and the forex pairs the connected MT5 broker offers, next to Binance gold order flow.

### Can FlowRadar trade gold for me?

No. The strategy bots on the Forex page trade paper money only, and real MT5 trading is turned off unless the owner turns it on with two separate safety settings.
