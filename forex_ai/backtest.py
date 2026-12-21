"""Event-driven M15 simulator with conservative, broker-realistic fills.

Rules (never relax):
 * signal on close of bar i -> market entry at OPEN of bar i+1 (no look-ahead)
 * bars are BID. Long: enter at ask (bid+spread), exit on bid. Short: enter on bid, exit at ask
 * slippage on every market entry and every stop exit; gap through a stop fills at the gap open
 * a bar that touches both SL and TP is a LOSS; TP needs trade-through (0.1 x spread beyond target)
 * forced flat at 20:45 UTC and after MAX_BARS -> intraday only, nothing is held overnight
 * commission charged per lot; trades skipped if spread > MAX_COST_FRAC of the stop distance
"""
import os
import numpy as np
import pandas as pd
from . import config as C
from .features import prepare
from .strategies import STRATEGIES

REG = {"trending": 0, "ranging": 1, "volatile": 2, "mixed": 3}
FEAT_COLS = ["atr_pct", "adx", "hour", "range_pos", "h1_align", "h4_align", "fib_depth", "regime", "body_atr",
             "spr_atr", "dow", "rsi_dir", "sl_atr", "struct_align"]


class PairData:
    def __init__(self, pair, conv_series, base_spread, spread_mult=None, comm=None):
        self.pair = pair
        raw = pd.read_csv(os.path.join(C.DATA, f"{pair}_M15.csv"), parse_dates=["time"])
        self.f = prepare(raw)
        f = self.f
        self.t = f.index.values.astype("datetime64[m]").astype(np.int64)      # minutes
        self.o, self.h, self.l, self.c = (f[k].values for k in ("open", "high", "low", "close"))
        self.atr = f.atr.values
        self.pip = C.pip_size(float(np.nanmedian(self.c)))
        sm = C.SPREAD_MULT if spread_mult is None else spread_mult
        base = max(base_spread, C.SPREAD_FLOOR_PIPS * self.pip)
        self.sp = base * np.array([C.spread_mult_by_hour(x) for x in range(24)])[f.hour.values] * sm
        self.slip = np.maximum(0.2 * self.pip, C.SLIP_SPREAD_FRAC * self.sp)
        self.conv = conv_series.reindex(f.index, method="ffill").bfill().values
        self.comm = C.COMMISSION_RT_PER_LOT if comm is None else comm
        self.hourf = f.hour.values + f.index.minute.values / 60
        self.start_i = int(np.searchsorted(f.index.values, np.datetime64(C.BT_START)))
        self.sig_cache = {}

    def signals(self, name):
        if name not in self.sig_cache:
            s, r = STRATEGIES[name](self.f)
            s = s.copy(); s[:self.start_i] = 0              # warm-up bars never trade
            self.sig_cache[name] = (s, r)
        return self.sig_cache[name]


def quote_to_usd(pair, closes):
    """Series of USD value of 1 unit of the pair's quote currency, from the same loaded data."""
    q = pair[3:]
    if q == "USD": return pd.Series(1.0, index=closes[pair].index)
    if f"{q}USD" in closes: return closes[f"{q}USD"]
    if f"USD{q}" in closes: return 1.0 / closes[f"USD{q}"]
    raise KeyError(f"no USD conversion for {q}")


def simulate(P, strat, buf, tpr):
    sig, ref = P.signals(strat)
    f = P.f
    N = len(sig)
    t, o, h, l, c, atr, sp, slip = P.t, P.o, P.h, P.l, P.c, P.atr, P.sp, P.slip
    st = f.state.values; h1 = f.h1_trend.values; h4 = f.h4_trend.values
    ap, adx, hr, rp = f.atr_pct.values, f.adx.values, f.hour.values, f.range_pos.values
    fl, fs = f.fib_depth_long.values, f.fib_depth_short.values
    reg = f.regime.map(REG).values; body = f.body_atr.values; dow = f.dow.values; rsi = f.rsi.values
    out = []
    free = 0
    for i in np.flatnonzero(sig):
        if i < free: continue
        e = i + 1
        if e >= N - 1 or t[e] - t[i] != 15 or not np.isfinite(atr[i]): continue
        d = int(sig[i])
        entry = o[e] + sp[e] + slip[e] if d > 0 else o[e] - slip[e]
        r_ = ref[i]
        sl_dist = (abs(entry - r_) + buf * atr[i]) if np.isfinite(r_) else 1.2 * atr[i]
        sl_dist = max(sl_dist, 0.6 * atr[i])
        if sl_dist > 3 * atr[i] or (sp[e] + slip[e]) > C.MAX_COST_FRAC * sl_dist: continue
        sl = entry - d * sl_dist; tp = entry + d * tpr * sl_dist
        exit_px, reason, k_exit = None, "TIME", min(e + C.MAX_BARS, N - 1)
        for k in range(e, min(e + C.MAX_BARS, N - 1) + 1):
            if k > e and (t[k] - t[k - 1] > 60 or P.hourf[k] >= C.FLAT_HOUR):
                exit_px = o[k] - slip[k] if d > 0 else o[k] + sp[k] + slip[k]
                reason, k_exit = "EOD", k; break
            if d > 0:
                if k > e and o[k] <= sl: exit_px, reason = o[k] - slip[k], "SL_GAP"
                elif l[k] <= sl: exit_px, reason = sl - slip[k], "SL"
                elif h[k] >= tp + 0.1 * sp[k]: exit_px, reason = tp, "TP"
            else:
                if k > e and o[k] + sp[k] >= sl: exit_px, reason = o[k] + sp[k] + slip[k], "SL_GAP"
                elif h[k] + sp[k] >= sl: exit_px, reason = sl + slip[k], "SL"
                elif l[k] + sp[k] <= tp - 0.1 * sp[k]: exit_px, reason = tp, "TP"
            if exit_px is not None: k_exit = k; break
        if exit_px is None:
            k = k_exit
            exit_px = c[k] if d > 0 else c[k] + sp[k]
        gross = d * (exit_px - entry)
        conv = P.conv[e]
        comm_px = P.comm / (C.contract(P.pair) * conv) if conv > 0 else 0.0   # commission per lot as price distance
        R = (gross - comm_px) / sl_dist
        fd = fl[i] if d > 0 else fs[i]
        out.append((P.pair, strat, buf, tpr, d, i, e, k_exit, t[e], t[k_exit], entry, exit_px, sl, tp, sl_dist,
                    R, reason, k_exit - e, conv, comm_px,
                    ap[i], adx[i], hr[i], rp[i] if d > 0 else 1 - rp[i], h1[i] * d, h4[i] * d, fd, reg[i],
                    body[i], sp[e] / atr[i], dow[i], rsi[i] if d > 0 else 100 - rsi[i], sl_dist / atr[i], st[i] * d))
        free = k_exit + 1
    return out


COLS = (["pair", "strategy", "buf", "tpr", "dir", "sig_i", "entry_i", "exit_i", "entry_min", "exit_min", "entry",
         "exit", "sl", "tp", "sl_dist", "R", "reason", "bars", "conv", "comm_px"] + FEAT_COLS)


def run_pair(P):
    rows = []
    for s in STRATEGIES:
        for buf, tpr in C.GEOMS:
            rows += simulate(P, s, buf, tpr)
    df = pd.DataFrame(rows, columns=COLS)
    if len(df):
        df["entry_time"] = pd.to_datetime(df.entry_min * 60, unit="s", utc=True)
        df["exit_time"] = pd.to_datetime(df.exit_min * 60, unit="s", utc=True)
    return df
