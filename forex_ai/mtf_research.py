"""SMC Sniper on every instrument x 6 timeframes (1m,5m,15m,30m,1H,4H); pick each pair's best timeframe; top pairs only in the workbook.

Selection is honest: the best timeframe per pair is chosen on DISCOVERY (2026-01-01..08-31) and judged on VALIDATION (2026-09-01..12-21),
which the choice never saw. 15m-4H also have 2024-03..2025-12 history (reported as an extra, untouched-by-selection check).
EXTENDED=1 COST_MODEL=live python -m forex_ai.mtf_research
"""
import json, os, sys, time, warnings
warnings.filterwarnings("ignore")
os.environ.setdefault("EXTENDED", "1"); os.environ.setdefault("COST_MODEL", "live")
from multiprocessing import Pool
import numpy as np, pandas as pd
from . import config as C, reports
from .analytics import metrics, pvalue_mean_gt0, boot_prob_positive, bh_qvalues, grade, wilson_lb
from .backtest import quote_to_usd
from .portfolio import simulate_portfolio
from .research import load_closes
from .mtf import run_tf, TFS, tf_path

OUT = os.path.join(C.ROOT, "results_mtf"); CACHE = os.path.join(OUT, "cache"); os.makedirs(CACHE, exist_ok=True)
D0, D1, V0 = (pd.Timestamp(x, tz="UTC") for x in ("2026-01-01", "2026-09-01", "2026-09-01"))
START = {"1m": "2025-12-26", "5m": "2025-12-26", "15m": "2024-03-01", "30m": "2024-03-01", "1H": "2024-03-01", "4H": "2024-03-01"}
TOP_N = 10


def task(a):
    pair, tf = a; fp = os.path.join(CACHE, f"{pair}_{tf}.pkl")
    if os.path.exists(fp): return pd.read_pickle(fp)
    if not os.path.exists(tf_path(pair, tf)): return None
    sp = C.load_spreads()[pair]["spread"]; conv = quote_to_usd(pair, CLOSES)
    df = run_tf(pair, tf, conv, sp, pd.Timestamp(START[tf], tz="UTC").to_datetime64().astype("datetime64[ns]"))
    df = pd.DataFrame() if df is None else df
    df.to_pickle(fp); return df


def init():
    global CLOSES; CLOSES = load_closes()


def clean(m): return {k: (None if isinstance(v, (float, np.floating)) and not np.isfinite(v) else (float(v) if isinstance(v, (np.floating, np.integer)) else v)) for k, v in m.items()}


def main():
    t0 = time.time(); closes = load_closes(); pairs = sorted(closes)
    jobs = [(p, tf) for tf in ("4H", "1H", "30m", "15m", "5m", "1m") for p in pairs]
    with Pool(4, initializer=init) as pool:
        res = []
        for n, df in enumerate(pool.imap(task, jobs, chunksize=1), 1):
            res.append(df)
            if n % 20 == 0: print(f"{n}/{len(jobs)}  {time.time() - t0:.0f}s", flush=True)
    T = pd.concat([d for d in res if d is not None and len(d)], ignore_index=True)
    T = T[T.entry_time >= pd.Timestamp("2026-01-01", tz="UTC")].copy() if False else T
    T.to_pickle(os.path.join(OUT, "all_trades.pkl"))
    y26 = T[T.entry_time >= D0]
    # ---- per (pair, tf) matrix
    rows = []
    for (pair, tf), g in T.groupby(["pair", "tf"]):
        full = g[g.entry_time >= D0]; dis = full[full.entry_time < D1]; val = full[full.entry_time >= V0]; hist = g[g.entry_time < D0]
        md, mv, mf, mh = (metrics(x.R.values) for x in (dis, val, full, hist))
        rows.append(dict(pair=pair, tf=tf, d_n=md["n"], d_wr=md["wr"], d_pf=md["pf"], d_exp=md["exp"], v_n=mv["n"], v_wr=mv["wr"], v_pf=mv["pf"], v_exp=mv["exp"],
                         f_n=mf["n"], f_wr=mf["wr"], f_pf=mf["pf"], f_exp=mf["exp"], f_dd=mf["maxdd"], f_rr=mf["avg_rr"], f_totR=mf["total_R"],
                         h_n=mh["n"], h_pf=mh["pf"], h_exp=mh["exp"]))
    M = pd.DataFrame(rows); M.to_csv(os.path.join(OUT, "pair_tf_matrix.csv"), index=False)
    # ---- pooled by timeframe (all pairs, fixed rules) — which timeframe works at all?
    bytf = {}
    for tf in TFS:
        g = T[T.tf == tf]; f = g[g.entry_time >= D0]
        bytf[tf] = dict(full2026=clean(metrics(f.R.values)), discovery=clean(metrics(f[f.entry_time < D1].R.values)), validation=clean(metrics(f[f.entry_time >= V0].R.values)),
                        pre2026=clean(metrics(g[g.entry_time < D0].R.values)))
    # ---- choose best TF per pair on DISCOVERY only (>=8 trades), judge on validation
    ch = []
    for pair, g in M.groupby("pair"):
        el = g[g.d_n >= 8]
        if not len(el): ch.append(dict(pair=pair, tf=None)); continue
        ch.append(el.sort_values(["d_exp", "d_pf"], ascending=False).iloc[0][["pair", "tf"]].to_dict())
    C_ = pd.DataFrame(ch); sel = C_.dropna().merge(M, on=["pair", "tf"])
    pooled_sel = lambda col: T.merge(sel[["pair", "tf"]], on=["pair", "tf"])
    S = pooled_sel(None); Sv = S[S.entry_time >= V0]; Sd = S[(S.entry_time >= D0) & (S.entry_time < D1)]
    # naive baseline: random TF per pair, validation window (how much does 'pick best of 6' help vs chance?)
    rng = np.random.default_rng(1); base = []
    tfs_by_pair = {p: list(g.tf) for p, g in M.groupby("pair")}; Tv = T[T.entry_time >= V0]
    for _ in range(300):
        pick = {p: v[int(rng.integers(len(v)))] for p, v in tfs_by_pair.items()}
        v = Tv[Tv.pair.map(pick) == Tv.tf]
        base.append(v.R.mean() if len(v) else np.nan)
    summ = dict(by_tf=bytf, selection=dict(n_pairs_selected=int(len(sel)), discovery=clean(metrics(Sd.R.values)), validation=clean(metrics(Sv.R.values)),
                random_tf_validation_meanR_median=float(np.nanmedian(base)), p_selected_beats_random=float((np.array(base) < Sv.R.mean()).mean()) if len(Sv) else None))
    # ---- ranking table of best-TF per pair (full-2026 stats at chosen TF; grade uses discovery as 'in-sample')
    rk = []
    for r in sel.itertuples():
        g = T[(T.pair == r.pair) & (T.tf == r.tf) & (T.entry_time >= D0)].sort_values("entry_time")
        m = metrics(g.R.values); md = metrics(g[g.entry_time < D1].R.values); mv = metrics(g[g.entry_time >= V0].R.values)
        q = g.groupby(g.entry_time.dt.to_period("M")).R.sum(); mp = float((q > 0).mean()) if len(q) else np.nan
        sc, gr = grade(m, md, mp)
        if not (mv["n"] >= 3 and mv["pf"] > 1.0) and gr in ("A+", "A", "B+", "B"): gr, sc = "C+", min(sc, 63.9)       # must survive the unseen validation window
        sp = C.load_spreads()[r.pair]
        rk.append(dict(pair=r.pair, strategy=f"SMC-Sniper @ {r.tf}", best_tf=r.tf, config=f"SMC-Sniper @ {r.tf}", deploy_config=f"SMC-Sniper @ {r.tf}",
                       is_n=md["n"], is_wr=md["wr"], is_pf=md["pf"], is_exp=md["exp"], is_maxdd=md["maxdd"], is_rr=md["avg_rr"],
                       oos_n=m["n"], oos_wr=m["wr"], oos_pf=m["pf"], oos_exp=m["exp"], oos_maxdd=m["maxdd"], oos_rr=m["avg_rr"], oos_totalR=m["total_R"], months_pos=mp,
                       oos_wr_lb=wilson_lb(int((g.R > 0).sum()), len(g)) if len(g) else np.nan, p_value=pvalue_mean_gt0(g.R.values) if len(g) else 1.0,
                       prob_edge=boot_prob_positive(g.R.values) if len(g) else np.nan, score=sc, grade=gr,
                       best_hour_utc=g.groupby("hour").R.sum().idxmax() if len(g) >= 8 else None, spread_pips=sp["spread"] / C.pip_size(sp["bid"]),
                       y26_n=mv["n"], y26_wr=mv["wr"], y26_pf=mv["pf"], y26_exp=mv["exp"], tp1_rate=float(g.tp1_hit.mean()) if len(g) else np.nan, market_condition="n/a"))
    R = pd.DataFrame(rk); R["q_value"] = bh_qvalues(R.p_value.values)
    def status(x):
        if x.grade in ("A+", "A", "B+", "B") and x.oos_pf >= 1.15 and x.oos_exp > 0 and x.oos_n >= 25 and x.q_value < 0.25 and x.is_pf > 1 and x.y26_pf > 1: return "Trade"
        if x.oos_n >= 10 and x.oos_pf > 1.0 and x.oos_exp > 0 and x.y26_pf > 1: return "Watch"
        return "Avoid"
    R["status"] = R.apply(status, axis=1); R = R.sort_values("score", ascending=False).reset_index(drop=True)
    from .features import prepare
    for i, x in R.iterrows():
        last = prepare(pd.read_csv(tf_path(x.pair, x.best_tf), parse_dates=["time"]).tail(1500)).iloc[-1]
        R.loc[i, "market_condition"] = {"trending": "Trending", "ranging": "Ranging", "volatile": "Volatile", "mixed": "Mixed"}[last.regime]
    R.to_csv(os.path.join(OUT, "pair_ranking_all.csv"), index=False)
    top = R.head(TOP_N).copy(); top.to_csv(os.path.join(OUT, "pair_ranking_top.csv"), index=False)
    # ---- portfolio / trade log of the top pairs at their best TF (2026)
    TT = T.merge(top[["pair", "best_tf"]].rename(columns={"best_tf": "tf"}), on=["pair", "tf"]); TT = TT[TT.entry_time >= D0].copy()
    TT["strategy"] = "SMC-Sniper @ " + TT.tf
    pf, bal, halted = simulate_portfolio(TT.sort_values("entry_time")); pf.to_csv(os.path.join(OUT, "trades_top_portfolio.csv"), index=False)
    summ["top_pairs_pooled_2026"] = clean(metrics(TT.R.values)); summ["top_portfolio"] = dict(final_balance=float(bal), trades=int(len(pf)), halted=bool(halted))
    summ["top_pairs_validation"] = clean(metrics(TT[TT.entry_time >= V0].R.values)); summ["n_trades_total"] = int(len(T))
    json.dump(summ, open(os.path.join(OUT, "summary.json"), "w"), indent=1, default=str)
    # ---- workbook: reuse the standard builder, then add Top-pairs + Timeframe-matrix sheets
    from openpyxl import load_workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    xl = os.path.join(OUT, "SMC_MTF_Top_Pairs.xlsx")
    pf["Strategy"] = pf["Strategy"]
    reports.build_xlsx(top, summ, pf, xl, title=f"SMC Sniper — top {TOP_N} pairs at their best timeframe (2026-01-01 .. 2026-12-21)", is_name="Disc", oos_name="2026",
                       source="SMC-Sniper fixed rules, best TF per pair", note="Best timeframe per pair chosen on Jan-Aug 2026 only; 'Disc' = that selection window (optimistic). Win rate/PF/DD/R:R/Trades = full 2026. "
                       "Sep-Dec 2026 (unseen by the selection) is on the 'Timeframe Matrix' sheet and in column V-PF. Live-account spreads, slippage, no commission.")
    wb = load_workbook(xl); ws = wb["Timeframe Matrix"] if "Timeframe Matrix" in wb.sheetnames else wb.create_sheet("Timeframe Matrix")
    heads = ["Pair", "Timeframe", "Chosen?", "Disc trades", "Disc WR", "Disc PF", "Valid trades", "Valid WR", "Valid PF", "2026 trades", "2026 WR", "2026 PF", "2026 Exp (R)", "2026 MaxDD (R)", "Pre-2026 trades", "Pre-2026 PF"]
    for j, h in enumerate(heads, 1):
        c = ws.cell(1, j, h); c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="1F3A5F"); c.alignment = Alignment(wrap_text=True)
    k = 2
    for p, bt in zip(top.pair, top.best_tf):
        for tf in TFS:
            r = M[(M.pair == p) & (M.tf == tf)]
            if not len(r): vals = [p, tf, "", 0, None, None, 0, None, None, 0, None, None, None, None, 0, None]
            else:
                r = r.iloc[0]; f = lambda v: None if pd.isna(v) else float(v)
                vals = [p, tf, "BEST" if tf == bt else "", int(r.d_n), f(r.d_wr), f(r.d_pf), int(r.v_n), f(r.v_wr), f(r.v_pf), int(r.f_n), f(r.f_wr), f(r.f_pf), f(r.f_exp), f(r.f_dd), int(r.h_n), f(r.h_pf)]
            for j, v in enumerate(vals, 1):
                c = ws.cell(k, j, v)
                if j in (5, 8, 11): c.number_format = "0.0%"
                elif j in (6, 9, 12, 13, 14, 16): c.number_format = "0.00"
                if tf == bt: c.fill = PatternFill("solid", fgColor="DDEBF7")
            k += 1
    ws.freeze_panes = "C2"; ws.auto_filter.ref = f"A1:P{k - 1}"
    for j, w in enumerate([10, 10, 9, 9, 9, 9, 9, 9, 9, 9, 9, 9, 10, 11, 10, 10], 1): ws.column_dimensions[chr(64 + j)].width = w
    wb.save(xl)
    print(R.head(15)[["pair", "best_tf", "oos_n", "oos_wr", "oos_pf", "oos_exp", "is_pf", "y26_n", "y26_pf", "q_value", "score", "grade", "status"]].round(3).to_string())
    print(json.dumps(summ["selection"], indent=1)); print({tf: (bytf[tf]["full2026"]["n"], round(bytf[tf]["full2026"]["pf"] or 0, 3)) for tf in TFS})
    print(f"done {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
