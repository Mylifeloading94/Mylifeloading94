"""Pre-registered intraday factor study (signal discovery with a replication gate).

Hypotheses (fixed BEFORE looking at results; each tested both signs => 2-sided):
  asia_mom     sign(p07-p00)      hold 07->16 UTC       prevday_mom  sign(p00-p00_prev)   hold 07->16
  lon_hr_mom   sign(p08-p07)      hold 08->16            ny_hr_mom    sign(p13-p12)        hold 13->17
  range_pos    sign(loc-0.5) of 07:00 price in prior-day range, hold 07->16
Discovery period: 2024-03..2025-12.  Replication: 2026.  A factor is real only if the sign agrees, |t|>2.6 (Bonferroni, 5 tests)
in discovery, p<0.05 same sign in replication, AND mean gross move > modelled round-trip cost.
Daily cross-sectional averages are used for the t-stat (conservative: pairs are correlated through USD).
"""
import os, sys
os.environ.setdefault("EXTENDED", "1"); os.environ.setdefault("COST_MODEL", "live")
import numpy as np, pandas as pd
from . import config as C

H = lambda d, h: d.index[(d.index.hour == h) & (d.index.minute == 0)]


def pair_frame(pair):
    d = pd.read_csv(os.path.join(C.DATA, f"{pair}_M15.csv"), parse_dates=["time"]).drop_duplicates("time").set_index("time").sort_index()
    o = d.open
    px = {h: o[(o.index.hour == h) & (o.index.minute == 0)] for h in (0, 7, 8, 12, 13, 16, 17)}
    for k in px: px[k].index = px[k].index.normalize()
    day = pd.DataFrame(px).dropna()
    daily = d.resample("1D").agg({"high": "max", "low": "min"}).shift(1)               # PRIOR day range only
    day = day.join(daily.rename(columns={"high": "ph", "low": "pl"}))
    day["p00_prev"] = day[0].shift(1)
    tr = pd.concat([d.high - d.low, (d.high - d.close.shift()).abs(), (d.low - d.close.shift()).abs()], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1 / 14, adjust=False).mean()
    a7 = atr[(atr.index.hour == 6) & (atr.index.minute == 45)]; a7.index = a7.index.normalize()   # ATR known BEFORE 07:00
    day["atr"] = a7
    return day.dropna(subset=["atr"])


def study():
    sp = C.load_spreads(); rows = []
    for fn in sorted(os.listdir(C.DATA)):
        if not fn.endswith("_M15.csv"): continue
        pair = fn[:-8]; day = pair_frame(pair)
        pip = C.pip_size(day[7].median()); cost = 1.25 * max(sp[pair]["spread"], C.SPREAD_FLOOR_PIPS * pip)   # spread + slippage, one round trip
        loc = (day[7] - day.pl) / (day.ph - day.pl)
        S = {"asia_mom": (np.sign(day[7] - day[0]), day[16] - day[7]), "prevday_mom": (np.sign(day[0] - day.p00_prev), day[16] - day[7]),
             "lon_hr_mom": (np.sign(day[8] - day[7]), day[16] - day[8]), "ny_hr_mom": (np.sign(day[13] - day[12]), day[17] - day[13]),
             "range_pos": (np.sign(loc - 0.5), day[16] - day[7])}
        for name, (sg, mv) in S.items():
            r = pd.DataFrame({"gross": sg * mv / day.atr, "cost": cost / day.atr}).dropna()
            r["pair"], r["factor"] = pair, name; rows.append(r)
    A = pd.concat(rows); A.index.name = "date"; A = A.reset_index()
    A["per"] = np.where(A.date < pd.Timestamp("2026-01-01", tz="UTC"), "discovery 2024-03..2025-12", "replication 2026")
    out = []
    for (f, per), g in A.groupby(["factor", "per"]):
        ts = g.groupby("date").gross.mean()                                    # one number per day (cross-sectional mean)
        t = ts.mean() / (ts.std(ddof=1) / np.sqrt(len(ts)))
        out.append(dict(factor=f, period=per, pair_days=len(g), mean_gross_ATR=g.gross.mean(), mean_cost_ATR=g.cost.mean(), net_ATR=g.gross.mean() - g.cost.mean(),
                        hit=(g.gross > 0).mean(), t_daily=t))
    R = pd.DataFrame(out)
    print(R.round(4).to_string(index=False))
    R.to_csv(os.path.join(C.RESULTS, "factor_study.csv"), index=False)
    return R


if __name__ == "__main__":
    os.makedirs(C.RESULTS, exist_ok=True); study()
