"""Deep validation of one (pair, strategy, geometry): out-of-time history, yearly/quarterly stability, long vs short, hours,
cost stress, random-entry control, 5m check.   EXTENDED=1 python -m forex_ai.focus XAUUSD "EMAPullback" 1.5 0.75"""
import os, sys, json, warnings, tempfile
warnings.filterwarnings("ignore")
os.environ.setdefault("EXTENDED", "1"); os.environ.setdefault("COST_MODEL", "live")
import numpy as np, pandas as pd
from . import config as C, mtf
from .mtf import TFData
from .backtest import quote_to_usd
from .research import load_closes
from .scalp_engine import sim_signals
from .ta_lib import LIB


def pf(R):
    R = np.asarray(R); l = -R[R <= 0].sum(); return float(R[R > 0].sum() / l) if l > 0 else np.inf
def st(R):
    R = np.asarray(R); return dict(n=len(R), wr=round(float((R > 0).mean()), 3) if len(R) else None, pf=round(pf(R), 2) if len(R) else None, exp=round(float(R.mean()), 3) if len(R) else None, totR=round(float(R.sum()), 1))


def load(pair, tf="15m", scale=1.0):
    cl = load_closes(); sp = C.load_spreads()[pair]["spread"]
    path = mtf.tf_path(pair, tf)
    if tf == "15m":                                     # prepend the 2023-03..2024-02 history (never used for selection)
        pre = os.path.join(C.DATA, "pre2", f"{pair}_M15.csv")
        if os.path.exists(pre):
            a = pd.read_csv(pre, parse_dates=["time"]); b = pd.read_csv(path, parse_dates=["time"])
            d = pd.concat([a, b]).drop_duplicates("time").sort_values("time"); path = os.path.join(tempfile.gettempdir(), f"{pair}_full15.csv"); d.to_csv(path, index=False)
    orig = mtf.tf_path; mtf.tf_path = lambda p, t: path
    try: P = TFData(pair, tf, quote_to_usd(pair, cl), sp, np.datetime64("2023-03-20") if tf == "15m" else np.datetime64("2025-12-26"))
    finally: mtf.tf_path = orig
    if scale != 1.0: P.sp = P.sp * scale; P.slip = np.maximum(0.2 * P.pip, C.SLIP_SPREAD_FRAC * P.sp)
    return P


def trades(P, name, sa, tr, sig=None):
    s = LIB[name](P.f) if sig is None else sig; s = np.asarray(s, np.int8).copy(); s[:P.start_i] = 0
    e0, xi, R, d = sim_signals(P, s)[(sa, tr)]
    return pd.DataFrame(dict(t=P.f.index[e0], R=R, d=d, hour=P.f.hour.values[e0], reg=P.f.regime.values[e0]))


def main(pair, name, sa, tr):
    out = {"pair": pair, "strategy": name, "sl_atr": sa, "tp_r": tr}; P = load(pair); T = trades(P, name, sa, tr)
    out["all"] = st(T.R)
    out["by_year"] = {str(y): st(g.R) for y, g in T.groupby(T.t.dt.year)}
    out["by_half"] = {f"{y}H{1 + (m > 6)}": st(g.R) for (y, m), g in T.groupby([T.t.dt.year, T.t.dt.month]) for _ in [0]} if False else {}
    q = T.groupby(T.t.dt.to_period("Q")).R.agg(["count", lambda x: (x > 0).mean(), lambda x: pf(x)]); out["by_quarter"] = {str(k): [int(v.iloc[0]), round(v.iloc[1], 3), round(v.iloc[2], 2)] for k, v in q.iterrows()}
    out["long"] = st(T[T.d > 0].R); out["short"] = st(T[T.d < 0].R)
    out["by_hour"] = {int(h): st(g.R) for h, g in T.groupby("hour")}; out["by_regime"] = {k: st(g.R) for k, g in T.groupby("reg")}
    out["holdout_2023_03_to_2024_02"] = st(T[T.t < pd.Timestamp("2024-03-01", tz="UTC")].R)
    out["cost_stress"] = {}
    for sc in (1.0, 1.5, 2.0, 3.0):
        Ps = load(pair, scale=sc); out["cost_stress"][f"x{sc}"] = st(trades(Ps, name, sa, tr).R)
    # random-entry control: same number of signals per session hour/direction randomised, same geometry
    base = LIB[name](P.f); idx = np.flatnonzero(base[:] != 0); rng = np.random.default_rng(3)
    sess = np.flatnonzero(((P.f.hour >= 6) & (P.f.hour < 17) & (P.f.dow < 5)).values & (np.arange(len(P.f)) >= P.start_i)); pfs, wrs = [], []
    for _ in range(150):
        s = np.zeros(len(P.f), np.int8); pick = rng.choice(sess, len(idx), replace=False); s[pick] = rng.choice([-1, 1], len(pick))
        R = trades(P, name, sa, tr, sig=s).R.values; pfs.append(pf(R)); wrs.append((R > 0).mean())
    out["random_control"] = dict(pf_median=round(float(np.median(pfs)), 2), pf_p95=round(float(np.percentile(pfs, 95)), 2), wr_median=round(float(np.median(wrs)), 3),
                                 p_random_beats_real=round(float((np.array(pfs) >= pf(T.R)).mean()), 3))
    rs = np.random.default_rng(5).choice(T.R.values, (4000, len(T))); out["bootstrap_pf_ci"] = [round(float(x), 2) for x in np.percentile([pf(x) for x in rs[:1000]], [5, 50, 95])]
    # neighbours (plateau check)
    out["neighbours"] = {f"SL{a}xATR/TP{b}R": st(trades(P, name, a, b).R) for a in (1.0, 1.5) for b in (0.5, 0.75, 1.0, 1.5)}
    try:
        P5 = load(pair, "5m"); T5 = trades(P5, name, sa, tr); out["tf5m_2026"] = st(T5.R)
    except Exception as e: out["tf5m_2026"] = str(e)
    print(json.dumps(out, indent=1, default=str)); json.dump(out, open(os.path.join(C.ROOT, "results_scalp", f"focus_{pair}.json"), "w"), indent=1, default=str)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], float(sys.argv[3]), float(sys.argv[4]))
