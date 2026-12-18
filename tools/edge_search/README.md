# Edge search (research only)

Looks for trading rules built on "big-money footprints" (open interest, funding, top-trader and crowd
long/short ratios, taker buying, liquidation-like OI flushes) that still make money **after costs** on
months they never saw. It is research, not advice, and nothing here runs in the live app.

- `fetch_data.py` downloads free Binance USDT-M futures history from data.binance.vision:
  15m candles with taker buy volume, 5-minute metrics (open interest, top-trader and all-account
  long/short ratios) and funding. 15 top coins plus gold (XAUUSDT, or PAXGUSDT if there is no gold perp history).
- `search.py` tests every rule = timeframe (15m/1h/4h) x direction x trigger x confirmation x filter x exit
  (~245,000 rules). Each rule runs on all coins at once. Entry at the next bar's open, ATR take-profit and
  stop, time exit, 0.16% round-trip cost plus real funding. Both levels in one bar = loss.
- Finalists are picked on the train period only (Jan 2025 - May 2026), then judged once on the test
  period (Jun - Nov 2026), with a daily-clustered t-test and Holm correction for testing many finalists.

Run on GitHub: Actions -> "Edge search" -> Run workflow. Results land in `reports/edge-search/`.
