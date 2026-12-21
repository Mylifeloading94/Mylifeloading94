"""Feature / market-structure layer.

Every value at row i uses only bars <= i (the *closed* signal bar). Higher-timeframe
(H1/H4) context is shifted by one HTF bar so a still-forming HTF candle is never used.
Swing pivots are confirmed N bars after they print (fractal lag) -> no look-ahead.
"""
import numpy as np
import pandas as pd

SWING_N = 3


def _ema(s, n): return s.ewm(span=n, adjust=False).mean()


def _rsi(c, n=14):
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def _adx(h, l, c, n=14):
    up, dn = h.diff(), -l.diff()
    pdm = np.where((up > dn) & (up > 0), up, 0.0)
    ndm = np.where((dn > up) & (dn > 0), dn, 0.0)
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1 / n, adjust=False).mean()
    pdi = 100 * pd.Series(pdm, index=h.index).ewm(alpha=1 / n, adjust=False).mean() / atr
    ndi = 100 * pd.Series(ndm, index=h.index).ewm(alpha=1 / n, adjust=False).mean() / atr
    dx = 100 * (pdi - ndi).abs() / (pdi + ndi).replace(0, np.nan)
    return dx.ewm(alpha=1 / n, adjust=False).mean()


def _htf_trend(d, rule):
    """+1/-1/0 trend of a higher timeframe, available only after that HTF bar has closed."""
    g = d.resample(rule, label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    e50, e200 = _ema(g.close, 50), _ema(g.close, 200)
    tr = pd.Series(0, index=g.index)
    tr[(e50 > e200) & (g.close > e50)] = 1
    tr[(e50 < e200) & (g.close < e50)] = -1
    return tr.shift(1).reindex(d.index, method="ffill").fillna(0).astype(int)


def structure(h, l, c, n=SWING_N):
    """Confirmed-swing BOS / CHoCH state machine. Returns dict of arrays."""
    N = len(c)
    state = np.zeros(N, np.int8)
    bos_up = np.zeros(N, bool); bos_dn = np.zeros(N, bool)
    choch_up = np.zeros(N, bool); choch_dn = np.zeros(N, bool)
    last_sh = np.full(N, np.nan); last_sl = np.full(N, np.nan)
    sh = sl = np.nan
    st = 0
    for i in range(N):
        j = i - n
        if j >= n:
            if h[j] > h[j - n:j].max() and h[j] >= h[j + 1:i + 1].max():
                sh = h[j]
            if l[j] < l[j - n:j].min() and l[j] <= l[j + 1:i + 1].min():
                sl = l[j]
        if not np.isnan(sh) and c[i] > sh:
            if st == -1: choch_up[i] = True
            else: bos_up[i] = True
            st = 1; sh = np.nan
        elif not np.isnan(sl) and c[i] < sl:
            if st == 1: choch_dn[i] = True
            else: bos_dn[i] = True
            st = -1; sl = np.nan
        state[i] = st; last_sh[i] = sh; last_sl[i] = sl
    return dict(state=state, bos_up=bos_up, bos_dn=bos_dn, choch_up=choch_up, choch_dn=choch_dn,
                last_sh=last_sh, last_sl=last_sl)


def prepare(df):
    d = df.drop_duplicates("time").set_index("time")[["open", "high", "low", "close"]].astype(float)
    d = d[~d.index.duplicated()].sort_index()
    o, h, l, c = d.open, d.high, d.low, d.close
    f = pd.DataFrame(index=d.index)
    f["open"], f["high"], f["low"], f["close"] = o, h, l, c
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    f["atr"] = tr.ewm(alpha=1 / 14, adjust=False).mean()
    f["atr_pct"] = f.atr.rolling(480, min_periods=100).rank(pct=True)
    f["ema20"], f["ema50"], f["ema200"] = _ema(c, 20), _ema(c, 50), _ema(c, 200)
    f["rsi"] = _rsi(c)
    f["adx"] = _adx(h, l, c)
    m, s = c.rolling(20).mean(), c.rolling(20).std()
    f["bb_mid"], f["bb_up"], f["bb_lo"] = m, m + 2 * s, m - 2 * s
    f["h1_trend"] = _htf_trend(d, "1h")
    f["h4_trend"] = _htf_trend(d, "4h")
    f["hour"] = d.index.hour
    f["dow"] = d.index.dayofweek
    # dealing-range location (0 = bottom/discount, 1 = top/premium) over last 40 bars
    hi40, lo40 = h.rolling(40).max(), l.rolling(40).min()
    f["range_pos"] = (c - lo40) / (hi40 - lo40).replace(0, np.nan)
    f["hi40"], f["lo40"] = hi40, lo40
    f["prior_hi20"], f["prior_lo20"] = h.shift(1).rolling(20).max(), l.shift(1).rolling(20).min()
    st = structure(h.values, l.values, c.values)
    for k, v in st.items():
        f[k] = v
    # Fibonacci depth of the pullback inside the latest confirmed swing leg (0..1+)
    leg = (f.last_sh - f.last_sl)
    f["fib_depth_long"] = (f.last_sh - c) / leg.replace(0, np.nan)    # long pullback from a high
    f["fib_depth_short"] = (c - f.last_sl) / leg.replace(0, np.nan)
    # regime: trending / ranging / volatile
    reg = np.where(f.atr_pct > 0.85, "volatile", np.where(f.adx > 25, "trending",
                   np.where(f.adx < 20, "ranging", "mixed")))
    f["regime"] = reg
    body = (c - o).abs()
    f["body_atr"] = body / f.atr
    rng = (h - l).replace(0, np.nan)
    f["close_pos"] = (c - l) / rng               # 1 = closed on high
    f["lower_wick"] = (np.minimum(o, c) - l) / rng
    f["upper_wick"] = (h - np.maximum(o, c)) / rng
    return f
