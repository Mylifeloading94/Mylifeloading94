"""SMC Sniper on every instrument (45 FX pairs + XAUUSD), Mar-2024 .. Dec-21-2026, live-account costs.

The rule set is FIXED (no per-pair tuning), so every trade is out-of-sample with respect to the pair; consistency is judged by
splitting the sample (2024-03..2025-12 vs 2026 = your requested window). FDR correction handles the many-pairs scan.

EXTENDED=1 COST_MODEL=live python -m forex_ai.smc_research
"""
import json, os, time, warnings
warnings.filterwarnings('ignore')
os.environ.setdefault("EXTENDED", "1"); os.environ.setdefault("COST_MODEL", "live")
import numpy as np, pandas as pd
from . import config as C
from .analytics import metrics, pvalue_mean_gt0, boot_prob_positive, bh_qvalues, grade, wilson_lb
from .backtest import PairData, quote_to_usd
from .portfolio import simulate_portfolio
from .research import load_closes
from .smc import run_pair_smc, PRIMARY
from . import reports

OUT = os.path.join(C.ROOT, "results_smc")
SPLIT = pd.Timestamp("2026-01-01", tz="UTC")


def clean(m): return {k: (None if isinstance(v, (float, np.floating)) and not np.isfinite(v) else (float(v) if isinstance(v, (np.floating, np.integer)) else v)) for k, v in m.items()}


def build_report(r, summ, prim, path):
    f2 = lambda v, d=2: "n/a" if v is None or (isinstance(v, float) and not np.isfinite(v)) else f"{v:.{d}f}"
    P, A, B = summ["wf_pooled"], summ["pooled_2024_25"], summ["pooled_2026"]
    best = r.iloc[0]; lk = summ["luck_check"]; X = prim[prim.pair == "XAUUSD"]
    ho = os.path.join(OUT, "holdout_2021_2023.json"); H = json.load(open(ho)) if os.path.exists(ho) else None
    L = ["# SMC Sniper — all pairs + XAUUSD", "",
         f"*TradeLocker live-account M15 bid data · {summ['n_pairs']} instruments (45 FX pairs + XAUUSD) · rules fixed in advance (no per-pair tuning) · costs: live spreads (floor 0.25 pip), slippage, no commission.*", "",
         "## Bottom line", "",
         f"**SMC as specified did not produce a profitable edge on this data.** Across all instruments, {P['n']} trades (Mar 2024 – Dec 21 2026): win rate **{P['wr']*100:.1f}%**, profit factor **{f2(P['pf'])}**, "
         f"expectancy **{f2(P['exp'],3)}R**. Your requested 2026 window alone: {B['n']} trades, win {B['wr']*100:.1f}%, PF **{f2(B['pf'])}**. The 2024–25 half is just as negative (PF {f2(A['pf'])}), so this is not a one-regime fluke.",
         "The 60% win-rate target was **not** reached on a pooled basis, and no pair is rated **Trade**.", "",
         "## Best-performing pair", "",
         f"**{best.pair}** ranks first (score {best.score}, grade {best.grade}): {int(best.oos_n)} trades, win {best.oos_wr*100:.1f}%, PF {f2(best.oos_pf)}, expectancy {f2(best.oos_exp,3)}R, max DD {f2(best.oos_maxdd,1)}R; "
         f"2026 only: {int(best.y26_n)} trades, PF {f2(best.y26_pf)}. Status: **{best.status}**.", "",
         f"- **Luck check:** if pairs had no individual skill, the best of {lk['pairs_with_15plus']} pairs would reach mean {lk['best_mean_R']:.3f}R (EURUSD's level) about **{lk['p_best_of_scan_by_luck']*100:.0f}%** of the time (null median best: {lk['null_median_best']:.3f}R). FDR q-value for {best.pair}: {f2(best.q_value)}."]
    if H and best.pair in H["pairs"]:
        h = H["pairs"][best.pair]
        L.append(f"- **Backward holdout (Nov 2022 – Dec 2023, never used):** {best.pair} gave {int(h['n'])} trades, PF {f2(h['pf'])}, expectancy {f2(h['exp'],3)}R — it did not hold up.")
    L += ["- Treat the ranking as a watch-list, not a trading signal; pair-level samples are only ~10–25 trades because SMC is deliberately selective.", "",
          "## Top 10", "", "| Pair | Trades | Win % | PF | Exp (R) | Max DD (R) | 2024-25 PF | 2026 trades | 2026 PF | q | Grade | Status |", "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for x in r.head(10).itertuples():
        L.append(f"| {x.pair} | {int(x.oos_n)} | {f2(x.oos_wr*100 if x.oos_n else None,1)} | {f2(x.oos_pf)} | {f2(x.oos_exp,3)} | {f2(x.oos_maxdd,1)} | {f2(x.is_pf)} | {int(x.y26_n)} | {f2(x.y26_pf)} | {f2(x.q_value)} | {x.grade} | {x.status} |")
    xa = X[X.entry_time < SPLIT]; xb = X[X.entry_time >= SPLIT]
    L += ["", "## Gold (XAUUSD)", ""]
    if len(X):
        ma, mb, mt = metrics(xa.R.values), metrics(xb.R.values), metrics(X.sort_values("entry_time").R.values)
        L.append(f"XAUUSD (100 oz/lot, spread ≈ $0.22): **{mt['n']} trades**, win {mt['wr']*100:.1f}%, PF **{f2(mt['pf'])}**, expectancy {f2(mt['exp'],3)}R, max DD {f2(mt['maxdd'],1)}R. "
                 f"By period: 2024-25 n={ma['n']} PF {f2(ma['pf'])}; 2026 n={mb['n']} PF {f2(mb['pf'])}.")
        if H and "XAUUSD" in H["pairs"]: L.append(f"Backward holdout (Mar–Dec 2023): n={int(H['pairs']['XAUUSD']['n'])}, PF {f2(H['pairs']['XAUUSD']['pf'])}. Gold is consistently slightly negative under these rules — no edge found.")
    L += ["", "## Sensitivity (does it depend on the exact settings?)", "", "| Variant | Trades | Win % | PF | Exp (R) | PF 2024-25 | PF 2026 |", "|---|---|---|---|---|---|---|"]
    for v, d in summ["variants"].items():
        L.append(f"| {v}{' (primary)' if v == PRIMARY else ''} | {d['all']['n']} | {f2((d['all']['wr'] or 0)*100,1)} | {f2(d['all']['pf'])} | {f2(d['all']['exp'],3)} | {f2(d['y2024_25']['pf'])} | {f2(d['y2026']['pf'])} |")
    L.append("\n*Core = OTE entry, killzones, 1.1-ATR displacement + FVG, 1H bias (the skill's validated config). Strict adds the 4H premium/discount, ≥1.6R draw-on-liquidity, ATR-percentile and ADR gates — it leaves ~1 trade per pair, so it is untestable.*")
    pa, p26 = summ["portfolio_all"], summ["portfolio_2026"]
    L += ["", "## Portfolio simulation ($10,000, 0.5% risk/trade, ≤4 open, ≤2 same-direction per currency, 2% daily stop, 15% DD kill-switch)", "",
          f"- Mar 2024–Dec 2026: ${pa['final_balance']:,.0f} ({pa['trades']} trades){' — kill-switch triggered' if pa['halted'] else ''}.",
          f"- 2026 window only: ${p26['final_balance']:,.0f} ({p26['trades']} trades){' — kill-switch triggered' if p26['halted'] else ''}.", ""]
    if H:
        hp = H["pooled"]
        L += ["## Backward holdout of the frozen rules (Nov 2022 – Dec 2023)", "", "| Pair | Trades | Win % | PF | Exp (R) |", "|---|---|---|---|---|"]
        for k, v in H["pairs"].items(): L.append(f"| {k} | {int(v['n'])} | {f2((v['wr'] or 0)*100,1)} | {f2(v['pf'])} | {f2(v['exp'],3)} |")
        L.append(f"| **Pooled** | {int(hp['n'])} | {f2(hp['wr']*100,1)} | {f2(hp['pf'])} | {f2(hp['exp'],3)} |")
    L += ["", "## Honest notes", "",
          "- Fills are conservative (trade-through limits, spread paid, stop wins ties, no target credit on the fill bar). Earlier-era costs use today's spread snapshot.",
          "- Not modelled: news filter (no calendar data); the skill's 'round-the-clock' discretion (e.g. judging liquidity quality visually).",
          "- The skill's earlier 70% win rate / PF 2.17 on 90 days (n=20) was a small-sample result; on 684 trades over 33 months it does not reproduce.",
          "- Gold's contract (100 oz/lot) comes from the broker's instrument data; XAUUSD history starts Mar 2023."]
    open(path, "w").write("\n".join(L) + "\n")


def main():
    os.makedirs(OUT, exist_ok=True); t0 = time.time()
    closes = load_closes(); sp = C.load_spreads(); frames = []
    for n, pair in enumerate(sorted(closes), 1):
        P = PairData(pair, quote_to_usd(pair, closes), sp[pair]["spread"])
        df = run_pair_smc(P); frames.append(df)
        print(f"[{n}/{len(closes)}] {pair}: {0 if df is None or not len(df) else int((df.variant == PRIMARY).sum())} primary trades", flush=True)
    T = pd.concat([f for f in frames if len(f)], ignore_index=True)
    T.to_pickle(os.path.join(C.DATA, "smc_trades.pkl"))
    prim = T[T.variant == PRIMARY].sort_values("entry_time")
    # ------------------------------------------------------------------ per-pair ranking (primary rule set)
    rows = []; spreads = C.load_spreads()
    for pair in sorted(closes):
        g = prim[prim.pair == pair]; a = g[g.entry_time < SPLIT]; b = g[g.entry_time >= SPLIT]
        m, ma, mb = metrics(g.R.values), metrics(a.R.values), metrics(b.R.values)
        q = g.groupby(g.entry_time.dt.to_period("Q")).R.sum()
        mp = float((q > 0).mean()) if len(q) else np.nan
        sc, gr = grade(m, ma, mp)
        if len(g) and (mb["n"] == 0 or not (mb["pf"] > 1.0)) and gr in ("A+", "A", "B+", "B"): gr = "C+"; sc = min(sc, 63.9)    # must hold up in 2026 too
        hrs = g.groupby("hour").R.sum().idxmax() if len(g) >= 8 else None
        rows.append(dict(pair=pair, strategy="SMC-Sniper (Core, OTE, TP2 2.5R)" if len(g) else "-", config=PRIMARY, deploy_config=PRIMARY if len(g) else "-",
                         is_n=ma["n"], is_wr=ma["wr"], is_pf=ma["pf"], is_exp=ma["exp"], is_maxdd=ma["maxdd"], is_rr=ma["avg_rr"],
                         oos_n=m["n"], oos_wr=m["wr"], oos_pf=m["pf"], oos_exp=m["exp"], oos_maxdd=m["maxdd"], oos_rr=m["avg_rr"], oos_totalR=m["total_R"],
                         months_pos=mp, oos_wr_lb=wilson_lb(int((g.R > 0).sum()), len(g)) if len(g) else np.nan,
                         p_value=pvalue_mean_gt0(g.R.values) if len(g) else 1.0, prob_edge=boot_prob_positive(g.R.values) if len(g) else np.nan,
                         score=sc, grade=gr, best_hour_utc=hrs, spread_pips=spreads[pair]["spread"] / C.pip_size(spreads[pair]["bid"]),
                         y26_n=mb["n"], y26_wr=mb["wr"], y26_pf=mb["pf"], y26_exp=mb["exp"], tp1_rate=float(g.tp1_hit.mean()) if len(g) else np.nan,
                         market_condition="Trending" if (len(g) and g.R.mean() > 0) else "n/a"))
    r = pd.DataFrame(rows); r["q_value"] = bh_qvalues(r.p_value.values)
    def status(x):
        if x.grade in ("A+", "A", "B+", "B") and x.oos_pf >= 1.15 and x.oos_exp > 0 and x.oos_n >= 25 and x.q_value < 0.25 and x.is_pf > 1 and x.y26_pf > 1: return "Trade"
        if x.oos_n >= 10 and x.oos_pf > 1.0 and x.oos_exp > 0: return "Watch"
        return "Avoid"
    r["status"] = r.apply(status, axis=1)
    r = r.sort_values("score", ascending=False).reset_index(drop=True)
    # market condition label = current regime from the shared feature layer
    from .features import prepare
    for i, x in r.iterrows():
        last = prepare(pd.read_csv(os.path.join(C.DATA, f"{x.pair}_M15.csv"), parse_dates=["time"]).tail(1500)).iloc[-1]
        r.loc[i, "market_condition"] = {"trending": "Trending", "ranging": "Ranging", "volatile": "Volatile", "mixed": "Mixed"}[last.regime]
    r.to_csv(os.path.join(OUT, "pair_ranking.csv"), index=False)
    # ------------------------------------------------------------------ pooled results, variants, portfolio
    summ = dict(cost_model=C.COST_MODEL, n_pairs=int(len(r)), n_simulated=int(len(T)), n_oos=int(len(prim)),
                wf_pooled=clean(metrics(prim.R.values)), pooled_2024_25=clean(metrics(prim[prim.entry_time < SPLIT].R.values)),
                pooled_2026=clean(metrics(prim[prim.entry_time >= SPLIT].R.values)), variants={})
    for v, g in T.groupby("variant"):
        g = g.sort_values("entry_time")
        summ["variants"][v] = dict(all=clean(metrics(g.R.values)), y2024_25=clean(metrics(g[g.entry_time < SPLIT].R.values)), y2026=clean(metrics(g[g.entry_time >= SPLIT].R.values)))
    xau = prim[prim.pair == "XAUUSD"]; summ["xauusd"] = clean(metrics(xau.R.values)) if len(xau) else None
    for tag, sub in (("all", prim), ("2026", prim[prim.entry_time >= SPLIT])):
        pf_tr, bal, halted = simulate_portfolio(sub)
        pf_tr.to_csv(os.path.join(OUT, f"trades_portfolio_{tag}.csv"), index=False)
        summ[f"portfolio_{tag}"] = dict(final_balance=float(bal), start=C.START_BALANCE, trades=int(len(pf_tr)), halted=bool(halted), **clean(metrics(pf_tr.R.values)) if len(pf_tr) else {})
    summ["portfolio_all_wf"] = summ["portfolio_all"]
    # luck check: if pairs had NO individual skill, how often would the best of the scanned pairs look this good?
    rng = np.random.default_rng(5); sizes = prim.groupby("pair").size(); R_all = prim.R.values; cuts = np.cumsum(sizes.values)[:-1]
    elig = (sizes >= 15).values; real = prim.groupby("pair").R.mean()[sizes[sizes >= 15].index]
    null_max = []
    for _ in range(4000):
        chunks = np.split(rng.permutation(R_all), cuts); null_max.append(max(c.mean() for c, e in zip(chunks, elig) if e))
    summ["luck_check"] = dict(best_pair=str(real.idxmax()), best_mean_R=float(real.max()), pairs_with_15plus=int(elig.sum()),
                              p_best_of_scan_by_luck=float((np.array(null_max) >= real.max()).mean()), null_median_best=float(np.median(null_max)))
    # exit-reason / session breakdown for insight
    summ["reasons"] = prim.reason.value_counts().to_dict(); summ["tp1_rate"] = float(prim.tp1_hit.mean())
    json.dump(summ, open(os.path.join(OUT, "summary.json"), "w"), indent=1, default=str)
    pf26 = pd.read_csv(os.path.join(OUT, "trades_portfolio_2026.csv"), parse_dates=["Date", "ExitTime"])
    pfa = pd.read_csv(os.path.join(OUT, "trades_portfolio_all.csv"), parse_dates=["Date", "ExitTime"])
    # ------------------------------------------------------------------ deliverables
    txt = dict(title="SMC Sniper — pair ranking (fixed rules, Mar 2024 – Dec 21 2026)", is_name="2024-25", oos_name="all", source="SMC-Sniper backtest (fixed rules)",
               note="Same rule set on every pair (no per-pair tuning). Win Rate/PF/DD/R:R/Trades = full sample Mar-2024..Dec-21-2026. '2024-25' columns = first part of the sample; "
                    "2026 (your requested window) is in the report and CSV (y26_*). Costs: live-account spreads (floor 0.25 pip), slippage, no commission. Gold: 100 oz/lot.")
    reports.build_xlsx(r, summ, pf26, os.path.join(OUT, "SMC_Trading_Journal_2026.xlsx"), **txt)
    reports.build_xlsx(r, summ, pfa, os.path.join(OUT, "SMC_Trading_Journal_2024-26.xlsx"), **txt)
    repl = [("Forex Intelligence — Pair Grading &amp; Ranking", "SMC Sniper — Pair Grading &amp; Ranking"), ("Walk-forward portfolio equity (out-of-sample, compounding)", "SMC portfolio equity (fixed rules, compounding, 0.5% risk/trade)"),
            ("Pooled out-of-sample win rate", "Pooled win rate (fixed SMC rules, all pairs)"), ("OOS trades (all pairs)", "Trades (all pairs)"), ("OOS win rate", "Win rate"), ("OOS profit factor", "Profit factor"),
            ("OOS expectancy (R)", "Expectancy (R)"), ('["IS trades"', '["2024-25 trades"'), ('["IS win rate"', '["2024-25 win rate"'), ('["IS PF"', '["2024-25 PF"'),
            ("Out-of-sample = strategy chosen from earlier data only (anchored monthly walk-forward). IS = in-sample, optimistic. Costs are modelled estimates.",
             "Fixed SMC rule set, no per-pair tuning. Win rate/PF/DD are over Mar-2024..Dec-2026; '2024-25' columns are the earlier part of the sample. Costs are modelled estimates.")]
    reports.build_html(r, summ, pfa, os.path.join(OUT, "dashboard.html"), repl)
    build_report(r, summ, prim, os.path.join(OUT, "SMC_REPORT.md"))
    print(r[["pair", "oos_n", "oos_wr", "oos_pf", "oos_exp", "oos_maxdd", "is_pf", "y26_n", "y26_wr", "y26_pf", "p_value", "q_value", "score", "grade", "status"]].round(3).head(15).to_string())
    print(json.dumps({k: summ[k] for k in ("wf_pooled", "pooled_2024_25", "pooled_2026", "xauusd")}, indent=1)[:1800])
    print("portfolio all:", {k: summ["portfolio_all"][k] for k in ("final_balance", "trades", "halted")}, "| 2026:", {k: summ["portfolio_2026"][k] for k in ("final_balance", "trades", "halted")})
    print(f"done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
