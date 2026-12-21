# SMC Sniper — all pairs + XAUUSD

*TradeLocker live-account M15 bid data · 46 instruments (45 FX pairs + XAUUSD) · rules fixed in advance (no per-pair tuning) · costs: live spreads (floor 0.25 pip), slippage, no commission.*

## Bottom line

**SMC as specified did not produce a profitable edge on this data.** Across all instruments, 684 trades (Mar 2024 – Dec 21 2026): win rate **42.4%**, profit factor **0.65**, expectancy **-0.182R**. Your requested 2026 window alone: 231 trades, win 41.1%, PF **0.63**. The 2024–25 half is just as negative (PF 0.66), so this is not a one-regime fluke.
The 60% win-rate target was **not** reached on a pooled basis, and no pair is rated **Trade**.

## Best-performing pair

**EURUSD** ranks first (score 89.2, grade A): 25 trades, win 60.0%, PF 1.89, expectancy 0.308R, max DD 2.0R; 2026 only: 6 trades, PF 2.87. Status: **Watch**.

- **Luck check:** if pairs had no individual skill, the best of 27 pairs would reach mean 0.309R (EURUSD's level) about **29%** of the time (null median best: 0.249R). FDR q-value for EURUSD: 1.00.
- **Backward holdout (Nov 2022 – Dec 2023, never used):** EURUSD gave 11 trades, PF 0.72, expectancy -0.152R — it did not hold up.
- Treat the ranking as a watch-list, not a trading signal; pair-level samples are only ~10–25 trades because SMC is deliberately selective.

## Top 10

| Pair | Trades | Win % | PF | Exp (R) | Max DD (R) | 2024-25 PF | 2026 trades | 2026 PF | q | Grade | Status |
|---|---|---|---|---|---|---|---|---|---|---|---|
| EURUSD | 25 | 60.0 | 1.89 | 0.308 | 2.0 | 1.73 | 6 | 2.87 | 1.00 | A | Watch |
| USDCHF | 24 | 62.5 | 1.48 | 0.156 | 1.9 | 1.68 | 5 | 0.80 | 1.00 | C+ | Watch |
| AUDUSD | 15 | 60.0 | 1.91 | 0.309 | 1.8 | 1.48 | 4 | 3.64 | 1.00 | C+ | Watch |
| AUDJPY | 13 | 61.5 | 1.48 | 0.130 | 1.0 | 0.97 | 6 | 2.46 | 1.00 | C+ | Watch |
| GBPAUD | 15 | 60.0 | 1.19 | 0.080 | 3.1 | 1.56 | 4 | 0.47 | 1.00 | C | Watch |
| EURJPY | 13 | 61.5 | 1.19 | 0.073 | 2.9 | 1.48 | 1 | 0.00 | 1.00 | C | Watch |
| EURHUF | 1 | 100.0 | n/a | 1.750 | 0.0 | n/a | 1 | n/a | 1.00 | D | Avoid |
| USDJPY | 14 | 50.0 | 1.01 | 0.003 | 2.0 | 1.39 | 4 | 0.57 | 1.00 | F | Watch |
| EURAUD | 9 | 66.7 | 1.02 | 0.006 | 1.5 | 0.46 | 2 | n/a | 1.00 | F | Avoid |
| USDHKD | 3 | 66.7 | 0.14 | -0.302 | 1.1 | 0.14 | 0 | n/a | 1.00 | F | Avoid |

## Gold (XAUUSD)

XAUUSD (100 oz/lot, spread ≈ $0.22): **21 trades**, win 47.6%, PF **0.73**, expectancy -0.120R, max DD 4.4R. By period: 2024-25 n=14 PF 0.91; 2026 n=7 PF 0.45.
Backward holdout (Mar–Dec 2023): n=23, PF 0.78. Gold is consistently slightly negative under these rules — no edge found.

## Sensitivity (does it depend on the exact settings?)

| Variant | Trades | Win % | PF | Exp (R) | PF 2024-25 | PF 2026 |
|---|---|---|---|---|---|---|
| Core|CE|2.5 | 722 | 43.5 | 0.71 | -0.134 | 0.76 | 0.60 |
| Core|OTE|2.0 | 684 | 42.4 | 0.66 | -0.174 | 0.68 | 0.63 |
| Core|OTE|2.5 (primary) | 684 | 42.4 | 0.65 | -0.182 | 0.66 | 0.63 |
| Core|OTE|3.0 | 684 | 42.4 | 0.65 | -0.178 | 0.66 | 0.64 |
| Strict|OTE|2.5 | 18 | 50.0 | 1.13 | 0.061 | 1.05 | 1.18 |

*Core = OTE entry, killzones, 1.1-ATR displacement + FVG, 1H bias (the skill's validated config). Strict adds the 4H premium/discount, ≥1.6R draw-on-liquidity, ATR-percentile and ADR gates — it leaves ~1 trade per pair, so it is untestable.*

## Portfolio simulation ($10,000, 0.5% risk/trade, ≤4 open, ≤2 same-direction per currency, 2% daily stop, 15% DD kill-switch)

- Mar 2024–Dec 2026: $8,483 (231 trades) — kill-switch triggered.
- 2026 window only: $8,427 (162 trades) — kill-switch triggered.

## Backward holdout of the frozen rules (Nov 2022 – Dec 2023)

| Pair | Trades | Win % | PF | Exp (R) |
|---|---|---|---|---|
| EURUSD | 11 | 36.4 | 0.72 | -0.152 |
| USDCHF | 10 | 40.0 | 0.65 | -0.216 |
| AUDUSD | 5 | 60.0 | 1.17 | 0.070 |
| AUDJPY | 7 | 71.4 | 3.19 | 0.644 |
| XAUUSD | 23 | 47.8 | 0.78 | -0.111 |
| **Pooled** | 56 | 48.2 | 0.94 | -0.027 |

## Honest notes

- Fills are conservative (trade-through limits, spread paid, stop wins ties, no target credit on the fill bar). Earlier-era costs use today's spread snapshot.
- Not modelled: news filter (no calendar data); the skill's 'round-the-clock' discretion (e.g. judging liquidity quality visually).
- The skill's earlier 70% win rate / PF 2.17 on 90 days (n=20) was a small-sample result; on 684 trades over 33 months it does not reproduce.
- Gold's contract (100 oz/lot) comes from the broker's instrument data; XAUUSD history starts Mar 2023.
