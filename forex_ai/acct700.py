"""180-day backtest ($700 account) of the FROZEN 'cheap-spread' rule set on LIVE TradeLocker data.
Frozen BEFORE looking at the final window: one geometry per family = best min(PF_train, PF_valid) among configs passing the pre-declared rule.
EXTENDED=1 python -m forex_ai.acct700"""
import os, json, warnings
warnings.filterwarnings("ignore"); os.environ.setdefault("EXTENDED", "1"); os.environ.setdefault("COST_MODEL", "live")
import numpy as np, pandas as pd
from . import config as C, univ
from .research import load_closes
from . import scalp_engine as _se
from .scalp_engine import sim_signals
from .ta_lib import LIB
from .portfolio import simulate_portfolio
from .analytics import metrics

_se.GEOMS = sorted({(a, b) for _, a, b in [(0, 1.5, 0.40), (0, 3.0, 0.30), (0, 2.5, 0.15)]})
OUT = os.path.join(C.ROOT, "results_acct700" + os.environ.get("TAG", "")); os.makedirs(OUT, exist_ok=True)
FROZEN = [("Keltner fade", 1.5, 0.40), ("ADX trend pullback", 3.0, 0.30), ("EMAPullback", 2.5, 0.15), ("Engulfing at extreme", 2.5, 0.15)]
START = pd.Timestamp("2026-06-24", tz="UTC"); BAL = 700.0; REASON = {1: "SL", 2: "TP", 3: "EOD", 4: "TIME"}


def all_trades():
    univ.init(); rows = []
    for pair in sorted(univ.CL):
        P = univ.load_pair(pair); ts = P.f.index
        for name, sa, tr in FROZEN:
            s = np.asarray(LIB[name](P.f), np.int8).copy(); s[:P.start_i] = 0; s = np.where(univ.masks(P, s)["cheap"], s, 0).astype(np.int8)
            if not s.any(): continue
            e0, xi, R, d, ent, ext, sld, rs = sim_signals(P, s, detail=True)[(sa, tr)]
            if not len(e0): continue
            rows.append(pd.DataFrame(dict(pair=pair, strategy=name, dir=d, entry_time=ts[e0], exit_time=ts[xi] + pd.Timedelta(minutes=15), entry=ent, exit=ext, sl=ent - d * sld, tp=ent + d * tr * sld,
                                          sl_dist=sld, R=R, conv=P.conv[e0], reason=[REASON[k] for k in rs], buf=sa, tpr=tr)))
    return pd.concat(rows, ignore_index=True)


def main():
    T = all_trades(); T.to_pickle(os.path.join(OUT, "all_trades.pkl")); W = T[T.entry_time >= START].sort_values("entry_time")
    res = {"window": f"{START.date()} .. {W.entry_time.max().date()}", "bars_through": str(W.exit_time.max())}
    res["per_strategy_R"] = {n: dict(**{k: (round(v, 3) if isinstance(v, float) else v) for k, v in metrics(g.R.values).items() if k in ("n", "wr", "pf", "exp", "maxdd")}) for n, g in W.groupby("strategy")}
    res["combined_R"] = {k: (round(v, 3) if isinstance(v, float) else v) for k, v in metrics(W.R.values).items() if k in ("n", "wr", "pf", "exp", "maxdd", "worst_streak")}
    res["by_month"] = {str(k): [int(len(g)), round(float((g.R > 0).mean()), 3), round(float(g[g.R > 0].R.sum() / max(-g[g.R <= 0].R.sum(), 1e-9)), 2)] for k, g in W.groupby(W.entry_time.dt.to_period("M"))}
    res["account"] = {}
    for risk in (1.0, 2.0, 3.0):
        pf, bal, halted = simulate_portfolio(W, start_balance=BAL, risk_pct=risk)
        m = metrics(pf.R.values) if len(pf) else {}
        peak = BAL; dd = 0.0; b = BAL
        for x in pf.PnL: b += x; peak = max(peak, b); dd = max(dd, (peak - b) / peak * 100)
        res["account"][f"risk_{risk}%"] = dict(final_balance=round(float(bal), 2), return_pct=round((bal / BAL - 1) * 100, 1), trades=int(len(pf)), taken_of=int(len(W)), win_rate=round(float(m.get("wr", 0)), 3), pf=round(float(pf[pf.PnL > 0].PnL.sum() / max(-pf[pf.PnL <= 0].PnL.sum(), 1e-9)), 2) if len(pf) else None,
                                               max_dd_pct=round(dd, 1), halted=bool(halted), avg_win=round(float(pf[pf.PnL > 0].PnL.mean()), 2), avg_loss=round(float(pf[pf.PnL <= 0].PnL.mean()), 2), worst_streak=int(m.get("worst_streak", 0)))
        pf.to_csv(os.path.join(OUT, f"trades_risk{risk}.csv"), index=False)
    json.dump(res, open(os.path.join(OUT, "summary.json"), "w"), indent=1, default=str); print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
