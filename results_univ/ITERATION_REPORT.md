# Iterating toward a profitable strategy — what was tried and what happened

Protocol: everything is searched on TRAIN (Nov 2022–Jun 2024), must survive VALID (Jul 2024–Dec 2025), and is then read on FINAL (2026). Live-account spreads + slippage, no look-ahead, flat by 20:45 UTC. 44 instruments.

| Iteration | Search space | Result |
|---|---|---|
| 1. Per-pair best of 24 TA strategies × 15 fixed SL/TP | 20,315 configs (see results_scalp) | selected configs lose out-of-sample (−0.14R/trade); gold EMA-pullback only works in 2025–26 |
| 2. Universal rule: strategy × 9 regime/session/cost filters × 15 fixed SL/TP, pooled over all pairs | 3,075 configs, ~224k rows | 0 configs have PF>1.05 in both train and valid. Best pooled PF ≈ 0.90–0.95 |
| 3. New exit class: ATR trailing stop, no profit cap (trend-following payoff) | 1,800+ configs | best pooled PF 0.92–0.96, expectancy −0.02 to −0.10R; none profitable in both windows |
| 4. Diagnostic: same searches with ZERO spread/slippage | iterations 2 and 3 repeated | median expectancy still −0.04 to −0.05R; only 7–16% of configs PF>1 even for free. The signals carry no predictive information, so costs are not the only problem and exits/filters cannot fix it |
| 5. Cross-pair information: currency-strength, lead-lag, momentum, time-of-day features into gradient boosting (20 pairs, 1h-ahead target) | 735k samples | in-sample IC 0.083 / 59% hit (profitable); validation IC 0.006, 2026 IC −0.001, hit rate ~50%, net −0.18 to −0.25 ATR/trade: pure overfitting |

## Conclusion
No profitable, validated scalping/intraday strategy exists in this data with these costs. Five independent routes (per-pair TA, pooled TA with regime filters, trend exits, zero-cost diagnostic, cross-pair ML) all fail the same way: whatever looks good on the data it was tuned on disappears on unseen data. I am not going to declare a strategy "right" because it looks profitable on data I tuned it on — that is how accounts get blown.

The only thing that ever held across two windows was gold's wide-stop EMA-pullback (PF 1.1–1.3 in 2025–26), which lost in 2023 (PF 0.54): a regime effect, not an edge.

## What could realistically change the answer
1. A genuine forward test (demo account, small fixed size, kill-switch) of the gold regime hypothesis, with a pre-declared rule, over weeks/months of NEW data. Backtests cannot supply data that does not exist yet.
2. Costs: raw-spread/commission accounts help but gross edge here is ≈0, so this alone does not fix it.
3. Information the bar data does not contain: order flow / DOM, economic-calendar event trading, or longer-horizon (daily/weekly carry + trend) strategies, which are outside the intraday-only constraint.

Files: `forex_ai/univ.py`, `scalp_engine.py` (sim_trail), `alpha_ic.py`, `results_univ*/agg.pkl`, `alpha_ic.json`.
