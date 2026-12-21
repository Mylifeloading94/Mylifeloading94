# Scalping: best strategy per pair, and the highest-win-rate pair

**Method.** 24 technical strategies (EMA cross, RSI(2), Bollinger fade/squeeze, Donchian, MACD, Stochastic, Supertrend, Ichimoku, daily pivots, VWAP fade, London ORB, engulfing, pin bar, inside bar, ADX pullback, Fib pullback, Keltner, 3-bar momentum + my earlier sweep/FVG/session/mean-reversion/EMA-pullback) × 15 stop/target geometries × every pair, on 15m (selected 2024-03→2025-12, tested on unseen 2026) and 5m (selected Jan–Aug 2026, tested Sep–Dec). Honest fills: bid/ask, slippage, SL wins ties, flat by 20:45 UTC, no look-ahead. 20,315 configurations evaluated.

## Answer

- **Highest win rate for scalping: XAUUSD (gold), 15m EMA-pullback, 1.5×ATR stop / 0.75R target: 62.5% win rate, PF 1.27, 176 trades in 2026** (59% / PF 1.12 on 340 selection trades). Pushing the target to 0.5R lifts the win rate to ~70% (PF 1.17).
- **Caveat on that pick:** I found it by scanning for configs profitable in both windows, so its 2026 figures are not clean out-of-sample. A strictly blind selection (best expectancy on 2024–25) picks BB-squeeze breakout for gold, which scored PF 0.94 on 2026. Treat the pick as a hypothesis.
- **And it is not a proven edge.** Run back through Mar 2023–Feb 2024 (never used), the same rule has **PF 0.54, 42.8% win rate**. By year: 2023 PF 0.54, 2024 0.96, 2025 1.25, 2026 1.27, so it works in gold's 2025–26 trending regime only. Over all 668 trades: PF 0.98, ~break-even. On 5m in 2026: PF 0.88. It does beat random entries with the same geometry (random PF median 0.86), but only by returning to break-even.
- **For the other pairs there is no replicable scalping edge.** The best config chosen per pair on the selection window lost on unseen data: 15m: 1,523 test trades, 35% win rate, −0.14R/trade, only 5 of 32 pairs positive; 5m: 367 trades, −0.125R, 6 of 21 positive. Only 3% (15m) / 7% (5m) of all configs were profitable in selection, and the test profitable share is no better, which is what chance looks like when you search 360 combinations per pair.
- A 60% win rate is easy to reach (small target, wide stop) but it costs profit factor: at 0.5R targets win rates of 60–70% are common and still lose after spread. The target is a target, not demonstrated.

## Best strategy per pair, 15m (chosen on 2024–25, tested 2026)

| Pair | Strategy | SL×ATR/TP R | Sel n | Sel WR / PF | Test n | Test WR / PF | Status |
|---|---|---|---|---|---|---|---|
| GBPCHF | 3-bar momentum | 1.0/2.0 | 65 | 43% / 1.29 | 1 | 100% / n/a | Too few test trades |
| EURSGD | Inside-bar break | 1.5/0.5 | 69 | 58% / 0.72 | 7 | 86% / 2.92 | Too few test trades |
| USDMXN | EMA 9/21 cross | 1.5/2.0 | 94 | 41% / 1.20 | 28 | 43% / 1.30 | Profitable in both windows |
| GBPJPY | ADX trend pullback | 0.6/2.0 | 90 | 37% / 1.13 | 17 | 35% / 1.06 | Too few test trades |
| CHFJPY | MACD cross | 1.0/2.0 | 120 | 35% / 1.00 | 42 | 36% / 1.03 | Profitable in both windows |
| XAUUSD | BB squeeze breakout | 1.5/2.0 | 590 | 39% / 1.14 | 367 | 36% / 0.94 | No edge (loses on unseen data) |
| NZDJPY | Fib 50-72% pullback | 1.0/0.5 | 65 | 68% / 1.02 | 14 | 64% / 0.87 | Too few test trades |
| EURJPY | MACD cross | 1.0/2.0 | 146 | 39% / 1.11 | 35 | 37% / 0.89 | No edge (loses on unseen data) |
| EURNZD | Keltner fade | 1.0/0.5 | 94 | 68% / 1.06 | 52 | 62% / 0.78 | No edge (loses on unseen data) |
| GBPNZD | RSI(2) reversion | 1.0/1.5 | 147 | 41% / 1.02 | 52 | 37% / 0.84 | No edge (loses on unseen data) |
| GBPUSD | Keltner fade | 1.5/2.0 | 119 | 45% / 1.20 | 53 | 36% / 0.83 | No edge (loses on unseen data) |
| USDJPY | Ichimoku TK cross | 1.5/2.0 | 376 | 39% / 1.14 | 206 | 38% / 0.80 | No edge (loses on unseen data) |
| EURCHF | RSI(2) reversion | 1.5/1.0 | 78 | 51% / 1.06 | 16 | 50% / 0.71 | Too few test trades |
| NZDCAD | 3-bar momentum | 1.5/0.75 | 69 | 42% / 0.53 | 12 | 50% / 0.73 | Too few test trades |
| USDCAD | Pin bar at EMA50 | 1.5/2.0 | 123 | 41% / 1.13 | 70 | 31% / 0.77 | No edge (loses on unseen data) |
| AUDJPY | ADX trend pullback | 1.0/2.0 | 82 | 39% / 1.24 | 34 | 26% / 0.70 | No edge (loses on unseen data) |
| USDCNH | ADX trend pullback | 1.5/2.0 | 348 | 41% / 1.08 | 74 | 28% / 0.66 | No edge (loses on unseen data) |
| AUDCAD | Daily pivot S1/R1 | 1.5/2.0 | 62 | 39% / 0.98 | 65 | 32% / 0.64 | No edge (loses on unseen data) |
| GBPCAD | Fib 50-72% pullback | 1.5/0.75 | 77 | 60% / 1.08 | 23 | 43% / 0.56 | Too few test trades |
| USDCHF | Daily pivot S1/R1 | 1.0/2.0 | 94 | 41% / 1.14 | 35 | 29% / 0.64 | No edge (loses on unseen data) |
| CADJPY | Engulfing at extreme | 1.5/2.0 | 236 | 41% / 1.06 | 49 | 29% / 0.58 | No edge (loses on unseen data) |
| EURUSD | Inside-bar break | 0.6/2.0 | 142 | 37% / 1.13 | 33 | 27% / 0.63 | No edge (loses on unseen data) |
| AUDUSD | Inside-bar break | 1.0/2.0 | 69 | 42% / 1.26 | 75 | 25% / 0.63 | No edge (loses on unseen data) |
| EURMXN | 3-bar momentum | 1.0/2.0 | 69 | 38% / 1.09 | 12 | 25% / 0.64 | Too few test trades |
| EURGBP | Stochastic reversal | 1.5/1.0 | 62 | 53% / 1.07 | 8 | 25% / 0.47 | Too few test trades |
| NZDUSD | Supertrend flip | 1.5/1.5 | 104 | 48% / 1.17 | 71 | 30% / 0.51 | No edge (loses on unseen data) |
| EURAUD | ADX trend pullback | 1.0/2.0 | 92 | 38% / 1.15 | 37 | 22% / 0.50 | No edge (loses on unseen data) |
| AUDCHF | Donchian 20 breakout | 1.5/0.5 | 66 | 52% / 0.55 | 12 | 42% / 0.35 | Too few test trades |
| GBPAUD | VWAP 2σ fade | 1.0/0.5 | 65 | 69% / 1.10 | 18 | 39% / 0.31 | Too few test trades |
| NZDCHF | 3-bar momentum | 1.5/2.0 | 68 | 35% / 0.92 | 4 | 25% / 0.01 | Too few test trades |
| EURCAD | Bollinger fade | 1.0/2.0 | 64 | 42% / 1.33 | 1 | 0% / 0.00 | Too few test trades |
| CADCHF | Donchian 20 breakout | 1.5/0.5 | 60 | 63% / 0.92 | 0 | n/a / n/a | Too few test trades |

## Strategy families, average over all pairs

Best families on average on unseen data (see sheet 'Strategy scorecard'); none has a mean test expectancy above zero by a margin that survives costs.

## Files
- `Scalping_Best_Strategy_Per_Pair.xlsx`: Best per pair 15m / 5m, Win-rate leaders, Strategy scorecard
- `focus_XAUUSD.json`: yearly/quarterly/hourly/long-short/cost-stress/random-control detail
- `all_configs.csv`: every pair × strategy × geometry × window
- Re-run: `python -m forex_ai.scalp_study && python -m forex_ai.focus XAUUSD EMAPullback 1.5 0.75 && python -m forex_ai.scalp_report`

Limitations: one spread snapshot per pair (gold $0.22; 3× spread stress turns the gold result break-even), bars are bid-sourced, 5m data cover 2026 only, 360 configs per pair searched so selection-window numbers are optimistic.