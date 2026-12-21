# SMC Sniper across timeframes (1m → 4H) — best timeframe per pair, top pairs only

Rules are the fixed SMC Core set (OTE entry, TP1 1R/50% + breakeven, TP2 2.5R), the same on every pair; the session windows scale to wall-clock time and the bias timeframe is ~4× the entry timeframe. Live-account costs (spread snapshot ≥0.25 pip, slippage, no commission). Window: 2026-01-01 → 2026-12-21; 1m/5m data only exist from 2025-12-10, so 15m–4H also have a 2024-03 → 2025-12 'pre-2026' check.

## Honest headline

- **The 60% win-rate target is not demonstrated.** Pooled over all pairs, no timeframe has PF > 1 in 2026 (table below). The best pooled timeframe is 30m at PF 0.83.
- Choosing each pair's best timeframe on Jan–Aug 2026 and testing it on the unseen Sep–Dec 2026 gives **PF 0.68, expectancy -0.18 R over 139 trades** (discovery was PF 0.94). That is no better than picking a random timeframe per pair (p = 0.39). Best-of-six timeframes per pair is mostly picking noise.
- The top-10 table below *is* flattering, because the top 10 were ranked on full-2026 results (which include the validation months). Treat it as a shortlist to watch, not evidence. Sample sizes are 11–26 trades per pair; no pair passes the FDR test (q ≥ 0.9) and none is rated **Trade**.

## Pooled by timeframe (all 46 instruments, fixed rules)

| TF | 2026 trades | 2026 PF | Discovery PF | Validation PF | Pre-2026 trades | Pre-2026 PF |
|---|---|---|---|---|---|---|
| 1m | 402 | 0.56 | 0.60 | 0.48 | 7 | 0.67 |
| 5m | 449 | 0.66 | 0.59 | 0.83 | 10 | 1.07 |
| 15m | 231 | 0.63 | 0.63 | 0.60 | 453 | 0.66 |
| 30m | 155 | 0.83 | 0.78 | 0.96 | 328 | 0.79 |
| 1H | 67 | 0.79 | 0.67 | 1.34 | 129 | 0.58 |
| 4H | 5 | 0.51 | 0.98 | 0.00 | 3 | 7.79 |

4H produces almost no setups (the killzone + displacement + FVG chain rarely completes on 4-hour bars). Small timeframes pay far more spread relative to the stop, which is why 1m is the weakest per trade.

## Top 10 pairs at their best timeframe (full 2026)

| # | Pair | TF | Trades | Win rate | PF | Exp (R) | Max DD (R) | Avg R:R | Sep–Dec PF | Grade | Status |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | CHFJPY | 5m | 14 | 57% | 1.42 | 0.19 | 2.1 | 1.07 | 1.08 | C+ | Watch |
| 2 | GBPCAD | 5m | 19 | 63% | 2.20 | 0.37 | 3.8 | 1.28 | 5.99 | C+ | Watch |
| 3 | CADJPY | 5m | 15 | 60% | 1.25 | 0.09 | 2.1 | 0.83 | 1.07 | C+ | Watch |
| 4 | GBPJPY | 5m | 15 | 47% | 1.17 | 0.09 | 4.1 | 1.34 | 1.28 | C | Watch |
| 5 | AUDJPY | 5m | 13 | 54% | 1.03 | 0.01 | 2.1 | 0.88 | 0.47 | D | Avoid |
| 6 | EURJPY | 1m | 14 | 57% | 1.02 | 0.01 | 4.3 | 0.76 | 0.23 | F | Avoid |
| 7 | EURUSD | 5m | 18 | 50% | 1.05 | 0.02 | 4.3 | 1.05 | 2.55 | F | Watch |
| 8 | EURGBP | 15m | 11 | 45% | 1.07 | 0.03 | 3.7 | 1.29 | 38.84 | F | Watch |
| 9 | USDCAD | 5m | 26 | 50% | 1.00 | -0.00 | 5.1 | 1.00 | 0.87 | F | Avoid |
| 10 | EURNZD | 1m | 29 | 48% | 0.96 | -0.02 | 4.3 | 1.03 | 0.79 | F | Avoid |

Top-10 pooled (2026, in-sample ranked): 174 trades, PF 1.16; their portfolio simulation ($10k, 0.5% risk) ends at $10,627. Not out-of-sample.

## Files
- `SMC_MTF_Top_Pairs.xlsx`: Dashboard (top 10 only), 15-column Trade Log (those pairs at their best TF), Summary/Equity formulas, Timeframe Matrix (top pairs × 6 TFs), Assumptions
- `pair_tf_matrix.csv`: every pair × timeframe; `pair_ranking_all.csv`: all pairs' chosen TF
- Reproduce: `EXTENDED=1 COST_MODEL=live python -m forex_ai.fetch_mtf && python -m forex_ai.mtf_research`

Limitations: one spread snapshot per pair; bars are bid-sourced; tiny samples; 1m/5m cover 2026 only; picking the best of six timeframes per pair is a multiple-comparisons problem.