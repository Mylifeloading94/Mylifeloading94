# forex_ai — Forex intelligence system (research + paper/demo trading)

Credentials come from env vars only: `TL_EMAIL`, `TL_PASSWORD`, `TL_SERVER` (never commit them).

| Step | Command |
|---|---|
| 1. Download broker history (read-only) | `COST_MODEL=live python -m forex_ai.fetch_data` |
| 2. Scan, backtest, walk-forward, grade | `COST_MODEL=live python -m forex_ai.research` |
| 3. Excel journal + HTML dashboard + REPORT.md | `COST_MODEL=live python -m forex_ai.reports` |
| Extra validation 2024–26 | `python -m forex_ai.extend_data` then `EXTENDED=1 python -m forex_ai.research` |
| Frozen-config backward holdout | `python -m forex_ai.holdout USDCHF AUDJPY CADJPY` |
| Edge diagnostics (random baseline, factors) | `python -m forex_ai.diagnostics`, `python -m forex_ai.factor_study` |
| SMC Sniper on all pairs + XAUUSD | `python -m forex_ai.smc_research` (outputs in `results_smc/`), `python -m forex_ai.smc_holdout EURUSD XAUUSD` |
| Paper trade (no orders) | `python -m forex_ai.trader --once` / `--loop` |
| Demo orders (demo host only) | `ENABLE_EXECUTION=1 python -m forex_ai.trader --loop --mode demo --confirm-demo` |

Safety: paper by default; demo orders need two explicit opt-ins and only go to the demo host; there is **no live order path**.
Outputs: `results/` (2026 window, live-account costs), `results_ext/` (2024–26), `results_demo/` (raw-spread demo costs). Read `results/REPORT.md` first.
