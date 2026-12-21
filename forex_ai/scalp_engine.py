"""Vectorised honest-fill scalping simulator: every (strategy x stop x target) geometry for one pair/timeframe.
Fills mirror backtest.simulate: bid bars, long enters at ask, slippage on entry & stop, SL wins ties, TP needs 0.1*spread trade-through,
gap through stop fills at open, flat at 20:45 UTC, time stop. One position at a time per (strategy, geometry)."""
import numpy as np, pandas as pd
from . import config as C
from .ta_lib import LIB

SL_ATR = (0.6, 1.0, 1.5)
TP_R = (0.5, 0.75, 1.0, 1.5, 2.0)
GEOMS = [(s, r) for s in SL_ATR for r in TP_R]


def sim_signals(P, sig, hold_min=240):
    m = P.t[1] - P.t[0] if False else int(np.median(np.diff(P.t[:2000]))); W = max(4, hold_min // m); N = len(P.c)
    idx = np.flatnonzero(sig); e = idx + 1; ok = (e + W + 1 < N) & np.isfinite(P.atr[np.minimum(idx, N - 1)])
    idx, e = idx[ok], e[ok]
    ok = (P.t[e] - P.t[idx]) == m; idx, e = idx[ok], e[ok]
    if not len(idx): return {}
    d = sig[idx].astype(int); K = np.arange(W + 1); J = e[:, None] + K[None, :]
    H, L, O = P.h[J], P.l[J], P.o[J]; SP, SL_ = P.sp[J], P.slip[J]; T = P.t[J]; HF = P.hourf[J]
    gapb = np.zeros_like(HF, bool); gapb[:, 1:] = (T[:, 1:] - T[:, :-1]) > max(60, 2 * m); flat = (gapb | (HF >= C.FLAT_HOUR)); flat[:, 0] = False
    e0 = e; entry = np.where(d > 0, P.o[e0] + P.sp[e0] + P.slip[e0], P.o[e0] - P.slip[e0]); a = P.atr[idx]; out = {}
    comm = P.comm / (C.contract(P.pair) * np.maximum(P.conv[e0], 1e-9))
    for sa, tr in GEOMS:
        sld = sa * a; good = (P.sp[e0] + P.slip[e0]) <= C.MAX_COST_FRAC * sld
        sl = entry - d * sld; tp = entry + d * tr * sld; Ls = (d > 0)[:, None]
        slhit = np.where(Ls, L <= sl[:, None], (H + SP) >= sl[:, None]); tphit = np.where(Ls, H >= tp[:, None] + 0.1 * SP, (L + SP) <= tp[:, None] - 0.1 * SP)
        slhit[:, 0] = np.where(d > 0, L[:, 0] <= sl, (H[:, 0] + SP[:, 0]) >= sl)
        ev = flat | slhit | tphit; anyev = ev.any(1); k = np.where(anyev, ev.argmax(1), W); kk = np.minimum(k, W)
        r = np.arange(len(e0)); isflat = flat[r, kk] & anyev; issl = slhit[r, kk] & anyev & ~isflat; istp = tphit[r, kk] & anyev & ~isflat & ~issl
        gapped = np.where(d > 0, O[r, kk] <= sl, O[r, kk] + SP[r, kk] >= sl) & (kk > 0)
        px_sl = np.where(gapped, O[r, kk], sl); exit_sl = np.where(d > 0, px_sl - SL_[r, kk], px_sl + SL_[r, kk])
        exit_flat = np.where(d > 0, O[r, kk] - SL_[r, kk], O[r, kk] + SP[r, kk] + SL_[r, kk])
        cl = P.c[np.minimum(e0 + kk, N - 1)]; exit_time_px = np.where(d > 0, cl, cl + P.sp[np.minimum(e0 + kk, N - 1)])
        exit_px = np.where(isflat, exit_flat, np.where(issl, exit_sl, np.where(istp, tp, exit_time_px)))
        R = (d * (exit_px - entry) - comm) / sld; exit_i = e0 + kk
        # one position at a time
        keep = np.zeros(len(e0), bool); free = -1
        for q in np.flatnonzero(good):
            if e0[q] > free: keep[q] = True; free = exit_i[q]
        out[(sa, tr)] = (e0[keep], exit_i[keep], R[keep], d[keep])
    return out


def run_tf_pair(P, strategies=None):
    f = P.f; rows = []; names = strategies or list(LIB)
    for name in names:
        try: s = LIB[name](f)
        except Exception as ex: continue
        s = np.asarray(s, np.int8).copy(); s[:P.start_i] = 0
        for (sa, tr), (e0, xi, R, d) in sim_signals(P, s).items():
            if len(e0): rows.append(pd.DataFrame(dict(pair=P.pair, strategy=name, sl_atr=sa, tp_r=tr, entry_i=e0, exit_i=xi, R=R, dir=d,
                                                       entry_time=f.index.values[e0], hour=f.hour.values[e0], reg=f.regime.values[e0])))
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()
