"""Gross predictability screen: do cross-pair features (currency strength, lead-lag, momentum, time-of-day) predict the next 1h move?
Gradient-boosting trained on TRAIN, information coefficient (IC) and gross/net hit-rate on VALID and FINAL. EXTENDED=1 python -m forex_ai.alpha_ic"""
import os, json, warnings
warnings.filterwarnings("ignore"); os.environ.setdefault("EXTENDED", "1"); os.environ.setdefault("COST_MODEL", "live")
import numpy as np, pandas as pd
from scipy.stats import spearmanr
from sklearn.ensemble import HistGradientBoostingRegressor
from . import config as C
FX = ["EURUSD", "GBPUSD", "AUDUSD", "NZDUSD", "USDJPY", "USDCHF", "USDCAD", "EURGBP", "EURJPY", "GBPJPY", "AUDJPY", "EURAUD", "EURCHF", "CADJPY", "NZDJPY", "AUDNZD", "GBPCHF", "CHFJPY", "AUDCAD", "GBPAUD"]
H = 4   # forward horizon in 15m bars
def load(p):
    a = pd.read_csv(os.path.join(C.DATA, f"{p}_M15.csv"), parse_dates=["time"]); b = os.path.join(C.DATA, "pre2", f"{p}_M15.csv")
    if os.path.exists(b): a = pd.concat([pd.read_csv(b, parse_dates=["time"]), a])
    return a.drop_duplicates("time").set_index("time").sort_index()
def main():
    D = {p: load(p) for p in FX}; cl = pd.DataFrame({p: d.close for p, d in D.items()}).ffill(limit=4)
    lr = np.log(cl).diff(); atr = (np.log(pd.DataFrame({p: d.high / d.low for p, d in D.items()})).rolling(14).mean())
    spr = {p: C.load_spreads()[p]["spread"] / D[p].close.median() for p in FX}
    feats = {}
    cur = sorted({c for p in FX for c in (p[:3], p[3:])}); sg = {c: pd.DataFrame({p: (lr[p] if p[:3] == c else -lr[p]) for p in FX if c in (p[:3], p[3:])}) for c in cur}
    for n in (1, 4, 16, 64):
        cs = pd.DataFrame({c: sg[c].rolling(n).sum().mean(axis=1) for c in cur})
        for p in FX:
            feats.setdefault(f"cs{n}", {})[p] = cs[p[:3]] - cs[p[3:]]
            feats.setdefault(f"mom{n}", {})[p] = lr[p].rolling(n).sum() / atr[p]
    for p in FX: feats.setdefault("eurlead", {})[p] = lr["EURUSD"].rolling(2).sum() / atr["EURUSD"]; feats.setdefault("gbplead", {})[p] = lr["GBPUSD"].rolling(2).sum() / atr["GBPUSD"]
    rows = []
    for p in FX:
        X = pd.DataFrame({k: v[p] for k, v in feats.items()}); X["hour"] = X.index.hour; X["dow"] = X.index.dayofweek; X["atr"] = atr[p]
        X["y"] = np.log(cl[p]).shift(-H) - np.log(cl[p]); X["y"] /= atr[p]; X["pair"] = p; X["cost"] = spr[p] / atr[p]
        X = X[(X.hour >= 7) & (X.hour < 16) & (X.dow < 5)].dropna(); rows.append(X)
    X = pd.concat(rows); X = X[X.index >= "2022-12-01"]
    win = {"train": (X.index < "2024-07-01"), "valid": (X.index >= "2024-07-01") & (X.index < "2026-01-01"), "final": (X.index >= "2026-01-01")}
    fc = [c for c in X.columns if c not in ("y", "pair", "cost")]
    m = HistGradientBoostingRegressor(max_depth=3, learning_rate=0.05, max_iter=150, min_samples_leaf=400, l2_regularization=5.0, random_state=0).fit(X.loc[win["train"], fc], X.loc[win["train"], "y"].clip(-4, 4))
    out = {}
    for w, mk in win.items():
        s = X[mk]; pr = m.predict(s[fc]); ic = spearmanr(pr, s.y)[0]
        # trade only the strongest predictions; net of cost (cost in ATR units; round trip approx 2x half... we charge full spread + slippage ~1.25x spread)
        thr = np.quantile(np.abs(pr), 0.9); sel = np.abs(pr) >= thr; gross = np.sign(pr[sel]) * s.y.values[sel]; net = gross - 1.25 * s.cost.values[sel]
        out[w] = dict(n=int(mk.sum()), ic=round(float(ic), 4), top10_n=int(sel.sum()), top10_gross_ATR=round(float(gross.mean()), 4), top10_net_ATR=round(float(net.mean()), 4), top10_hit=round(float((gross > 0).mean()), 3))
    imp = {}
    print(json.dumps(out, indent=1)); json.dump(out, open(os.path.join(C.ROOT, "results_univ", "alpha_ic.json"), "w"), indent=1)
if __name__ == "__main__": main()
