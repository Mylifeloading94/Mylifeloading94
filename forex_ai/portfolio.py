"""Chronological portfolio simulation of selected trades: compounding balance, risk-based lot sizing,
concurrency + per-currency exposure caps, daily-loss limit and a drawdown kill-switch."""
import numpy as np
import pandas as pd
from . import config as C


def simulate_portfolio(trades, start_balance=C.START_BALANCE, risk_pct=C.RISK_PCT, daily_loss_pct=2.0, kill_dd_pct=15.0):
    t = trades.sort_values("entry_time").reset_index(drop=True)
    bal, peak = start_balance, start_balance
    open_pos, rows, halted = [], [], False
    day_start_bal, cur_day, day_blocked = bal, None, False
    for _, r in t.iterrows():
        et = r.entry_time
        # settle trades that exited before this entry
        still = []
        for p in open_pos:
            if p["exit_time"] <= et: bal += p["pnl"]
            else: still.append(p)
        open_pos = still
        peak = max(peak, bal)
        if (peak - bal) / peak * 100 >= kill_dd_pct: halted = True
        if halted: break
        day = et.date()
        if day != cur_day: cur_day, day_start_bal, day_blocked = day, bal, False
        if (day_start_bal - bal) / day_start_bal * 100 >= daily_loss_pct: day_blocked = True
        if day_blocked or len(open_pos) >= C.MAX_CONCURRENT: continue
        base, quote = r.pair[:3], r.pair[3:]
        exp = {}
        for p in open_pos:
            exp[p["pair"][:3]] = exp.get(p["pair"][:3], 0) + p["dir"]
            exp[p["pair"][3:]] = exp.get(p["pair"][3:], 0) - p["dir"]
        if exp.get(base, 0) * r.dir >= C.MAX_PER_CURRENCY or -exp.get(quote, 0) * r.dir >= C.MAX_PER_CURRENCY: continue
        risk_usd = bal * risk_pct / 100
        lots = np.floor(risk_usd / (r.sl_dist * C.CONTRACT * r.conv) * 100) / 100
        if lots < 0.01 or lots * r.sl_dist * C.CONTRACT * r.conv > 2 * risk_usd: continue
        pnl = r.dir * (r.exit - r.entry) * lots * C.CONTRACT * r.conv - C.COMMISSION_RT_PER_LOT * lots
        pip = C.pip_size(r.entry)
        open_pos.append(dict(pair=r.pair, dir=r.dir, exit_time=r.exit_time, pnl=pnl))
        rows.append(dict(Date=et, Pair=r.pair, Position="BUY" if r.dir > 0 else "SELL", Entry=r.entry, Exit=r.exit,
                         Lots=lots, StopLoss=r.sl, TakeProfit=r.tp, PnL=pnl, Pips=r.dir * (r.exit - r.entry) / pip,
                         Strategy=r.strategy, ExitTime=r.exit_time, Reason=r.reason, RiskPct=lots * r.sl_dist * C.CONTRACT * r.conv / bal * 100,
                         DurationMin=(r.exit_time - et).total_seconds() / 60, R=r.R, BalanceBefore=bal, ConfigBuf=r.buf, ConfigTP=r.tpr))
    for p in open_pos: bal += p["pnl"]
    return pd.DataFrame(rows), bal, halted
