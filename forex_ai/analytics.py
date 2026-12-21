"""Performance metrics, statistics, grading."""
import math
import numpy as np
import pandas as pd

GRADES = [(90, "A+"), (80, "A"), (72, "B+"), (64, "B"), (56, "C+"), (48, "C"), (38, "D"), (0, "F")]


def metrics(R, times=None):
    R = np.asarray(R, float)
    n = len(R)
    if n == 0:
        return dict(n=0, wr=np.nan, pf=np.nan, exp=np.nan, maxdd=np.nan, avg_rr=np.nan, best_streak=0, worst_streak=0, total_R=0.0)
    w, l = R[R > 0], R[R <= 0]
    gl = -l.sum()
    pf = w.sum() / gl if gl > 0 else (np.inf if w.sum() > 0 else np.nan)
    eq = np.cumsum(R); dd = (np.maximum.accumulate(np.concatenate([[0], eq]))[1:] - eq).max()
    streak = worst = 0
    for r in R:
        streak = streak + 1 if r <= 0 else 0
        worst = max(worst, streak)
    avg_rr = (w.mean() / -l.mean()) if len(w) and len(l) and l.mean() < 0 else np.nan
    return dict(n=n, wr=len(w) / n, pf=pf, exp=R.mean(), maxdd=dd, avg_rr=avg_rr, worst_streak=worst, total_R=R.sum())


def wilson_lb(k, n, z=1.64):
    if n == 0: return np.nan
    p = k / n
    d = 1 + z * z / n
    return (p + z * z / (2 * n) - z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / d


def pvalue_mean_gt0(R):
    """One-sided p-value for mean(R) > 0 (normal approximation of the t-test)."""
    R = np.asarray(R, float)
    n = len(R)
    if n < 5 or R.std(ddof=1) == 0: return 1.0
    t = R.mean() / (R.std(ddof=1) / math.sqrt(n))
    return 0.5 * math.erfc(t / math.sqrt(2))


def boot_prob_positive(R, B=2000, seed=7):
    R = np.asarray(R, float)
    if len(R) < 5: return np.nan
    rng = np.random.default_rng(seed)
    m = rng.choice(R, (B, len(R))).mean(axis=1)
    return float((m > 0).mean())


def bh_qvalues(p):
    """Benjamini-Hochberg FDR across all pairs tested (we scan 55 pairs -> some will look good by luck)."""
    p = np.asarray(p, float)
    n = len(p); order = np.argsort(p); q = np.empty(n)
    prev = 1.0
    for rank, idx in zip(range(n, 0, -1), order[::-1]):
        prev = min(prev, p[idx] * n / rank); q[idx] = prev
    return q


def grade(oos, ins, monthly_pos_frac):
    """Composite 0-100 score. Win rate is only 10 points; profit factor, expectancy, consistency,
    drawdown and sample size carry the rest. Hard caps stop thin/negative evidence earning a high grade."""
    clip = lambda x: max(0.0, min(1.0, x))
    if oos["n"] == 0:
        return 0.0, "F"
    pf = oos["pf"] if np.isfinite(oos["pf"]) else 3.0
    s = 35 * clip((pf - 0.9) / 0.7) + 15 * clip(oos["exp"] / 0.25)
    both = (pf > 1.0) and np.isfinite(ins.get("pf", np.nan)) and ins["pf"] > 1.0
    s += 10 * (monthly_pos_frac if np.isfinite(monthly_pos_frac) else 0) + (10 if both else 0)
    s += 10 * clip(1 - oos["maxdd"] / 15) + 10 * clip((oos["wr"] - 0.40) / 0.20) + 10 * clip(oos["n"] / 60)
    if oos["n"] < 10: s = min(s, 47)          # not enough evidence for anything above F/D
    elif oos["n"] < 20: s = min(s, 63)        # cannot exceed C+
    if pf < 1.0 or oos["exp"] <= 0: s = min(s, 55)
    for th, g in GRADES:
        if s >= th: return round(s, 1), g
    return round(s, 1), "F"
