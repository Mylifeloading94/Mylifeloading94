"""Backward holdout: test the FROZEN deployment configs of the leading pairs on 2024-03 .. 2025-09 data that was
never used for selection (selection used 2026 data only). Pre-registered candidates only -> no new data-mining.

python -m forex_ai.holdout USDCHF AUDJPY CADJPY
"""
import datetime as dt, os, sys, json
import numpy as np, pandas as pd
from . import config as C
from .analytics import metrics, pvalue_mean_gt0
from .backtest import PairData, simulate
from .tl_client import TradeLocker

PRE = os.path.join(C.DATA, "pre")
S, E = dt.datetime(2024, 1, 1, tzinfo=dt.timezone.utc), dt.datetime(2025, 10, 1, tzinfo=dt.timezone.utc)


def fetch(pairs):
    os.makedirs(PRE, exist_ok=True)
    tl = TradeLocker(C.COST_MODEL, allow_live=(C.COST_MODEL == "live"))       # read-only history
    for n in pairs:
        rows, cur = [], S
        while cur < E:
            nxt = min(cur + dt.timedelta(days=200), E)
            rows += tl.history(n, "15m", int(cur.timestamp() * 1000), int(nxt.timestamp() * 1000)); cur = nxt
        d = pd.DataFrame(rows); d["time"] = pd.to_datetime(d.t, unit="ms", utc=True)
        d = d.drop(columns="t").drop_duplicates("time").sort_values("time").rename(columns={"o": "open", "h": "high", "l": "low", "c": "close", "v": "volume"})
        d.to_csv(os.path.join(PRE, f"{n}_M15.csv"), index=False); print(n, len(d), d.time.min(), d.time.max(), flush=True)


class PrePair(PairData):
    def __init__(self, pair, conv, base_spread, path, start="2024-03-01"):
        import forex_ai.backtest as B
        orig = B.os.path.join
        self.pair = pair
        raw = pd.read_csv(path, parse_dates=["time"])
        from .features import prepare
        self.f = prepare(raw); f = self.f
        self.t = f.index.values.astype("datetime64[m]").astype(np.int64)
        self.o, self.h, self.l, self.c = (f[k].values for k in ("open", "high", "low", "close"))
        self.atr = f.atr.values
        self.pip = C.pip_size(float(np.nanmedian(self.c)))
        base = max(base_spread, C.SPREAD_FLOOR_PIPS * self.pip)
        self.sp = base * np.array([C.spread_mult_by_hour(x) for x in range(24)])[f.hour.values]
        self.slip = np.maximum(0.2 * self.pip, C.SLIP_SPREAD_FRAC * self.sp)
        self.conv = conv.reindex(f.index, method="ffill").bfill().values
        self.comm = C.COMMISSION_RT_PER_LOT
        self.hourf = f.hour.values + f.index.minute.values / 60
        self.start_i = int(np.searchsorted(f.index.values, np.datetime64(start)))
        self.sig_cache = {}


def main():
    pairs = sys.argv[1:] or ["USDCHF", "AUDJPY", "CADJPY"]
    need = set(pairs) | {"USDJPY", "USDCHF"}
    if not all(os.path.exists(os.path.join(PRE, f"{p}_M15.csv")) for p in need): fetch(sorted(need))
    rank = pd.read_csv(os.path.join(C.RESULTS, "pair_ranking.csv")).set_index("pair")
    sp = C.load_spreads(); out = {}
    closes = {p: pd.read_csv(os.path.join(PRE, f"{p}_M15.csv"), parse_dates=["time"]).set_index("time").close for p in need}
    allR = []
    for p in pairs:
        cfg = rank.loc[p, "deploy_config"]
        if cfg == "-": continue
        st, buf, tpr = cfg.split("|")
        q = p[3:]; conv = pd.Series(1.0, index=closes[p].index) if q == "USD" else (1 / closes["USDJPY"] if q == "JPY" else 1 / closes["USDCHF"])
        P = PrePair(p, conv, sp[p]["spread"], os.path.join(PRE, f"{p}_M15.csv"))
        tr = pd.DataFrame(simulate(P, st, float(buf), float(tpr)), columns=__import__("forex_ai.backtest", fromlist=["COLS"]).COLS)
        m = metrics(tr.R.values); m["p"] = pvalue_mean_gt0(tr.R.values) if len(tr) else 1
        out[p] = dict(config=cfg, **{k: (None if isinstance(v, float) and not np.isfinite(v) else float(v)) for k, v in m.items()})
        allR += tr.R.tolist()
        print(f"{p:7s} {cfg:28s} n={m['n']:4d} WR={m['wr']*100:5.1f}% PF={m['pf']:.2f} exp={m['exp']:+.3f}R maxDD={m['maxdd']:.1f}R p={m['p']:.3f}")
    mm = metrics(np.array(allR)); print("POOLED", {k: round(float(v), 3) for k, v in mm.items() if k in ("n", "wr", "pf", "exp")})
    json.dump(out, open(os.path.join(C.RESULTS, "holdout_2024_2025.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
