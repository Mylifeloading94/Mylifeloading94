"""Read-only: 15m history 2022-11-01..2024-01-01 for every instrument -> data/live_ext/pre2/."""
import datetime as dt, os, threading, queue
import pandas as pd
from . import config as C
from .tl_client import TradeLocker
U = dt.timezone.utc; OUT = os.path.join(C.ROOT, "data", "live_ext", "pre2")
S, E = dt.datetime(2022, 11, 1, tzinfo=U), dt.datetime(2024, 1, 1, tzinfo=U)
def work(q, tl, errs):
    while True:
        try: pair = q.get_nowait()
        except queue.Empty: return
        fp = os.path.join(OUT, f"{pair}_M15.csv")
        if os.path.exists(fp): continue
        try:
            rows, cur = [], S
            while cur < E:
                nx = min(cur + dt.timedelta(days=200), E); rows += tl.history(pair, "15m", int(cur.timestamp() * 1000), int(nx.timestamp() * 1000)); cur = nx
            if not rows: errs.append((pair, "empty")); continue
            d = pd.DataFrame(rows); d["time"] = pd.to_datetime(d.t, unit="ms", utc=True)
            d.drop(columns="t").drop_duplicates("time").sort_values("time").rename(columns={"o": "open", "h": "high", "l": "low", "c": "close", "v": "volume"}).to_csv(fp, index=False)
        except Exception as e: errs.append((pair, str(e)[:80]))
if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True); q = queue.Queue(); errs = []
    for f in sorted(os.listdir(os.path.join(C.ROOT, "data", "live_ext"))):
        if f.endswith("_M15.csv"): q.put(f[:-8])
    ths = [threading.Thread(target=work, args=(q, TradeLocker("live", allow_live=True), errs)) for _ in range(4)]
    [t.start() for t in ths]; [t.join() for t in ths]; print("errors", errs); print(len(os.listdir(OUT)), "files")
