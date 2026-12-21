"""Phases 1-4: scan every pair, run the strategy tournament, walk-forward validate, grade, rank.

python -m forex_ai.research [--spread-mult 1.0]
"""
import argparse, json, os, time
import numpy as np
import pandas as pd
from . import config as C
from .backtest import PairData, run_pair, quote_to_usd
from .adaptive import Store, best_config, validate_meta_filter, learn_from_trades, detect_regime
from .analytics import metrics, pvalue_mean_gt0, boot_prob_positive, bh_qvalues, grade, wilson_lb


def load_closes():
    out = {}
    for fn in os.listdir(C.DATA):
        if fn.endswith("_M15.csv"):
            d = pd.read_csv(os.path.join(C.DATA, fn), usecols=["time", "close"], parse_dates=["time"])
            out[fn[:-8]] = d.drop_duplicates("time").set_index("time").close
    return out


def run_all(spread_mult=None, comm=None, verbose=True):
    closes = load_closes(); sp = C.load_spreads(); frames = []
    for n, pair in enumerate(sorted(closes)):
        P = PairData(pair, quote_to_usd(pair, closes), sp[pair]["spread"], spread_mult, comm)
        df = run_pair(P)
        frames.append(df)
        if verbose: print(f"[{n + 1}/{len(closes)}] {pair}: {len(df)} simulated trades", flush=True)
    return pd.concat(frames, ignore_index=True)


def cfg_key(df): return df.strategy + "|" + df.buf.astype(str) + "|" + df.tpr.astype(str)


def select_config(tr, cutoff):
    """Pick the best config for ONE pair using only trades that had already EXITED before cutoff."""
    h = tr[tr.exit_time < cutoff]
    best, best_s = None, -9
    for k, g in h.groupby("cfg"):
        if len(g) < C.MIN_TRAIN_TRADES: continue
        m = metrics(g.R.values)
        if not (m["pf"] >= C.MIN_TRAIN_PF): continue
        score = m["exp"] - g.R.std(ddof=1) / np.sqrt(len(g))           # lower-confidence expectancy
        if score > best_s: best, best_s = k, score
    return best


def walk_forward(trades):
    months = pd.date_range(C.WF_FIRST_TEST_MONTH, "2026-12-01", freq="MS", tz="UTC")
    trades = trades.copy(); trades["cfg"] = cfg_key(trades)
    oos, choices = [], []
    for pair, tr in trades.groupby("pair"):
        for i, m0 in enumerate(months):
            m1 = months[i + 1] if i + 1 < len(months) else pd.Timestamp("2027-01-01", tz="UTC")
            cfg = select_config(tr, m0)
            choices.append((pair, str(m0.date()), cfg))
            if cfg is None: continue
            sel = tr[(tr.cfg == cfg) & (tr.entry_time >= m0) & (tr.entry_time < m1)].copy()
            sel["wf_month"] = m0.strftime("%Y-%m")
            oos.append(sel)
    return (pd.concat(oos, ignore_index=True) if oos else pd.DataFrame()), pd.DataFrame(choices, columns=["pair", "month", "config"])


def build_ranking(trades, oos, closes, all_pairs=()):
    trades = trades.copy(); trades["cfg"] = cfg_key(trades)
    rows = []
    sp = C.load_spreads()
    from .features import prepare
    for pair in sorted(set(trades.pair.unique()) | set(all_pairs)):
        tr = trades[trades.pair == pair]
        # in-sample (full Jan1-Dec21) best config: OPTIMISTIC, shown for transparency only
        best, bs = None, -9
        for k, g in tr.groupby("cfg"):
            if len(g) < C.MIN_TRAIN_TRADES: continue
            m = metrics(g.R.values); sc = m["exp"] - g.R.std(ddof=1) / np.sqrt(len(g))
            if m["pf"] >= 1.0 and sc > bs: best, bs = k, sc
        if best is None:                       # nothing profitable: report the least-bad for transparency
            for k, g in tr.groupby("cfg"):
                if len(g) < C.MIN_TRAIN_TRADES: continue
                m = metrics(g.R.values)
                if m["exp"] > bs: best, bs = k, m["exp"]
        deploy, _ = best_config(tr, pd.Timestamp('2027-01-01', tz='UTC'))
        g = tr[tr.cfg == best] if best else tr.iloc[0:0]
        ins = metrics(g.sort_values("entry_time").R.values)
        o = oos[oos.pair == pair].sort_values("entry_time") if len(oos) else oos
        om = metrics(o.R.values if len(o) else [])
        mp = (o.groupby("wf_month").R.sum() > 0).mean() if len(o) else np.nan
        pv = pvalue_mean_gt0(o.R.values) if len(o) else 1.0
        sc, gr = grade(om, ins, mp)
        f = prepare(pd.read_csv(os.path.join(C.DATA, f"{pair}_M15.csv"), parse_dates=["time"]))
        last = f.iloc[-1]
        cond = {"trending": "Trending", "ranging": "Ranging", "volatile": "Volatile", "mixed": "Mixed"}[last.regime]
        hrs = None
        if len(o):
            bysess = o.assign(h=o.entry_time.dt.hour).groupby("h").R.agg(["sum", "size"])
            bysess = bysess[bysess["size"] >= 5]
            hrs = int(bysess["sum"].idxmax()) if len(bysess) else None
        rt = o.groupby("regime").R.mean().to_dict() if len(o) else {}
        rows.append(dict(pair=pair, strategy=best.split("|")[0] if best else "-", config=best or "-", deploy_config=deploy or "-",
                         is_n=ins["n"], is_wr=ins["wr"], is_pf=ins["pf"], is_exp=ins["exp"], is_maxdd=ins["maxdd"],
                         is_rr=ins["avg_rr"],
                         oos_n=om["n"], oos_wr=om["wr"], oos_pf=om["pf"], oos_exp=om["exp"], oos_maxdd=om["maxdd"],
                         oos_rr=om["avg_rr"], oos_totalR=om["total_R"], months_pos=mp,
                         oos_wr_lb=wilson_lb(int((o.R > 0).sum()), len(o)) if len(o) else np.nan,
                         p_value=pv, prob_edge=boot_prob_positive(o.R.values) if len(o) else np.nan,
                         score=sc, grade=gr, market_condition=cond, adx=float(last.adx), atr_pct=float(last.atr_pct),
                         best_hour_utc=hrs, trades_per_week=om["n"] / C.OOS_WEEKS if om["n"] else 0.0,
                         spread_pips=sp[pair]["spread"] / C.pip_size(sp[pair]["bid"]),
                         exp_trending=rt.get(0), exp_ranging=rt.get(1), exp_volatile=rt.get(2)))
    r = pd.DataFrame(rows)
    r["q_value"] = bh_qvalues(r.p_value.values)
    def status(x):
        if x.grade in ("A+", "A", "B+", "B") and x.oos_pf >= 1.15 and x.oos_exp > 0 and x.oos_n >= 20 and x.q_value < 0.25 and x.deploy_config != "-": return "Trade"
        if x.oos_n >= 10 and x.oos_pf > 1.0 and x.oos_exp > 0: return "Watch"
        return "Avoid"
    r["status"] = r.apply(status, axis=1)
    return r.sort_values("score", ascending=False).reset_index(drop=True)


def pooled(oos):
    m = metrics(oos.sort_values("entry_time").R.values)
    return {k: (None if (isinstance(v, float) and not np.isfinite(v)) else v) for k, v in m.items()}


def main():
    from .portfolio import simulate_portfolio
    ap = argparse.ArgumentParser(); ap.add_argument("--skip-stress", action="store_true"); a = ap.parse_args()
    os.makedirs(C.RESULTS, exist_ok=True)
    t0 = time.time()
    trades = run_all()
    trades.to_pickle(os.path.join(C.DATA, "all_config_trades.pkl"))
    oos, choices = walk_forward(trades)
    oos.to_pickle(os.path.join(C.DATA, "wf_oos_trades.pkl")); choices.to_csv(os.path.join(C.RESULTS, "wf_config_choices.csv"), index=False)
    rank = build_ranking(trades, oos, None, [f[:-8] for f in os.listdir(C.DATA) if f.endswith('_M15.csv')])
    rank.to_csv(os.path.join(C.RESULTS, "pair_ranking.csv"), index=False)
    summary = dict(cost_model=C.COST_MODEL, commission_rt_per_lot=C.COMMISSION_RT_PER_LOT, spread_floor_pips=C.SPREAD_FLOOR_PIPS,
                   n_pairs=int(len(rank)), n_simulated=int(len(trades)), n_oos=int(len(oos)),
                   wf_pooled=pooled(oos) if len(oos) else None)
    # portfolio simulations on walk-forward OOS trades (config chosen only from past data)
    if len(oos):
        pf_tr, bal, halted = simulate_portfolio(oos)
        pf_tr.to_csv(os.path.join(C.RESULTS, "trades_portfolio_oos.csv"), index=False)
        summary["portfolio_all_wf"] = dict(final_balance=bal, start=C.START_BALANCE, trades=len(pf_tr), halted=bool(halted), **{k: (None if isinstance(v, float) and not np.isfinite(v) else v) for k, v in metrics(pf_tr.R.values).items()})
        trade_pairs = rank[rank.status == "Trade"].pair.tolist()
        if trade_pairs:
            sub, bal2, h2 = simulate_portfolio(oos[oos.pair.isin(trade_pairs)])
            sub.to_csv(os.path.join(C.RESULTS, "trades_portfolio_trade_status_posthoc.csv"), index=False)
            summary["portfolio_trade_status_posthoc"] = dict(pairs=trade_pairs, final_balance=bal2, trades=len(sub), **{k: (None if isinstance(v, float) and not np.isfinite(v) else v) for k, v in metrics(sub.R.values).items()})
        oos["month"] = oos.wf_month
        mo = oos.groupby("month").R.agg(["size", "sum", lambda x: (x > 0).mean()]); mo.columns = ["trades", "total_R", "win_rate"]
        mo.to_csv(os.path.join(C.RESULTS, "wf_monthly.csv"))
        learn_from_trades(oos).to_csv(os.path.join(C.RESULTS, "setup_insights.csv"), index=False)
    try:
        summary["meta_filter"] = validate_meta_filter(trades.assign(cfg=cfg_key(trades)), oos, split=('2026-01-01' if C.EXT else '2026-09-01'))
    except Exception as e:
        summary["meta_filter"] = dict(adopted=False, reason=f"error: {e}")
    # stress tests: wider spreads / slippage-like cost shocks, full pipeline re-run
    if not a.skip_stress:
        st = {}
        for mult in (1.5, 2.0):
            t2 = run_all(mult, verbose=False); o2, _ = walk_forward(t2)
            st[f"spread_x{mult}"] = pooled(o2) if len(o2) else None
        summary["stress"] = st
    # persist champions + ranking snapshot for the adaptive engine
    store = Store()
    store.snapshot_rankings(rank)
    allt = trades.assign(cfg=cfg_key(trades))
    for r in rank.itertuples():
        if r.deploy_config != "-":
            g = allt[(allt.pair == r.pair) & (allt.cfg == r.deploy_config)]
            store.set_champion(r.pair, r.deploy_config, "2026-12-21", float(g.R.mean()), float(g.R.std(ddof=1)))
    json.dump(summary, open(os.path.join(C.RESULTS, "summary.json"), "w"), indent=1, default=str)
    cols = ["pair", "strategy", "is_n", "is_wr", "is_pf", "oos_n", "oos_wr", "oos_pf", "oos_exp", "oos_maxdd", "score", "grade", "status"]
    print(rank[cols].round(3).to_string())
    print(json.dumps({k: v for k, v in summary.items() if k != "meta_filter"}, indent=1, default=str)[:3000])
    print("meta:", summary["meta_filter"])
    print(f"done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
