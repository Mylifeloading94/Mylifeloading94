"""Five technical strategies. Each returns (sig, stop_ref):
sig[i] in {+1,-1,0} is decided on the CLOSE of bar i (entry happens at open of i+1);
stop_ref[i] is the structural invalidation price (sweep extreme, FVG edge, range mid...)."""
import numpy as np
import pandas as pd


def _session(f, lo=6, hi=17):
    ok = (f.hour >= lo) & (f.hour < hi) & ~((f.dow == 4) & (f.hour >= 15)) & (f.dow < 5)
    return ok.values


def sweep_reclaim(f):
    """Liquidity sweep of the prior 20-bar extreme that closes back inside with rejection +
    displacement, taken from discount (longs) / premium (shorts), not against H1 bias."""
    sess = _session(f)
    lg = ((f.low < f.prior_lo20) & (f.close > f.prior_lo20) & (f.close_pos >= 0.6) & (f.lower_wick >= 0.3)
          & (f.body_atr >= 0.3) & (f.range_pos <= 0.45) & (f.h1_trend >= 0)).values & sess
    sh = ((f.high > f.prior_hi20) & (f.close < f.prior_hi20) & (f.close_pos <= 0.4) & (f.upper_wick >= 0.3)
          & (f.body_atr >= 0.3) & (f.range_pos >= 0.55) & (f.h1_trend <= 0)).values & sess
    sig = np.where(lg, 1, np.where(sh, -1, 0)).astype(np.int8)
    ref = np.where(lg, f.low.values, np.where(sh, f.high.values, np.nan))
    return sig, ref


def fvg_retest(f, window=16):
    """Fair-value-gap created by displacement in the direction of market structure; enter on the
    FIRST mitigation of the gap with a rejecting candle (order-block/OTE style return-to-origin)."""
    o, h, l, c = f.open.values, f.high.values, f.low.values, f.close.values
    atr, st, h1 = f.atr.values, f.state.values, f.h1_trend.values
    rp, ok = f.range_pos.values, _session(f)
    N = len(c)
    sig = np.zeros(N, np.int8); ref = np.full(N, np.nan)
    zones = []   # [dir, top, bottom, born, alive]
    for i in range(2, N):
        a = atr[i]
        if not np.isfinite(a): continue
        # new gap completed at bar i (candles i-2, i-1, i)
        if l[i] - h[i - 2] >= 0.15 * a and abs(c[i - 1] - o[i - 1]) >= 0.8 * a and c[i - 1] > o[i - 1] and st[i] == 1:
            zones.append([1, l[i], h[i - 2], i])
        if l[i - 2] - h[i] >= 0.15 * a and abs(c[i - 1] - o[i - 1]) >= 0.8 * a and c[i - 1] < o[i - 1] and st[i] == -1:
            zones.append([-1, l[i - 2], h[i], i])
        keep = []
        for z in zones:
            d, top, bot, born = z
            if i == born: keep.append(z); continue
            if i - born > window: continue
            if d == 1:
                if c[i] < bot: continue                       # invalidated
                if l[i] <= top:                               # first mitigation -> consumed either way
                    if ok[i] and c[i] > o[i] and c[i] > (top + bot) / 2 and h1[i] >= 0 and rp[i] <= 0.6 and sig[i] == 0:
                        sig[i] = 1; ref[i] = min(l[i], bot)
                    continue
            else:
                if c[i] > top: continue
                if h[i] >= bot:
                    if ok[i] and c[i] < o[i] and c[i] < (top + bot) / 2 and h1[i] <= 0 and rp[i] >= 0.4 and sig[i] == 0:
                        sig[i] = -1; ref[i] = max(h[i], top)
                    continue
            keep.append(z)
        zones = keep
    return sig, ref


def session_breakout(f):
    """Asian-range (00-06 UTC) breakout during London (07-11 UTC), first break per direction per day,
    aligned with H1 bias and a range that is neither a squeeze nor already exhausted."""
    d = f.index.date
    asia = f[(f.hour < 6)]
    g = asia.groupby(asia.index.date)
    hi = pd.Series({k: v.high.max() for k, v in g}); lo = pd.Series({k: v.low.min() for k, v in g})
    ah = pd.Series(d, index=f.index).map(hi).values
    al = pd.Series(d, index=f.index).map(lo).values
    c, atr = f.close.values, f.atr.values
    inwin = ((f.hour >= 7) & (f.hour < 11) & (f.dow < 5)).values
    width = (ah - al) / atr
    okw = (width >= 1.5) & (width <= 8)
    up = inwin & okw & (c > ah) & (f.close_pos.values >= 0.6) & (f.h1_trend.values >= 0)
    dn = inwin & okw & (c < al) & (f.close_pos.values <= 0.4) & (f.h1_trend.values <= 0)
    sig = np.zeros(len(f), np.int8); ref = np.full(len(f), np.nan)
    seen = set()
    for i in np.flatnonzero(up | dn):
        s = 1 if up[i] else -1
        key = (d[i], s)
        if key in seen: continue
        seen.add(key)
        sig[i] = s; ref[i] = (ah[i] + al[i]) / 2
    return sig, ref


def mean_reversion(f):
    """Range-regime fade: close re-enters Bollinger band after an RSI extreme, no strong HTF trend."""
    sess = _session(f)
    calm = ((f.adx < 22) & (f.h1_trend == 0) & (f.atr_pct < 0.85)).values
    pc, prsi = f.close.shift(1), f.rsi.shift(1)
    lg = ((pc < f.bb_lo.shift(1)) & (f.close > f.bb_lo) & (prsi < 32) & (f.close > f.open)).values & sess & calm
    sh = ((pc > f.bb_up.shift(1)) & (f.close < f.bb_up) & (prsi > 68) & (f.close < f.open)).values & sess & calm
    sig = np.where(lg, 1, np.where(sh, -1, 0)).astype(np.int8)
    ref = np.where(lg, np.minimum(f.low.values, f.low.shift(1).values),
                   np.where(sh, np.maximum(f.high.values, f.high.shift(1).values), np.nan))
    return sig, ref


def ema_pullback(f):
    """Trend continuation: H1/H4 agree, M15 EMAs stacked, pullback tags EMA20 and a momentum candle
    closes back through the prior high/low."""
    sess = _session(f)
    lg = ((f.h1_trend == 1) & (f.h4_trend >= 0) & (f.ema20 > f.ema50) & (f.low <= f.ema20) & (f.close > f.ema20)
          & (f.close > f.open) & (f.close > f.high.shift(1)) & (f.rsi > 45) & (f.adx > 18)).values & sess
    sh = ((f.h1_trend == -1) & (f.h4_trend <= 0) & (f.ema20 < f.ema50) & (f.high >= f.ema20) & (f.close < f.ema20)
          & (f.close < f.open) & (f.close < f.low.shift(1)) & (f.rsi < 55) & (f.adx > 18)).values & sess
    sig = np.where(lg, 1, np.where(sh, -1, 0)).astype(np.int8)
    lo3, hi3 = f.low.rolling(3).min().values, f.high.rolling(3).max().values
    ref = np.where(lg, lo3, np.where(sh, hi3, np.nan))
    return sig, ref


STRATEGIES = {
    "SweepReclaim": sweep_reclaim,
    "FVGRetest": fvg_retest,
    "SessionBreakout": session_breakout,
    "MeanReversion": mean_reversion,
    "EMAPullback": ema_pullback,
}
