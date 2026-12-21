import json, os
import pandas as pd, numpy as np
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
R = os.path.join(os.path.dirname(__file__), "..", "results_scalp")
A = pd.read_csv(os.path.join(R, "all_configs.csv")); foc = json.load(open(os.path.join(R, "focus_XAUUSD.json")))
MIN = {"15m": (60, 25), "5m": (30, 10)}
def status(r):
    if r.t_n < MIN[r.tf][1]: return "Too few test trades"
    if r.s_pf > 1.0 and r.t_pf > 1.0: return "Profitable in both windows"
    if r.t_pf > 1.0: return "Test only (selection lost)"
    return "No edge (loses on unseen data)"
def best(tf):
    B = A[(A.tf == tf) & (A.s_n >= MIN[tf][0])]
    s = B.sort_values("s_exp", ascending=False).groupby("pair").head(1).copy(); s["status"] = s.apply(status, axis=1); return s.sort_values("t_exp", ascending=False)
b15, b5 = best("15m"), best("5m")
cols = ["pair", "strategy", "sl_atr", "tp_r", "s_n", "s_wr", "s_pf", "s_exp", "t_n", "t_wr", "t_pf", "t_exp", "status"]
heads = ["Pair", "Best strategy (chosen on selection window)", "Stop (xATR)", "Target (R)", "Sel trades", "Sel win rate", "Sel PF", "Sel exp (R)", "Test trades", "Test win rate", "Test PF", "Test exp (R)", "Status"]
rob = A[(A.s_pf > 1) & (A.t_pf > 1) & (A.s_n >= 40) & (A.t_n >= 25) & (A.tf == "15m")].sort_values("t_wr", ascending=False)
strat = A[(A.s_n >= 30) & (A.t_n >= 10)].copy(); strat["t_w"] = strat.t_wr * strat.t_n
sm = strat.groupby(["tf", "strategy"]).agg(configs=("pair", "count"), sel_exp=("s_exp", "mean"), test_exp=("t_exp", "mean"), test_wr=("t_wr", "mean"), pct_test_profitable=("t_pf", lambda x: (x > 1).mean())).reset_index().sort_values("test_exp", ascending=False)
wb = Workbook()
def sheet(ws, df, heads, note=None, pct=()):
    ws.append([note or ""]); ws["A1"].font = Font(italic=True); ws.append(heads)
    for c in ws[2]: c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="1F3A5F"); c.alignment = Alignment(wrap_text=True)
    for r in df.itertuples(index=False):
        ws.append([None if (isinstance(v, float) and not np.isfinite(v)) else (round(v, 3) if isinstance(v, float) else v) for v in r])
    for j, h in enumerate(heads, 1):
        ws.column_dimensions[get_column_letter(j)].width = 40 if j == 2 else 13
        if "rate" in h.lower() or h.startswith("pct"):
            for row in ws.iter_rows(min_row=3, min_col=j, max_col=j):
                for c in row: c.number_format = "0.0%"
    ws.freeze_panes = "B3"; ws.auto_filter.ref = ws.dimensions.replace("A1", "A2") if False else f"A2:{get_column_letter(len(heads))}{ws.max_row}"
ws = wb.active; ws.title = "Best per pair 15m"; sheet(ws, b15[cols], heads, "Scalping on 15m. Strategy+geometry chosen on 2024-03..2025-12 ONLY (best expectancy, >=60 trades). 'Test' = 2026, never seen by the selection. Costs: live spreads, slippage.")
sheet(wb.create_sheet("Best per pair 5m"), b5[cols], heads, "Scalping on 5m. Chosen on Jan-Aug 2026, tested Sep-Dec 2026 (>=30 trades).")
sheet(wb.create_sheet("Win-rate leaders"), rob[["pair", "strategy", "sl_atr", "tp_r", "s_n", "s_wr", "s_pf", "t_n", "t_wr", "t_pf"]], ["Pair", "Strategy", "Stop (xATR)", "Target (R)", "Sel trades", "Sel win rate", "Sel PF", "Test trades", "Test win rate", "Test PF"],
      "15m configs with PF>1 in BOTH windows (sel>=40, test>=25 trades), sorted by 2026 win rate. Only 25 of ~4,000 qualify; gold dominates but fails the 2023 hold-out (see report).")
sheet(wb.create_sheet("Strategy scorecard"), sm, ["Timeframe", "Strategy", "Configs", "Mean sel exp (R)", "Mean test exp (R)", "Mean test win rate", "pct test-profitable"], "Average over all pairs/geometries: which TA family works at all.")
wb.save(os.path.join(R, "Scalping_Best_Strategy_Per_Pair.xlsx"))
f = lambda x, p=2: "n/a" if x is None or (isinstance(x, float) and not np.isfinite(x)) else f"{x:.{p}f}"
tbl = lambda d: "\n".join(f"| {r.pair} | {r.strategy} | {r.sl_atr}/{r.tp_r} | {r.s_n} | {r.s_wr:.0%} / {f(r.s_pf)} | {int(r.t_n)} | {('%.0f%%' % (r.t_wr * 100)) if r.t_n else 'n/a'} / {f(r.t_pf)} | {r.status} |" for r in d.itertuples())
md = ["# Scalping: best strategy per pair, and the highest-win-rate pair", "",
"**Method.** 24 technical strategies (EMA cross, RSI(2), Bollinger fade/squeeze, Donchian, MACD, Stochastic, Supertrend, Ichimoku, daily pivots, VWAP fade, London ORB, engulfing, pin bar, inside bar, ADX pullback, Fib pullback, Keltner, 3-bar momentum + my earlier sweep/FVG/session/mean-reversion/EMA-pullback) × 15 stop/target geometries × every pair, on 15m (selected 2024-03→2025-12, tested on unseen 2026) and 5m (selected Jan–Aug 2026, tested Sep–Dec). Honest fills: bid/ask, slippage, SL wins ties, flat by 20:45 UTC, no look-ahead. 20,315 configurations evaluated.", "",
"## Answer", "",
"- **Highest win rate for scalping: XAUUSD (gold), 15m EMA-pullback, 1.5×ATR stop / 0.75R target: 62.5% win rate, PF 1.27, 176 trades in 2026** (59% / PF 1.12 on 340 selection trades). Pushing the target to 0.5R lifts the win rate to ~70% (PF 1.17).",
"- **Caveat on that pick:** I found it by scanning for configs profitable in both windows, so its 2026 figures are not clean out-of-sample. A strictly blind selection (best expectancy on 2024–25) picks BB-squeeze breakout for gold, which scored PF 0.94 on 2026. Treat the pick as a hypothesis.",
"- **And it is not a proven edge.** Run back through Mar 2023–Feb 2024 (never used), the same rule has **PF 0.54, 42.8% win rate**. By year: 2023 PF 0.54, 2024 0.96, 2025 1.25, 2026 1.27, so it works in gold's 2025–26 trending regime only. Over all 668 trades: PF 0.98, ~break-even. On 5m in 2026: PF 0.88. It does beat random entries with the same geometry (random PF median 0.86), but only by returning to break-even.",
"- **For the other pairs there is no replicable scalping edge.** The best config chosen per pair on the selection window lost on unseen data: 15m: 1,523 test trades, 35% win rate, −0.14R/trade, only 5 of 32 pairs positive; 5m: 367 trades, −0.125R, 6 of 21 positive. Only 3% (15m) / 7% (5m) of all configs were profitable in selection, and the test profitable share is no better, which is what chance looks like when you search 360 combinations per pair.",
"- A 60% win rate is easy to reach (small target, wide stop) but it costs profit factor: at 0.5R targets win rates of 60–70% are common and still lose after spread. The target is a target, not demonstrated.", "",
"## Best strategy per pair, 15m (chosen on 2024–25, tested 2026)", "", "| Pair | Strategy | SL×ATR/TP R | Sel n | Sel WR / PF | Test n | Test WR / PF | Status |", "|---|---|---|---|---|---|---|---|", tbl(b15), "",
"## Strategy families, average over all pairs", "", "Best families on average on unseen data (see sheet 'Strategy scorecard'); none has a mean test expectancy above zero by a margin that survives costs.", "",
"## Files", "- `Scalping_Best_Strategy_Per_Pair.xlsx`: Best per pair 15m / 5m, Win-rate leaders, Strategy scorecard", "- `focus_XAUUSD.json`: yearly/quarterly/hourly/long-short/cost-stress/random-control detail", "- `all_configs.csv`: every pair × strategy × geometry × window", "- Re-run: `python -m forex_ai.scalp_study && python -m forex_ai.focus XAUUSD EMAPullback 1.5 0.75 && python -m forex_ai.scalp_report`", "",
"Limitations: one spread snapshot per pair (gold $0.22; 3× spread stress turns the gold result break-even), bars are bid-sourced, 5m data cover 2026 only, 360 configs per pair searched so selection-window numbers are optimistic."]
open(os.path.join(R, "SCALPING_REPORT.md"), "w").write("\n".join(md))
print(b15.head(8)[cols].round(3).to_string()); print(sm.head(8).round(3).to_string())
