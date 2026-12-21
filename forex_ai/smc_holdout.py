"""Backward holdout for the FROZEN SMC rules: 2021-03 .. 2023-12 (never used for any design decision).
python -m forex_ai.smc_holdout EURUSD USDCHF AUDUSD AUDJPY XAUUSD"""
import datetime as dt, json, os, sys
os.environ.setdefault("EXTENDED", "1"); os.environ.setdefault("COST_MODEL", "live")
import numpy as np, pandas as pd
from . import config as C
from .analytics import metrics, pvalue_mean_gt0
from .holdout import PrePair
from .smc import run_pair_smc, PRIMARY
from .tl_client import TradeLocker

PRE = os.path.join(C.DATA, "pre2"); S = dt.datetime(2021, 1, 1, tzinfo=dt.timezone.utc); E = dt.datetime(2024, 1, 1, tzinfo=dt.timezone.utc)


def fetch(names):
    os.makedirs(PRE, exist_ok=True); tl = TradeLocker("live", allow_live=True)           # read-only history
    for n in names:
        fp = os.path.join(PRE, f"{n}_M15.csv")
        if os.path.exists(fp): continue
        rows, cur = [], S
        while cur < E:
            nx = min(cur + dt.timedelta(days=200), E); rows += tl.history(n, "15m", int(cur.timestamp() * 1000), int(nx.timestamp() * 1000)); cur = nx
        d = pd.DataFrame(rows)
        if d.empty: print(n, "no history"); continue
        d["time"] = pd.to_datetime(d.t, unit="ms", utc=True)
        d = d.drop(columns="t").drop_duplicates("time").sort_values("time").rename(columns={"o": "open", "h": "high", "l": "low", "c": "close", "v": "volume"})
        d.to_csv(fp, index=False); print(n, len(d), d.time.min(), d.time.max(), flush=True)


def main():
    names = sys.argv[1:] or ["EURUSD", "USDCHF", "AUDUSD", "AUDJPY", "XAUUSD"]
    need = sorted(set(names) | {"USDJPY", "USDCHF"}); fetch(need)
    sp = C.load_spreads(); res = {}; allR = []
    closes = {p: pd.read_csv(os.path.join(PRE, f"{p}_M15.csv"), parse_dates=["time"]).set_index("time").close for p in need if os.path.exists(os.path.join(PRE, f"{p}_M15.csv"))}
    for p in names:
        if p not in closes: continue
        q = p[3:]; ix = closes[p].index
        conv = pd.Series(1.0, index=ix) if q == "USD" else (1 / closes["USDJPY"] if q == "JPY" else 1 / closes["USDCHF"])
        P = PrePair(p, conv, sp[p]["spread"], os.path.join(PRE, f"{p}_M15.csv"), start="2021-03-01")
        df = run_pair_smc(P, variants=(("Core", "OTE", 2.5),))
        g = df.sort_values("entry_time") if len(df) else df
        m = metrics(g.R.values) if len(g) else metrics([]); m["p"] = pvalue_mean_gt0(g.R.values) if len(g) else 1.0
        res[p] = {k: (None if isinstance(v, float) and not np.isfinite(v) else float(v)) for k, v in m.items()}; allR += g.R.tolist() if len(g) else []
        print(f"{p:7s} n={m['n']:3d} WR={m['wr']*100:5.1f}% PF={m['pf']:.2f} exp={m['exp']:+.3f}R maxDD={m['maxdd']:.1f}R p={m['p']:.3f}")
    pooled = metrics(np.array(allR)); print("POOLED", {k: round(float(v), 3) for k, v in pooled.items() if k in ("n", "wr", "pf", "exp")})
    out = os.path.join(C.ROOT, "results_smc"); os.makedirs(out, exist_ok=True)
    json.dump(dict(pairs=res, pooled={k: (None if isinstance(v, float) and not np.isfinite(v) else float(v)) for k, v in pooled.items()}), open(os.path.join(out, "holdout_2021_2023.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
