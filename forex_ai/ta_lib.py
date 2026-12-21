"""Classic + price-action technical-analysis strategy library. Every function takes the prepared frame f and returns
sig in {+1,-1,0}, decided on the CLOSE of bar i (entry at the next open). All indicators use only data up to bar i."""
import numpy as np, pandas as pd
from .strategies import STRATEGIES as _BASE


def _sess(f, lo=6, hi=17): return ((f.hour >= lo) & (f.hour < hi) & (f.dow < 5) & ~((f.dow == 4) & (f.hour >= 15))).values
def _ema(s, n): return s.ewm(span=n, adjust=False).mean()
def _sig(lg, sh): return np.where(lg, 1, np.where(sh, -1, 0)).astype(np.int8)
def _cross_up(a, b): return ((a > b) & (a.shift(1) <= b.shift(1)))
def _cross_dn(a, b): return ((a < b) & (a.shift(1) >= b.shift(1)))


def ema_cross(f):
    e9, e21 = _ema(f.close, 9), _ema(f.close, 21)
    return _sig((_cross_up(e9, e21) & (f.close > f.ema200)).values & _sess(f), (_cross_dn(e9, e21) & (f.close < f.ema200)).values & _sess(f))

def rsi2_reversion(f):
    c = f.close; d = c.diff(); up = d.clip(lower=0).ewm(alpha=.5, adjust=False).mean(); dn = (-d.clip(upper=0)).ewm(alpha=.5, adjust=False).mean()
    r2 = 100 - 100 / (1 + up / dn.replace(0, np.nan))
    return _sig(((r2 < 10) & (c > f.ema200)).values & _sess(f), ((r2 > 90) & (c < f.ema200)).values & _sess(f))

def bb_fade(f):
    pc = f.close.shift(1); calm = (f.adx < 25).values
    return _sig(((pc < f.bb_lo.shift(1)) & (f.close > f.bb_lo)).values & _sess(f) & calm, ((pc > f.bb_up.shift(1)) & (f.close < f.bb_up)).values & _sess(f) & calm)

def bb_squeeze_break(f):
    w = (f.bb_up - f.bb_lo) / f.bb_mid; sq = w <= w.rolling(100).quantile(0.2); recent = sq.shift(1).rolling(5).max() > 0
    return _sig((recent & (f.close > f.bb_up) & (f.close > f.open)).values & _sess(f), (recent & (f.close < f.bb_lo) & (f.close < f.open)).values & _sess(f))

def donchian_break(f, n=20):
    hi, lo = f.high.shift(1).rolling(n).max(), f.low.shift(1).rolling(n).min()
    return _sig(((f.close > hi) & (f.close > f.ema50) & (f.adx > 20)).values & _sess(f), ((f.close < lo) & (f.close < f.ema50) & (f.adx > 20)).values & _sess(f))

def macd_cross(f):
    m = _ema(f.close, 12) - _ema(f.close, 26); s = _ema(m, 9)
    return _sig((_cross_up(m, s) & (m < 0) & (f.close > f.ema200)).values & _sess(f), (_cross_dn(m, s) & (m > 0) & (f.close < f.ema200)).values & _sess(f))

def stoch_reversal(f):
    lo, hi = f.low.rolling(14).min(), f.high.rolling(14).max(); k = 100 * (f.close - lo) / (hi - lo).replace(0, np.nan); k = k.rolling(3).mean(); d = k.rolling(3).mean()
    calm = (f.adx < 25).values
    return _sig((_cross_up(k, d) & (k < 30)).values & _sess(f) & calm, (_cross_dn(k, d) & (k > 70)).values & _sess(f) & calm)

def supertrend_flip(f, n=10, mult=3.0):
    h, l, c = f.high.values, f.low.values, f.close.values; a = f.atr.values; hl2 = (h + l) / 2
    ub, lb = hl2 + mult * a, hl2 - mult * a; N = len(c); dirn = np.zeros(N); fu, fl = ub.copy(), lb.copy()
    for i in range(1, N):
        if not np.isfinite(a[i]): continue
        fu[i] = ub[i] if (ub[i] < fu[i - 1] or c[i - 1] > fu[i - 1]) else fu[i - 1]
        fl[i] = lb[i] if (lb[i] > fl[i - 1] or c[i - 1] < fl[i - 1]) else fl[i - 1]
        dirn[i] = 1 if c[i] > fu[i - 1] else (-1 if c[i] < fl[i - 1] else dirn[i - 1])
    d = pd.Series(dirn, index=f.index)
    return _sig(((d == 1) & (d.shift(1) == -1)).values & _sess(f), ((d == -1) & (d.shift(1) == 1)).values & _sess(f))

def ichimoku_trend(f):
    h, l, c = f.high, f.low, f.close
    ten = (h.rolling(9).max() + l.rolling(9).min()) / 2; kij = (h.rolling(26).max() + l.rolling(26).min()) / 2
    sa = ((ten + kij) / 2).shift(26); sb = ((h.rolling(52).max() + l.rolling(52).min()) / 2).shift(26)
    top, bot = np.maximum(sa, sb), np.minimum(sa, sb)
    return _sig((_cross_up(ten, kij) & (c > top)).values & _sess(f), (_cross_dn(ten, kij) & (c < bot)).values & _sess(f))

def pivot_reversal(f):
    day = f.index.normalize(); g = f.groupby(day); H, L, C = g.high.max(), g.low.min(), g.close.last()
    P = (H + L + C) / 3; R1, S1 = 2 * P - L, 2 * P - H
    m = lambda s: pd.Series(day, index=f.index).map(s.shift(1)).values        # previous day's levels only
    r1, s1 = m(R1), m(S1); a = f.atr.values
    lg = (f.low.values <= s1 + 0.1 * a) & (f.close.values > s1) & (f.close.values > f.open.values) & (f.close_pos.values > 0.6)
    sh = (f.high.values >= r1 - 0.1 * a) & (f.close.values < r1) & (f.close.values < f.open.values) & (f.close_pos.values < 0.4)
    return _sig(lg & _sess(f), sh & _sess(f))

def vwap_fade(f):
    day = f.index.normalize(); tp = (f.high + f.low + f.close) / 3; v = f.get("volume", pd.Series(1.0, index=f.index)).replace(0, 1.0)
    pv = (tp * v).groupby(day).cumsum() / v.groupby(day).cumsum(); dev = (f.close - pv); sd = dev.groupby(day).transform(lambda x: x.expanding(20).std())
    calm = (f.adx < 25).values
    return _sig(((dev < -2 * sd) & (f.close > f.open)).values & _sess(f) & calm, ((dev > 2 * sd) & (f.close < f.open)).values & _sess(f) & calm)

def london_orb(f):
    day = f.index.normalize(); t = f.hour + f.index.minute / 60; rng = f[(t >= 7) & (t < 7.5)].groupby(f[(t >= 7) & (t < 7.5)].index.normalize())
    hi, lo = rng.high.max(), rng.low.min(); ph = pd.Series(day, index=f.index).map(hi).values; pl = pd.Series(day, index=f.index).map(lo).values
    inwin = ((t >= 7.5) & (t < 11) & (f.dow < 5)).values; sig = np.zeros(len(f), np.int8); seen = set(); d = f.index.date
    up = inwin & (f.close.values > ph) & (f.close.values > f.open.values); dn = inwin & (f.close.values < pl) & (f.close.values < f.open.values)
    for i in np.flatnonzero(up | dn):
        s = 1 if up[i] else -1
        if (d[i], s) in seen: continue
        seen.add((d[i], s)); sig[i] = s
    return sig

def engulfing_extreme(f):
    o, c, h, l = f.open, f.close, f.high, f.low; po, pc = o.shift(1), c.shift(1)
    bull = (c > o) & (pc < po) & (c >= po) & (o <= pc) & (l <= l.rolling(10).min().shift(1) + 0.2 * f.atr)
    bear = (c < o) & (pc > po) & (c <= po) & (o >= pc) & (h >= h.rolling(10).max().shift(1) - 0.2 * f.atr)
    return _sig(bull.values & _sess(f), bear.values & _sess(f))

def pinbar_trend(f):
    lg = (f.lower_wick >= 0.6) & (f.close_pos >= 0.6) & (f.low <= f.ema50 + 0.2 * f.atr) & (f.close > f.ema50) & (f.ema20 > f.ema50)
    sh = (f.upper_wick >= 0.6) & (f.close_pos <= 0.4) & (f.high >= f.ema50 - 0.2 * f.atr) & (f.close < f.ema50) & (f.ema20 < f.ema50)
    return _sig(lg.values & _sess(f), sh.values & _sess(f))

def inside_bar_break(f):
    ib = (f.high.shift(1) < f.high.shift(2)) & (f.low.shift(1) > f.low.shift(2))
    return _sig((ib & (f.close > f.high.shift(1)) & (f.close > f.ema50)).values & _sess(f), (ib & (f.close < f.low.shift(1)) & (f.close < f.ema50)).values & _sess(f))

def adx_pullback(f):
    pdm = (f.high.diff()).clip(lower=0); ndm = (-f.low.diff()).clip(lower=0); pdm = pdm.where(pdm > ndm, 0); ndm = ndm.where(ndm > pdm, 0)
    pdi = pdm.ewm(alpha=1 / 14, adjust=False).mean() / f.atr; ndi = ndm.ewm(alpha=1 / 14, adjust=False).mean() / f.atr
    lg = (f.adx > 25) & (pdi > ndi) & (f.low <= f.ema20) & (f.close > f.ema20) & (f.close > f.open) & (f.rsi > 40)
    sh = (f.adx > 25) & (ndi > pdi) & (f.high >= f.ema20) & (f.close < f.ema20) & (f.close < f.open) & (f.rsi < 60)
    return _sig(lg.values & _sess(f), sh.values & _sess(f))

def fib_pullback(f):
    lg = (f.h1_trend == 1) & (f.fib_depth_long.between(0.5, 0.72)) & (f.close > f.open) & (f.close_pos > 0.6)
    sh = (f.h1_trend == -1) & (f.fib_depth_short.between(0.5, 0.72)) & (f.close < f.open) & (f.close_pos < 0.4)
    return _sig(lg.values & _sess(f), sh.values & _sess(f))

def keltner_fade(f):
    mid = _ema(f.close, 20); up, lo = mid + 2 * f.atr, mid - 2 * f.atr; calm = (f.adx < 22).values
    return _sig(((f.low < lo) & (f.close > lo) & (f.close > f.open)).values & _sess(f) & calm, ((f.high > up) & (f.close < up) & (f.close < f.open)).values & _sess(f) & calm)

def three_bar_momentum(f):
    up = (f.close > f.open) & (f.close.shift(1) > f.open.shift(1)) & (f.close.shift(2) > f.open.shift(2)) & (f.body_atr > 0.5) & (f.h1_trend >= 0)
    dn = (f.close < f.open) & (f.close.shift(1) < f.open.shift(1)) & (f.close.shift(2) < f.open.shift(2)) & (f.body_atr > 0.5) & (f.h1_trend <= 0)
    return _sig(up.values & _sess(f), dn.values & _sess(f))


LIB = {"EMA 9/21 cross": ema_cross, "RSI(2) reversion": rsi2_reversion, "Bollinger fade": bb_fade, "BB squeeze breakout": bb_squeeze_break,
       "Donchian 20 breakout": donchian_break, "MACD cross": macd_cross, "Stochastic reversal": stoch_reversal, "Supertrend flip": supertrend_flip,
       "Ichimoku TK cross": ichimoku_trend, "Daily pivot S1/R1": pivot_reversal, "VWAP 2σ fade": vwap_fade, "London ORB": london_orb,
       "Engulfing at extreme": engulfing_extreme, "Pin bar at EMA50": pinbar_trend, "Inside-bar break": inside_bar_break,
       "ADX trend pullback": adx_pullback, "Fib 50-72% pullback": fib_pullback, "Keltner fade": keltner_fade, "3-bar momentum": three_bar_momentum}
for k, v in _BASE.items(): LIB[k + " (SMC/ICT-style)" if k in ("SweepReclaim", "FVGRetest") else k] = (lambda fn: (lambda f: fn(f)[0]))(v)
