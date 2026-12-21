"""Per-pair strategy search (24 TA strategies x 15 stop/target geometries) for scalping on 15m and 5m, honest costs.
Selection on an early window, evaluation on a later window the selection never saw.
EXTENDED=1 COST_MODEL=live python -m forex_ai.scalp_study"""
import os, sys, time, json, warnings
warnings.filterwarnings("ignore")
os.environ.setdefault("EXTENDED", "1"); os.environ.setdefault("COST_MODEL", "live")
from multiprocessing import Pool
import numpy as np, pandas as pd
from . import config as C
from .mtf import TFData
from .backtest import quote_to_usd
from .research import load_closes
from .scalp_engine import run_tf_pair

OUT = os.path.join(C.ROOT, "results_scalp"); os.makedirs(OUT, exist_ok=True)
TS = lambda x: pd.Timestamp(x, tz="UTC")
CFG = {"15m": dict(start="2024-03-01", sel=("2024-03-01", "2026-01-01"), test=("2026-01-01", "2027-01-01")),
       "5m": dict(start="2025-12-26", sel=("2026-01-01", "2026-09-01"), test=("2026-09-01", "2027-01-01"))}


def stats(R):
    n = len(R)
    if n == 0: return dict(n=0, wr=np.nan, pf=np.nan, exp=np.nan, tot=0.0)
    w = R[R > 0].sum(); l = -R[R <= 0].sum()
    return dict(n=n, wr=float((R > 0).mean()), pf=float(w / l) if l > 0 else np.inf, exp=float(R.mean()), tot=float(R.sum()))


def work(a):
    pair, tf = a; fp = os.path.join(OUT, "cache", f"{pair}_{tf}.pkl")
    if os.path.exists(fp): return pd.read_pickle(fp)
    c = CFG[tf]; sp = C.load_spreads()[pair]["spread"]
    P = TFData(pair, tf, quote_to_usd(pair, CL), sp, TS(c["start"]).to_datetime64())
    df = run_tf_pair(P); df["tf"] = tf
    if len(df): df["entry_time"] = pd.to_datetime(df.entry_time, utc=True)
    os.makedirs(os.path.dirname(fp), exist_ok=True); df.to_pickle(fp); return df


def init():
    global CL; CL = load_closes()


def main():
    t0 = time.time(); pairs = sorted(load_closes()); rows = []
    jobs = [(p, tf) for tf in ("15m", "5m") for p in pairs]
    with Pool(4, initializer=init) as pool:
        for n, df in enumerate(pool.imap(work, jobs), 1):
            if len(df):
                tf = df.tf.iat[0]; c = CFG[tf]
                for (pair, st, sa, tr), g in df.groupby(["pair", "strategy", "sl_atr", "tp_r"]):
                    s = g[(g.entry_time >= TS(c["sel"][0])) & (g.entry_time < TS(c["sel"][1]))].R.values
                    t = g[(g.entry_time >= TS(c["test"][0])) & (g.entry_time < TS(c["test"][1]))].R.values
                    a, b = stats(s), stats(t)
                    rows.append(dict(pair=pair, tf=tf, strategy=st, sl_atr=sa, tp_r=tr, **{f"s_{k}": v for k, v in a.items()}, **{f"t_{k}": v for k, v in b.items()}))
            if n % 23 == 0: print(f"{n}/{len(jobs)} {time.time() - t0:.0f}s", flush=True)
    A = pd.DataFrame(rows); A.to_csv(os.path.join(OUT, "all_configs.csv"), index=False)
    print("configs", len(A), f"{time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
