---
title: How to Test a Trading Bot Before Using Real Money
description: A practical checklist for testing a crypto trading bot: backtests without look-ahead, fees, out-of-sample data, paper trading, and small live tests.
h1: How to test a trading bot before using real money
nav: How to test a trading bot
kind: guide
updated: 2026-12-17
published: 2026-12-17
lede: Test a trading bot in stages: an honest backtest with fees and no look-ahead, a check on data it was not tuned on, weeks of paper trading on the live market, and only then a small real-money test. Skip a stage and you mostly learn how lucky the bot was.
cta_url: /#/bot/arena
cta_text: See bots tested in public
related: /ai-trading-bots, /learn/bitcoin-buy-sell-pressure-indicator, /learn/what-is-order-flow-trading
---
## Why testing matters

Almost any trading rule can be made to look good on a chart. Change a setting here and there until the past looks perfect, and you have a bot that is very good at a market that no longer exists. Most bots that lose money did not have bad luck; they were tested in a way that could not have found the problem.

The aim of testing is not to prove a bot works. It is to try hard to show that it does not, and to see whether it survives.

## Stage 1: write the rules down

Before testing, write the bot's rules in plain words, so that two people would place the same trades from them:

- What exactly starts a trade, and on which candle or data point?
- Where is the stop-loss and where is the target, decided before entry?
- How big is each trade?
- When does it not trade?

If a rule depends on judgement, a backtest cannot test it.

## Stage 2: an honest backtest

A backtest replays the rules on past data. It is useful only if it follows the same limits as real trading.

### No look-ahead

The bot may only use data that existed at the moment of the decision. The most common mistake is using a candle's close to decide a trade that is then entered at that same candle's open. A good check: cut the data off at some point, run the bot, and confirm that its earlier decisions do not change when later data is added.

### Closed candles only

Signals should come from candles that have finished. A candle that is still forming can show a pattern that disappears a minute later.

### Fees and slippage

Charge realistic costs on every entry and exit. A bot that trades often and makes a small profit per trade can see the whole profit vanish once fees are included. For crypto, a common starting assumption is around 0.1% in fees per side plus a little slippage; use your own exchange's real numbers.

### Be pessimistic about ambiguous candles

If a candle touches both the stop and the target, you often cannot tell which came first. Assume the stop.

### Compare with doing nothing

Compare the result with simply buying and holding over the same period, and look at the worst drop from a high (maximum drawdown), not just the final number.

## Stage 3: test on data it was not tuned on

If you tuned settings to make the backtest look good, the backtest is no longer a fair test. Split the history: tune on the first part, then run once, without changing anything, on a later part the bot has never seen. If performance collapses on the unseen part, the settings were fitted to noise.

Also check how sensitive the bot is. If changing a setting slightly turns a profit into a loss, the result is fragile.

## Stage 4: enough trades

A handful of trades proves nothing. With ten trades, a coin-flip strategy can easily look brilliant. Wait for dozens of trades at the very least, and look at the spread of results, not only the average. This is why FlowRadar's Bot Arena does not rank a bot until it has 20 closed trades and a total above zero after fees, and why even that is a minimum rather than proof.

## Stage 5: paper trading on the live market

Paper trading runs the bot on live data with pretend money. It catches problems a backtest cannot: data that arrives late, orders that would not have filled at the price assumed, and market conditions that differ from the past.

Run it for weeks, not days, and through different kinds of market if you can: trending, choppy, quiet and volatile. Compare live results with the backtest. Big gaps mean the backtest was too optimistic.

On FlowRadar you can watch bots do exactly this in the [Bot Arena](/ai-trading-bots), and run the AI bot on your own Binance demo account, which uses pretend money.

## Stage 6: a small real-money test

If the bot survived every stage, try it with an amount you are fully prepared to lose. Real money adds things paper trading cannot: partial fills, real slippage, exchange outages and your own reactions when it loses.

Set hard limits before you start:

- A maximum size per trade.
- A maximum loss per day and in total, after which the bot stops.
- No leverage, or very little, until results are proven.
- An API key that can trade but **never withdraw**.

## A worked example

> This is an example to show the process, not a real bot or result.

A breakout bot shows +60% over two years in a backtest. Adding 0.1% fees per side cuts it to +18%. Assuming the stop when a candle hits both levels cuts it to +9%. On the last six months, which were not used for tuning, it shows −4%, against buy and hold at +12%. Four weeks of paper trading produce 23 trades and −2.1% after fees.

Conclusion: the original +60% came mostly from missing costs and from optimistic assumptions. The bot should not trade real money. That is a good result for testing: it saved money.

## A checklist

1. Rules written in plain words.
2. Backtest with no look-ahead and closed candles only.
3. Fees and slippage on every trade.
4. Stop assumed first on ambiguous candles.
5. Compared with buy and hold, including drawdown.
6. Tested once on unseen data.
7. Enough trades to mean something.
8. Weeks of paper trading on the live market.
9. Small real test with hard limits and a key that cannot withdraw.

## Questions

### How long should I paper trade a bot?

At least several weeks, and ideally through different market conditions. The number of trades matters more than the number of days.

### Is a high win rate a sign of a good bot?

Not by itself. A bot can win most trades and still lose money if its losses are larger than its wins. Look at profit per trade after fees and the worst drawdown.

### Can I trust a bot that is profitable in a backtest?

Only if the backtest was honest: no look-ahead, realistic fees, and a check on data it was not tuned on. Even then, live results can differ.

### Should I give a bot an API key that can withdraw?

No. A trading bot never needs withdrawal permission. Use a key with trading only, and restrict it to the server's IP address if the exchange allows it.

> FlowRadar is a data and software tool, not financial advice. Crypto trading is risky and you can lose money. Past results, including pretend-money results, do not predict future results.
