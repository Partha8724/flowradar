<!-- Output of backend/tools/signal_audit.py, GitHub Actions run 51004460981 on 2026-12-22. -->
# Signal audit

29 of the 30 busiest Binance USDT coins today had 60+ days of 1-hour candles, 2025-06-30 to 2026-12-22. Development: to 2026-06-25. Held-out: from 2026-06-25.
Costs: 0.1% fee + 0.05% slippage on entry and on exit. R = result / distance to the stop.
Coins: BTCUSDT, ETHUSDT, SOLUSDT, ZECUSDT, HOMEUSDT, XRPUSDT, UUSDT, SOXLBUSDT, BNBUSDT, NVDABUSDT, ONDOUSDT, HYPEUSDT, INITUSDT, ANTBUSDT, STRKUSDT, TRXUSDT, NEARUSDT, DOGEUSDT, ENAUSDT, UNIUSDT, PEPEUSDT, SNDKBUSDT, SOXSBUSDT, SUIUSDT, LTCUSDT, ADAUSDT, WLDUSDT, MMTUSDT, BCHUSDT, FRAXUSDT

### All setups, development

| Rules | Trades | Won (TP1) | Expired | Avg % per trade after costs | Before costs | Avg R after costs | 95% range of R |
|---|---:|---:|---:|---:|---:|---:|---|
| today | 8408 | 32.2% | 531 | -0.315% | -0.015% | -0.531 | -0.588 to -0.475 |
| clean coins | 8249 | 32.5% | 525 | -0.316% | -0.016% | -0.248 | -0.280 to -0.217 |
| clean + room | 5865 | 31.4% | 517 | -0.340% | -0.040% | -0.151 | -0.185 to -0.117 |

### All setups, held-out

| Rules | Trades | Won (TP1) | Expired | Avg % per trade after costs | Before costs | Avg R after costs | 95% range of R |
|---|---:|---:|---:|---:|---:|---:|---|
| today | 5554 | 30.4% | 377 | -0.391% | -0.091% | -0.903 | -0.995 to -0.811 |
| clean coins | 4726 | 31.3% | 314 | -0.403% | -0.103% | -0.286 | -0.326 to -0.246 |
| clean + room | 3245 | 30.5% | 291 | -0.443% | -0.143% | -0.177 | -0.222 to -0.132 |

### Today's rules: where the results come from (whole period)

| Rules | Trades | Won (TP1) | Expired | Avg % per trade after costs | Before costs | Avg R after costs | 95% range of R |
|---|---:|---:|---:|---:|---:|---:|---|
| pegged coins | 385 | 17.1% | 19 | -0.311% | -0.011% | -15.760 | -16.315 to -15.204 |
| stock tokens | 616 | 28.6% | 50 | -0.318% | -0.018% | -0.305 | -0.426 to -0.183 |
| stop under 1.2% | 4930 | 32.6% | 91 | -0.288% | +0.012% | -1.641 | -1.770 to -1.512 |
| stop 1.2% or more | 9041 | 30.9% | 818 | -0.375% | -0.075% | -0.156 | -0.183 to -0.129 |

### today: by setup, development

| Rules | Trades | Won (TP1) | Expired | Avg % per trade after costs | Before costs | Avg R after costs | 95% range of R |
|---|---:|---:|---:|---:|---:|---:|---|
| Resistance breakout | 2477 | 33.0% | 104 | -0.309% | -0.009% | -0.728 | -0.854 to -0.603 |
| Demand zone bounce | 383 | 32.9% | 22 | -0.281% | +0.019% | -0.515 | -0.776 to -0.255 |
| Bullish gap retest | 997 | 31.4% | 68 | -0.400% | -0.100% | -0.256 | -0.345 to -0.166 |
| Support breakdown | 2979 | 32.3% | 161 | -0.300% | +0.000% | -0.641 | -0.747 to -0.535 |
| Supply zone rejection | 301 | 27.2% | 43 | -0.313% | -0.013% | -0.227 | -0.371 to -0.084 |
| Bearish gap retest | 1271 | 32.0% | 133 | -0.309% | -0.009% | -0.183 | -0.254 to -0.112 |

### today: by setup, held-out

| Rules | Trades | Won (TP1) | Expired | Avg % per trade after costs | Before costs | Avg R after costs | 95% range of R |
|---|---:|---:|---:|---:|---:|---:|---|
| Resistance breakout | 1692 | 32.1% | 68 | -0.265% | +0.035% | -1.241 | -1.453 to -1.030 |
| Demand zone bounce | 249 | 25.3% | 24 | -0.593% | -0.293% | -0.584 | -0.810 to -0.358 |
| Bullish gap retest | 600 | 30.3% | 49 | -0.369% | -0.069% | -0.231 | -0.348 to -0.113 |
| Support breakdown | 1922 | 30.1% | 111 | -0.436% | -0.136% | -1.132 | -1.302 to -0.962 |
| Supply zone rejection | 250 | 30.0% | 24 | -0.275% | +0.025% | -0.665 | -1.012 to -0.318 |
| Bearish gap retest | 841 | 29.5% | 101 | -0.529% | -0.229% | -0.344 | -0.455 to -0.234 |

### clean coins: by setup, development

| Rules | Trades | Won (TP1) | Expired | Avg % per trade after costs | Before costs | Avg R after costs | 95% range of R |
|---|---:|---:|---:|---:|---:|---:|---|
| Resistance breakout | 2406 | 33.3% | 102 | -0.309% | -0.009% | -0.271 | -0.329 to -0.213 |
| Demand zone bounce | 371 | 33.2% | 21 | -0.280% | +0.020% | -0.162 | -0.313 to -0.011 |
| Bullish gap retest | 992 | 31.5% | 66 | -0.403% | -0.103% | -0.228 | -0.312 to -0.145 |
| Support breakdown | 2911 | 32.8% | 160 | -0.299% | +0.001% | -0.278 | -0.336 to -0.220 |
| Supply zone rejection | 300 | 27.3% | 43 | -0.311% | -0.011% | -0.223 | -0.367 to -0.079 |
| Bearish gap retest | 1269 | 31.9% | 133 | -0.313% | -0.013% | -0.185 | -0.256 to -0.114 |

### clean coins: by setup, held-out

| Rules | Trades | Won (TP1) | Expired | Avg % per trade after costs | Before costs | Avg R after costs | 95% range of R |
|---|---:|---:|---:|---:|---:|---:|---|
| Resistance breakout | 1443 | 33.7% | 56 | -0.241% | +0.059% | -0.249 | -0.326 to -0.172 |
| Demand zone bounce | 216 | 25.5% | 21 | -0.506% | -0.206% | -0.410 | -0.577 to -0.243 |
| Bullish gap retest | 497 | 30.4% | 41 | -0.361% | -0.061% | -0.267 | -0.385 to -0.148 |
| Support breakdown | 1643 | 30.8% | 91 | -0.518% | -0.218% | -0.341 | -0.407 to -0.275 |
| Supply zone rejection | 211 | 29.4% | 19 | -0.319% | -0.019% | -0.252 | -0.442 to -0.062 |
| Bearish gap retest | 716 | 30.9% | 86 | -0.487% | -0.187% | -0.222 | -0.316 to -0.128 |

### clean + room: by setup, development

| Rules | Trades | Won (TP1) | Expired | Avg % per trade after costs | Before costs | Avg R after costs | 95% range of R |
|---|---:|---:|---:|---:|---:|---:|---|
| Resistance breakout | 1550 | 32.4% | 98 | -0.337% | -0.037% | -0.155 | -0.223 to -0.088 |
| Demand zone bounce | 286 | 29.0% | 21 | -0.409% | -0.109% | -0.190 | -0.348 to -0.031 |
| Bullish gap retest | 798 | 30.8% | 68 | -0.403% | -0.103% | -0.165 | -0.256 to -0.073 |
| Support breakdown | 1935 | 31.7% | 153 | -0.330% | -0.030% | -0.156 | -0.215 to -0.097 |
| Supply zone rejection | 258 | 27.5% | 43 | -0.275% | +0.025% | -0.153 | -0.306 to -0.001 |
| Bearish gap retest | 1038 | 31.5% | 134 | -0.310% | -0.010% | -0.112 | -0.189 to -0.036 |

### clean + room: by setup, held-out

| Rules | Trades | Won (TP1) | Expired | Avg % per trade after costs | Before costs | Avg R after costs | 95% range of R |
|---|---:|---:|---:|---:|---:|---:|---|
| Resistance breakout | 906 | 33.6% | 48 | -0.219% | +0.081% | -0.106 | -0.200 to -0.012 |
| Demand zone bounce | 179 | 25.7% | 22 | -0.442% | -0.142% | -0.289 | -0.468 to -0.111 |
| Bullish gap retest | 401 | 30.9% | 39 | -0.335% | -0.035% | -0.161 | -0.287 to -0.034 |
| Support breakdown | 1040 | 29.5% | 84 | -0.636% | -0.336% | -0.239 | -0.316 to -0.162 |
| Supply zone rejection | 149 | 26.2% | 17 | -0.421% | -0.121% | -0.179 | -0.400 to +0.042 |
| Bearish gap retest | 570 | 29.8% | 81 | -0.529% | -0.229% | -0.153 | -0.255 to -0.051 |

**Setups that pass the decision rule (clean + room, above zero after costs in both periods, 30+ held-out trades): none.**

## The live public record

Read from the live site: 193 signals since 2026-12-18 14:00 UTC, 143 closed. The site's own check says the hash chain is BROKEN.

- Rows whose own hash does not match their content: 0.
- Places where two rows claim the same previous row (the chain forks): 3, involving 6 rows.
- The same signal written twice: 0.

Fork times (UTC): 21 Dec 15:12, 21 Dec 17:00, 21 Dec 19:12

| Group | Closed | Won | Avg % after costs | Median % | Avg R |
|---|---:|---:|---:|---:|---:|
| pegged | 5 | 1 | -0.330% | -0.318% | -12.876 |
| stock token | 7 | 2 | -1.672% | -1.948% | -0.363 |
| stop under 1.2% | 44 | 12 | -0.282% | -0.563% | -0.771 |
| kept | 87 | 41 | +0.548% | -1.534% | +0.161 |

Kept group by setup:

| Setup | Closed | Won | Avg % | Median % | Avg R |
|---|---:|---:|---:|---:|---:|
| Resistance breakout | 39 | 24 | +1.905% | +2.381% | +0.545 |
| Demand zone bounce | 12 | 2 | -3.385% | -3.186% | -0.674 |
| Bullish gap retest | 12 | 3 | -2.128% | -2.370% | -0.469 |
| Support breakdown | 15 | 8 | +3.983% | +1.960% | +0.370 |
| Bearish gap retest | 9 | 4 | -2.248% | -1.651% | +0.105 |

By coin (closed, avg %): PAXGUSDT 8 -0.51%, BNBUSDT 7 +0.03%, BTCUSDT 7 +0.59%, INITUSDT 7 +4.83%, NEARUSDT 7 -0.85%, ADAUSDT 6 +0.16%, DOGEUSDT 6 +1.78%, SOLUSDT 6 +1.01%, TRXUSDT 6 -0.41%, UUSDT 5 -0.33%, FRAXUSDT 4 -3.50%, HYPEUSDT 4 -0.82%, LTCUSDT 4 -0.33%, PEPEUSDT 4 -2.10%, SKYUSDT 4 +0.02%, WLDUSDT 4 +0.02%, ZECUSDT 4 +0.65%, ETHUSDT 3 +2.29%, SOXLBUSDT 3 -3.51%, ALGOUSDT 2 +0.49%, AVAXUSDT 2 -1.23%, ENAUSDT 2 -2.49%, GRAMUSDT 2 -1.84%, LINKUSDT 2 +0.55%, NVDABUSDT 2 -0.38%, ONDOUSDT 2 +3.71%, STRKUSDT 2 +6.31%, SUIUSDT 2 +2.08%, TRUMPUSDT 2 +0.76%, UNIUSDT 2 +1.30%, XAUTUSDT 2 -0.62%, XLMUSDT 2 -1.55%, XRPUSDT 2 -1.43%, AAVEUSDT 1 +2.19%, ANTBUSDT 1 -1.95%, ARBUSDT 1 -3.19%, EDENUSDT 1 -6.47%, FETUSDT 1 +5.71%, HBARUSDT 1 -1.24%, JSTUSDT 1 +1.46%, MUBARAKUSDT 1 -6.26%, NOTUSDT 1 -3.89%, POLUSDT 1 +0.76%, PUMPUSDT 1 +2.04%, QNTUSDT 1 -1.49%, SAHARAUSDT 1 -0.98%, SNDKBUSDT 1 +1.53%, TAOUSDT 1 +3.38%, VETUSDT 1 +5.13%


Caveats: coins are today's busiest, so coins that faded are missing. Signals on different coins at the same hour move together, so the 95% ranges are too narrow. The 4 days of the live record are far too few to judge a setup by; the 18-month test is the basis for pausing.
