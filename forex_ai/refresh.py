"""Read-only: append the newest 15m bars from the LIVE TradeLocker feed to data/live_ext/*_M15.csv; print account balance."""
import datetime as dt, os, pandas as pd
from . import config as C
from .tl_client import TradeLocker
U = dt.timezone.utc
def main():
    tl = TradeLocker("live", allow_live=True); now = dt.datetime.now(U); n = 0; last_all = None
    try: print("live account state:", {k: v for k, v in tl.account_state().items() if k in ("balance", "equity", "currency")})
    except Exception as e: print("acct", str(e)[:80])
    for f in sorted(os.listdir(C.DATA)):
        if not f.endswith("_M15.csv"): continue
        fp = os.path.join(C.DATA, f); d = pd.read_csv(fp, parse_dates=["time"]); last = d.time.max()
        rows = tl.history(f[:-8], "15m", int((last - pd.Timedelta(days=1)).timestamp() * 1000), int((now + dt.timedelta(hours=1)).timestamp() * 1000))
        if not rows: continue
        x = pd.DataFrame(rows); x["time"] = pd.to_datetime(x.t, unit="ms", utc=True); x = x.drop(columns="t").rename(columns={"o": "open", "h": "high", "l": "low", "c": "close", "v": "volume"})
        m = pd.concat([d, x]).drop_duplicates("time", keep="last").sort_values("time"); m.to_csv(fp, index=False); n += len(m) - len(d); last_all = m.time.max()
    print("added bars", n, "latest bar", last_all, "now", now)
main()
