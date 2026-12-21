"""Universal-rule search: strategy x regime filter x exit geometry, pooled over all pairs. TRAIN / VALID / FINAL windows.
EXTENDED=1 python -m forex_ai.univ"""
import os, time, warnings, tempfile
warnings.filterwarnings("ignore")
os.environ.setdefault("EXTENDED", "1"); os.environ.setdefault("COST_MODEL", "live")
from multiprocessing import Pool
import numpy as np, pandas as pd
from . import config as C, mtf
from .mtf import TFData
from .backtest import quote_to_usd
from .research import load_closes
from .scalp_engine import sim_signals, sim_trail
from .ta_lib import LIB

OUT = os.path.join(C.ROOT, "results_univ" + os.environ.get("MODE", "") + os.environ.get("TAG", "")); os.makedirs(OUT, exist_ok=True)
W = {"train": ("2022-11-15", "2024-07-01"), "valid": ("2024-07-01", "2026-01-01"), "final": ("2026-01-01", "2027-01-01")}
if os.environ.get("WIN180"): W = {"train": ("2022-11-15", "2025-07-01"), "valid": ("2025-07-01", "2026-06-24"), "final": ("2026-06-24", "2027-01-01")}
if os.environ.get("HIGHWR"):
    from . import scalp_engine as _se
    _se.SL_ATR = (1.5, 2.0, 2.5, 3.0); _se.TP_R = (0.15, 0.2, 0.3, 0.4, 0.5, 0.75); _se.GEOMS = [(a, b) for a in _se.SL_ATR for b in _se.TP_R]
WTS = {k: (np.datetime64(a), np.datetime64(b)) for k, (a, b) in W.items()}
FILTERS = ["none", "trend_align", "counter_trend", "adx>25", "adx<20", "atr_mid", "london", "ny", "cheap"]


def masks(P, sig):
    f = P.f; d = sig.astype(int); h4 = f.h4_trend.values; adx = f.adx.values; ap = f.atr_pct.values; hr = f.hour.values; cost = P.sp / P.atr
    return {"none": np.ones(len(d), bool), "trend_align": h4 * d > 0, "counter_trend": h4 * d < 0, "adx>25": adx > 25, "adx<20": adx < 20,
            "atr_mid": (ap > 0.3) & (ap < 0.8), "london": (hr >= 7) & (hr < 11), "ny": (hr >= 12) & (hr < 16), "cheap": cost < 0.05}


def load_pair(pair):
    path = os.path.join(C.DATA, f"{pair}_M15.csv"); pre = os.path.join(C.DATA, "pre2", f"{pair}_M15.csv")
    a = pd.read_csv(path, parse_dates=["time"])
    if os.path.exists(pre): a = pd.concat([pd.read_csv(pre, parse_dates=["time"]), a]).drop_duplicates("time").sort_values("time")
    fp = os.path.join(tempfile.gettempdir(), f"{pair}_u15.csv"); a.to_csv(fp, index=False)
    orig = mtf.tf_path; mtf.tf_path = lambda p, t: fp
    try: P = TFData(pair, "15m", quote_to_usd(pair, CL), C.load_spreads()[pair]["spread"], np.datetime64("2022-11-20"))
    finally: mtf.tf_path = orig
    cs = float(os.environ.get('COSTSCALE', '1'))
    if cs != 1.0: P.sp = P.sp * cs; P.slip = P.slip * cs
    return P


def init():
    global CL; CL = load_closes()


def work(pair):
    P = load_pair(pair); rows = []; ts = P.f.index.values
    for name, fn in LIB.items():
        try: s = np.asarray(fn(P.f), np.int8).copy()
        except Exception: continue
        s[:P.start_i] = 0
        for fl, m in masks(P, s).items():
            sg = np.where(m, s, 0).astype(np.int8)
            if not sg.any(): continue
            for (sa, tr), (e0, xi, R, d) in (sim_trail if os.environ.get('MODE') == 'trail' else sim_signals)(P, sg).items():
                if not len(e0): continue
                t = ts[e0]
                for wn, (a, b) in WTS.items():
                    r = R[(t >= a) & (t < b)]
                    if len(r): rows.append((pair, name, fl, sa, tr, wn, len(r), float(r.sum()), float(r[r > 0].sum()), float(-r[r <= 0].sum()), int((r > 0).sum())))
    return rows


def main():
    t0 = time.time(); pairs = sorted(p for p in load_closes() if os.path.exists(os.path.join(C.DATA, "pre2", f"{p}_M15.csv")) or True)
    rows = []
    with Pool(4, initializer=init) as pool:
        for n, r in enumerate(pool.imap_unordered(work, pairs), 1):
            rows += r
            if n % 8 == 0: print(f"{n}/{len(pairs)} {time.time() - t0:.0f}s", flush=True)
    A = pd.DataFrame(rows, columns=["pair", "strategy", "filter", "sl_atr", "tp_r", "win", "n", "sumR", "gw", "gl", "wins"]); A.to_pickle(os.path.join(OUT, "agg.pkl"))
    print(len(A), f"{time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
