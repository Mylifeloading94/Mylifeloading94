"""Phase 7: TradeLocker paper / demo trader driven by the adaptive engine's champions.

SAFETY MODEL
  * default mode = paper: signals are generated and 'filled' in the journal, NOTHING is sent to a broker.
  * --mode demo sends orders to the DEMO host only, and only if ENABLE_EXECUTION=1 is set AND --confirm-demo is passed.
  * There is deliberately NO live order path in this build. The live account may be used as a read-only price feed.
  * Only pairs whose status is 'Trade' (validated) execute on demo; 'Watch' pairs are paper-only; 'Avoid' never trade.

Usage:
  python -m forex_ai.trader --once                       # one scan, print signals, no orders
  python -m forex_ai.trader --loop --mode paper          # paper trade every closed M15 bar
  ENABLE_EXECUTION=1 python -m forex_ai.trader --loop --mode demo --confirm-demo
"""
import argparse, csv, datetime as dt, os, time
import numpy as np
import pandas as pd
from . import config as C
from .adaptive import Store, DegradationMonitor, detect_regime
from .backtest import PairData
from .features import prepare
from .strategies import STRATEGIES
from .tl_client import TradeLocker

JOURNAL = os.path.join(C.RESULTS, "journal.csv")
JCOLS = ["Date", "Pair", "Position", "Entry", "Exit", "Lots", "StopLoss", "TakeProfit", "PnL", "Pips", "Strategy", "Grade", "Result",
         "RiskPct", "DurationMin", "Mode", "Status"]


def balance_equity(tl):
    d = tl.account_state().get("accountDetailsData", [])
    return (float(d[0]), float(d[1])) if len(d) > 1 else (None, None)   # [balance, projectedBalance(equity), ...]


def recent_bars(tl, pair, days=9):
    now = dt.datetime.now(dt.timezone.utc)
    rows = tl.history(pair, "15m", int((now - dt.timedelta(days=days)).timestamp() * 1000), int(now.timestamp() * 1000))
    df = pd.DataFrame(rows)
    df["time"] = pd.to_datetime(df.t, unit="ms", utc=True)
    df = df.rename(columns={"o": "open", "h": "high", "l": "low", "c": "close"}).drop(columns=["t"]).drop_duplicates("time").sort_values("time")
    return df[df.time + pd.Timedelta(minutes=15) <= pd.Timestamp(now)]        # drop the still-forming candle


def lots_for(balance, risk_pct, sl_dist, conv, pair=""):
    lots = np.floor(balance * risk_pct / 100 / (sl_dist * C.contract(pair) * conv) * 100) / 100
    return float(lots) if lots >= 0.01 else 0.0


def scan(feed, rank, store, history_days=9):
    """Return the list of fresh signals on the latest CLOSED bar for every validated/watched pair."""
    out = []
    champs = store.champions()
    for r in rank.itertuples():
        if r.status == "Avoid" or r.pair not in champs: continue
        strat, buf, tpr = champs[r.pair]["cfg"].split("|"); buf, tpr = float(buf), float(tpr)
        bars = recent_bars(feed, r.pair, history_days)
        if len(bars) < 300: continue
        f = prepare(bars)
        sig, ref = STRATEGIES[strat](f)
        if sig[-1] == 0: continue
        last = f.iloc[-1]
        if (pd.Timestamp.now(tz="UTC") - f.index[-1]) > pd.Timedelta(minutes=30): continue   # stale
        q = feed.quote(r.pair)
        if not (q.get("ap") and q.get("bp")): continue
        d = int(sig[-1]); ask, bid = q["ap"], q["bp"]; spread = ask - bid
        entry = ask if d > 0 else bid
        sl_dist = max((abs(entry - ref[-1]) + buf * last.atr) if np.isfinite(ref[-1]) else 1.2 * last.atr, 0.6 * last.atr)
        if sl_dist > 3 * last.atr or spread > C.MAX_COST_FRAC * sl_dist: continue          # same filters as the backtest
        out.append(dict(pair=r.pair, dir=d, strategy=strat, grade=r.grade, status=r.status, entry=entry, sl=entry - d * sl_dist,
                        tp=entry + d * tpr * sl_dist, sl_dist=sl_dist, spread=spread, bar=str(f.index[-1]), regime=detect_regime(f)["regime"]))
    return out


def log_journal(row):
    os.makedirs(C.RESULTS, exist_ok=True)
    new = not os.path.exists(JOURNAL)
    with open(JOURNAL, "a", newline="") as fh:
        w = csv.DictWriter(fh, JCOLS)
        if new: w.writeheader()
        w.writerow({k: row.get(k) for k in JCOLS})


def conv_rate(feed, pair):
    q = pair[3:]
    if q == "USD": return 1.0
    for name, inv in ((f"{q}USD", False), (f"USD{q}", True)):
        if name in feed.instruments():
            qt = feed.quote(name); mid = (qt["ap"] + qt["bp"]) / 2
            return 1 / mid if inv else mid
    raise KeyError(q)


def run_once(feed, execc, rank, store, mode, risk_pct, max_open=C.MAX_CONCURRENT):
    sigs = scan(feed, rank, store)
    bal, eq = balance_equity(execc if mode == "demo" else feed)
    print(f"[{dt.datetime.now(dt.timezone.utc):%Y-%m-%d %H:%M}] balance={bal} equity={eq} signals={len(sigs)}")
    open_n = len(execc.positions()) if mode == "demo" else 0
    for s in sigs:
        lots = lots_for(bal or C.START_BALANCE, risk_pct, s["sl_dist"], conv_rate(feed, s["pair"]), s["pair"])
        line = f"  {s['pair']} {'BUY' if s['dir'] > 0 else 'SELL'} {s['strategy']} grade={s['grade']} status={s['status']} entry={s['entry']:.5f} SL={s['sl']:.5f} TP={s['tp']:.5f} lots={lots}"
        if lots == 0: print(line + "  -> skipped: below minimum lot at this risk"); continue
        execute = (mode == "demo" and s["status"] == "Trade" and open_n < max_open)
        if execute:
            res = execc.place_market(s["pair"], "buy" if s["dir"] > 0 else "sell", lots, sl=round(s["sl"], 5), tp=round(s["tp"], 5))
            print(line + f"  -> DEMO ORDER {res}"); open_n += 1
        else:
            print(line + "  -> paper only")
        log_journal(dict(Date=s["bar"], Pair=s["pair"], Position="BUY" if s["dir"] > 0 else "SELL", Entry=s["entry"], StopLoss=s["sl"], TakeProfit=s["tp"],
                         Lots=lots, Strategy=s["strategy"], Grade=s["grade"], RiskPct=risk_pct, Mode="demo" if execute else "paper", Status="open"))
        store.log("signal", s["pair"], s)
    return sigs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["paper", "demo"], default="paper")
    ap.add_argument("--feed", choices=["live", "demo"], default="live", help="read-only market data source")
    ap.add_argument("--once", action="store_true"); ap.add_argument("--loop", action="store_true")
    ap.add_argument("--confirm-demo", action="store_true"); ap.add_argument("--risk", type=float, default=C.RISK_PCT)
    a = ap.parse_args()
    if a.mode == "demo" and not (a.confirm_demo and os.environ.get("ENABLE_EXECUTION") == "1"):
        raise SystemExit("Demo execution needs ENABLE_EXECUTION=1 and --confirm-demo. Nothing was sent.")
    rank = pd.read_csv(os.path.join(C.RESULTS, "pair_ranking.csv")); store = Store()
    feed = TradeLocker(a.feed, allow_live=(a.feed == "live"))      # read-only use
    execc = TradeLocker("demo") if a.mode == "demo" else feed
    while True:
        run_once(feed, execc, rank, store, a.mode, a.risk)
        if a.once or not a.loop: break
        now = dt.datetime.now(dt.timezone.utc)
        time.sleep(((15 - now.minute % 15) * 60 - now.second) + 8)        # wake just after the next M15 close


if __name__ == "__main__":
    main()
