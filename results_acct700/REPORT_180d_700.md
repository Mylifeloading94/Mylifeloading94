# 180-day backtest, $700 account, live TradeLocker data (24 Jun – 21 Dec 2026)

Data: live GENFX 15m bars, refreshed to 2026-12-21 21:45 UTC. Costs: live-account spreads (one quote snapshot/pair, session-scaled), slippage, no commission.

## Rule set (frozen before this window was evaluated)
Selected only on data before 24 Jun 2026 (train Nov-22→Jun-25, valid Jul-25→Jun-26) from ~5,000 configs, using a pre-declared rule: win rate ≥70% and PF ≥1.03 in BOTH windows, ≥100 trades each. 8 configs qualified vs 0.5 expected by chance (permutation baseline, 95th pct = 2). One geometry per strategy family, all with the "cheap-spread" filter (spread < 5% of ATR):
- Keltner fade: stop 1.5×ATR, target 0.40R
- ADX trend pullback: 3.0×ATR / 0.30R
- EMA pullback: 2.5×ATR / 0.15R
- Engulfing at extreme: 2.5×ATR / 0.15R

## Result in the 180-day window (never used for selection)
- All signals: **474 trades, 81.0% win rate, PF 1.15**, expectancy +0.024R (max DD 13R, worst losing streak 6). Keltner fade alone: 69 trades, 78% win rate, PF 1.52.
- Monthly PF: Jun 1.03, Jul 1.28, **Aug 0.51**, Sep 1.79, Oct 1.89, Nov 1.02, Dec 1.52.

$700 account, 0.01-lot minimum, ≤4 open trades, 2% daily-loss stop, 15% drawdown kill-switch:

| Risk/trade | Trades taken | Win rate | PF | Final balance | Return | Max DD |
|---|---|---|---|---|---|---|
| 1% | 28 of 474 | 85.7% | 2.74 | $718.51 | +2.6% | 0.8% |
| **2%** | 92 of 474 | 83.7% | 1.82 | **$833.75** | **+19.1%** | 3.9% |
| 3% | 110 of 474 | 79.1% | 0.91 | $664.35 | −5.1% | 15.0% (kill-switch) |

(At small risk the 0.01-lot minimum prevents most trades being sized; that is why few of the 474 are taken.)

## Why you should not trust this yet
1. **Win rate ≠ profit here.** Wins are tiny (avg +$3.86 at 2% risk) and losses large (avg −$10.91): one cluster of losses erases weeks of wins, as the 3% line and August show.
2. **Fragile to costs.** With spreads 1.5× wider, the 474 signals fall to 370 trades, 77.8% win rate, **PF 0.93** (negative). The "cheap" filter selects volatile moments, which is exactly when real spreads widen; my spread model is one snapshot per pair, so it may flatter this rule. This must be checked against recorded real spreads.
3. Only 8 of ~5,000 configs qualified; the 180-day check is a single window, and the four rules are variants of the same idea (overlapping signals), not four independent edges.
4. Final-window numbers are one sample: PF 1.82 on 92 trades has a wide confidence interval.

## Verdict
The 70% win-rate target is met (81%), and PF is above 1 in this window at 1–2% risk, which is the first result in this project that survived a clean hold-out. It is a promising candidate, not a proven edge: it breaks at 1.5× spreads.

Next step before any live money: forward-test on the demo account for several weeks while logging actual quoted spreads, then re-run with those real spreads.
