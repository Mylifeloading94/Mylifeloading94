"""Forward trader for the FROZEN 'cheap-spread' rule set (see results_acct700/REPORT_180d_700.md).

Modes
  paper : scan + journal, nothing sent.
  live  : sends REAL orders to the LIVE TradeLocker account. Requires BOTH  ENABLE_LIVE_EXECUTION=1  and  --confirm-live.
Hard safeguards (all enforced in code, none optional):
  * every order carries a stop-loss and take-profit;  risk 2% of live balance per trade (lot floor 0.01, skip if min-lot risk > 2x target)
  * max 4 open, max 2 same-direction per currency, 1 per pair, entries only 06:00-17:00 UTC, everything closed by 20:45 UTC (no overnight)
  * daily-loss stop 2% of day-start balance, drawdown kill-switch 15% from peak -> writes KILL file, no further orders until the file is deleted
  * real quoted spread is logged for every pair each cycle (results_forward/spreads.csv) so the backtest cost model can be audited
Credentials only via TL_EMAIL / TL_PASSWORD / TL_SERVER env vars.
"""
import argparse, csv, datetime as dt, json, os, time, warnings
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd
os.environ.setdefault("EXTENDED", "1"); os.environ.setdefault("COST_MODEL", "live")
from . import config as C
from .features import prepare
from .ta_lib import LIB
from .tl_client import TradeLocker

OUT = os.path.join(C.ROOT, "results_forward"); os.makedirs(OUT, exist_ok=True)
STATE, KILL = os.path.join(OUT, "state.json"), os.path.join(OUT, "KILL")
FROZEN = [("Keltner fade", 1.5, 0.40), ("ADX trend pullback", 3.0, 0.30), ("EMAPullback", 2.5, 0.15), ("Engulfing at extreme", 2.5, 0.15)]
CHEAP = 0.05; ENTRY_H = (6, 17); FLAT_H = 20.75; MAX_OPEN, MAX_CCY = 4, 2; DAILY_STOP, KILL_DD = 2.0, 15.0
JCOLS = ["time_utc", "event", "pair", "side", "strategy", "lots", "entry", "sl", "tp", "spread", "atr", "spread_over_atr", "risk_usd", "balance", "detail"]


def now(): return dt.datetime.now(dt.timezone.utc)
def jlog(**k):
    new = not os.path.exists(os.path.join(OUT, "journal.csv"))
    with open(os.path.join(OUT, "journal.csv"), "a", newline="") as fh:
        w = csv.DictWriter(fh, JCOLS); (w.writeheader() if new else None); w.writerow({c: k.get(c) for c in JCOLS} | {"time_utc": now().isoformat(timespec="seconds")})
def load_state(): return json.load(open(STATE)) if os.path.exists(STATE) else {}
def save_state(s): json.dump(s, open(STATE, "w"), indent=1)


def bars(tl, pair, days=20, asof=None):
    end = asof or now(); rows = tl.history(pair, "15m", int((end - dt.timedelta(days=days)).timestamp() * 1000), int(end.timestamp() * 1000))
    d = pd.DataFrame(rows); d["time"] = pd.to_datetime(d.t, unit="ms", utc=True)
    d = d.rename(columns={"o": "open", "h": "high", "l": "low", "c": "close", "v": "volume"}).drop(columns="t").drop_duplicates("time").sort_values("time")
    return d[d.time + pd.Timedelta(minutes=15) <= pd.Timestamp(end)]            # closed candles only


def last_bar_signals(f):
    """[(strategy, dir, sl_atr, tp_r)] firing on the LAST bar of prepared frame f (rule set frozen)."""
    out = []
    for name, sa, tr in FROZEN:
        s = np.asarray(LIB[name](f), np.int8)
        if s[-1] != 0: out.append((name, int(s[-1]), sa, tr))
    return out


def digits(p): return 2 if p > 500 else (3 if p > 20 else 5)
def conv_rate(tl, pair, cache):
    q = pair[3:]
    if q == "USD": return 1.0
    for name, inv in ((f"{q}USD", False), (f"USD{q}", True)):
        if name in tl.instruments():
            if name not in cache: qt = tl.quote(name); cache[name] = (qt["ap"] + qt["bp"]) / 2
            return 1 / cache[name] if inv else cache[name]
    raise KeyError(q)


def acct(tl):
    d = tl.account_state().get("accountDetailsData", []); return float(d[0]), float(d[1])


def open_positions(tl):
    names = {str(i["tradableInstrumentId"]): n for n, i in tl.instruments().items()}; out = []
    for p in tl.positions():       # [id, instrumentId, routeId, side, qty, avgPrice, stopLossId, takeProfitId, openTime, pnl, ...]
        out.append(dict(id=p[0], pair=names.get(str(p[1]), str(p[1])), side=str(p[3]).lower(), qty=float(p[4]), sl=p[6], tp=p[7]))
    return out


def guards(tl, bal, eq, st):
    day = now().date().isoformat()
    if st.get("day") != day: st["day"], st["day_start"] = day, bal
    st["peak"] = max(st.get("peak", bal), bal); st.setdefault("start_balance", bal)
    if os.path.exists(KILL): return "KILL file present"
    if (st["peak"] - eq) / st["peak"] * 100 >= KILL_DD:
        open(KILL, "w").write(f"kill-switch {now().isoformat()} peak={st['peak']} equity={eq}"); return "drawdown kill-switch"
    if (st["day_start"] - eq) / st["day_start"] * 100 >= DAILY_STOP: return "daily loss stop"
    return None


def cycle(feed, ex, mode, risk, universe, st):
    t = now(); hf = t.hour + t.minute / 60; bal, eq = acct(ex)
    why = guards(ex, bal, eq, st); pos = open_positions(ex) if mode == "live" else []
    print(f"[{t:%m-%d %H:%M}] balance={bal:.2f} equity={eq:.2f} open={len(pos)} guard={why}")
    # force flat
    if mode == "live" and hf >= FLAT_H and pos:
        for p in pos: print("  FLAT", p["pair"], ex.close_position(p["id"])); jlog(event="flat_close", pair=p["pair"], balance=bal)
        return
    cache = {}; sp_rows = []
    held = {p["pair"] for p in pos}; ccy = {}
    for p in pos:
        s = 1 if p["side"] == "buy" else -1; ccy[p["pair"][:3]] = ccy.get(p["pair"][:3], 0) + s; ccy[p["pair"][3:]] = ccy.get(p["pair"][3:], 0) - s
    n_open = len(pos)
    for pair in universe:
        try:
            q = feed.quote(pair); ask, bid = q["ap"], q["bp"]; sp_rows.append((t.isoformat(timespec="seconds"), pair, bid, ask, ask - bid))
            if why or not (ENTRY_H[0] <= hf < ENTRY_H[1]) or t.weekday() > 4: continue
            if pair in held or n_open >= MAX_OPEN: continue
            b = bars(feed, pair)
            if len(b) < 400 or (pd.Timestamp(t) - b.time.iloc[-1]) > pd.Timedelta(minutes=30): continue
            f = prepare(b); atr = float(f.atr.iloc[-1]); sp = ask - bid
            if not np.isfinite(atr) or sp / atr >= CHEAP: continue
            for name, d, sa, tr in last_bar_signals(f):
                key = f"{pair}|{name}|{f.index[-1]}"
                if key in st.setdefault("seen", {}): continue
                st["seen"][key] = 1
                entry = ask if d > 0 else bid; sld = sa * atr
                if (sp * 1.25) > C.MAX_COST_FRAC * sld: continue
                base, quote = pair[:3], pair[3:]
                if ccy.get(base, 0) * d >= MAX_CCY or -ccy.get(quote, 0) * d >= MAX_CCY: continue
                risk_usd = bal * risk / 100; K = C.contract(pair); cv = conv_rate(feed, pair, cache)
                lots = np.floor(risk_usd / (sld * K * cv) * 100) / 100; real = lots * sld * K * cv
                dg = digits(entry); sl = round(entry - d * sld, dg); tp = round(entry + d * tr * sld, dg)
                row = dict(pair=pair, side="buy" if d > 0 else "sell", strategy=name, lots=lots, entry=entry, sl=sl, tp=tp, spread=sp, atr=atr, spread_over_atr=sp / atr, risk_usd=round(real, 2), balance=bal)
                if lots < 0.01 or real > 2 * risk_usd: jlog(event="skip_minlot", detail=f"risk@0.01={real:.2f} target={risk_usd:.2f}", **row); print("  skip (min lot)", pair, name); continue
                if mode == "live":
                    res = ex.place_market(pair, row["side"], float(lots), sl=sl, tp=tp); jlog(event="LIVE_ORDER", detail=json.dumps(res)[:300], **row)
                    print("  LIVE ORDER", pair, row["side"], name, lots, sl, tp, "->", res); n_open += 1; held.add(pair)
                    time.sleep(2); mine = [p for p in open_positions(ex) if p["pair"] == pair]
                    if not mine or not mine[0]["sl"] or str(mine[0]["sl"]) in ("None", "0", ""):          # never keep a position without a stop
                        for p in mine: print("  NO STOP ATTACHED -> closing", ex.close_position(p["id"]))
                        open(KILL, "w").write(f"order without stop {now().isoformat()} {pair} {res}"); jlog(event="NO_STOP_KILL", detail=json.dumps(res)[:200], **row); return
                    ccy[base] = ccy.get(base, 0) + d; ccy[quote] = ccy.get(quote, 0) - d
                else:
                    jlog(event="paper_signal", **row); print("  PAPER", pair, row["side"], name, lots, sl, tp); n_open += 1; held.add(pair)
        except Exception as e: print("  err", pair, str(e)[:100])
    with open(os.path.join(OUT, "spreads.csv"), "a", newline="") as fh: csv.writer(fh).writerows(sp_rows)
    st["seen"] = dict(list(st.get("seen", {}).items())[-3000:]); save_state(st)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--mode", choices=["paper", "live"], default="paper"); ap.add_argument("--risk", type=float, default=2.0)
    ap.add_argument("--confirm-live", action="store_true"); ap.add_argument("--loop", action="store_true"); a = ap.parse_args()
    if a.mode == "live" and not (a.confirm_live and os.environ.get("ENABLE_LIVE_EXECUTION") == "1"):
        raise SystemExit("LIVE execution needs ENABLE_LIVE_EXECUTION=1 and --confirm-live. Nothing was sent.")
    if a.risk > 2.0: raise SystemExit("risk capped at 2.0% (backtest showed 3% loses)")
    feed = TradeLocker("live", allow_live=True); ex = feed
    print("account:", ex.account_id, "accNum", ex.acc_num, "mode", a.mode, "risk", a.risk)
    universe = [x.strip() for x in open(os.path.join(os.path.dirname(__file__), "universe.txt")) if x.strip()]; st = load_state()
    while True:
        try: cycle(feed, ex, a.mode, a.risk, universe, st)
        except Exception as e: print('cycle error (will retry next bar):', str(e)[:150])
        if not a.loop: break
        n = now(); time.sleep(((15 - n.minute % 15) * 60 - n.second) + 10)


if __name__ == "__main__":
    main()
