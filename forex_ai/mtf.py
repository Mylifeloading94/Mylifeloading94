"""Multi-timeframe SMC: same fixed Core rules on 1m, 5m, 15m, 30m, 1H, 4H.

Windows scale with the timeframe (same wall-clock time, not same bar count); the bias timeframe is ~4x the entry timeframe:
  1m->15m, 5m->1H, 15m->1H, 30m->4H, 1H->4H, 4H->1D.  Costs use the same live spread snapshot (so tiny timeframes pay proportionally more).
"""
import os
import numpy as np, pandas as pd
from . import config as C
from .backtest import PairData
from .features import prepare
from .smc import run_pair_smc

TFS = {"1m": 1, "5m": 5, "15m": 15, "30m": 30, "1H": 60, "4H": 240}
BIAS = {"1m": "15min", "5m": "1h", "15m": "1h", "30m": "4h", "1H": "4h", "4H": "1D"}
MTF_DIR = os.path.join(C.ROOT, "data", "mtf")
EXT_DIR = os.path.join(C.ROOT, "data", "live_ext")


def tf_path(pair, tf):
    return os.path.join(EXT_DIR, f"{pair}_M15.csv") if tf == "15m" else os.path.join(MTF_DIR, f"{pair}_{tf}.csv")


class TFData(PairData):
    def __init__(self, pair, tf, conv_series, base_spread, start):
        m = TFS[tf]
        self.pair, self.tf = pair, tf
        raw = pd.read_csv(tf_path(pair, tf), parse_dates=["time"])
        self.f = prepare(raw); f = self.f
        self.t = f.index.values.astype("datetime64[m]").astype(np.int64)
        self.o, self.h, self.l, self.c = (f[k].values for k in ("open", "high", "low", "close"))
        self.atr = f.atr.values
        self.pip = C.pip_size(float(np.nanmedian(self.c)))
        base = max(base_spread, C.SPREAD_FLOOR_PIPS * self.pip)
        self.sp = base * np.array([C.spread_mult_by_hour(x) for x in range(24)])[f.hour.values]
        self.slip = np.maximum(0.2 * self.pip, C.SLIP_SPREAD_FRAC * self.sp)
        self.conv = conv_series.reindex(f.index, method="ffill").bfill().values
        self.comm = C.COMMISSION_RT_PER_LOT
        self.hourf = f.hour.values + f.index.minute.values / 60
        self.start_i = int(np.searchsorted(f.index.values, np.datetime64(start)))
        self.sig_cache = {}
        # wall-clock scaled windows (M15 baseline: confirm 3 bars=45m, life 12=3h, fill 16=4h, hold 48=12h)
        self.w_conf = max(1, round(45 / m)); self.w_life = max(2, round(180 / m)); self.w_fill = max(2, round(240 / m))
        self.w_max = max(3, round(720 / m)); self.gap_min = max(60, 2 * m)


def run_tf(pair, tf, conv, spread, start):
    P = TFData(pair, tf, conv, spread, start)
    df = run_pair_smc(P, variants=(("Core", "OTE", 2.5),), bias_rule=BIAS[tf])
    if len(df): df["tf"] = tf
    return df
