"""Fetch 1m/5m (2025-12-10..), 30m/1H/4H (2024-01..) bars for every instrument, read-only, 4 threads -> data/mtf/."""
import datetime as dt, os, threading, queue, time
import pandas as pd
from . import config as C
from .tl_client import TradeLocker

OUT = os.path.join(C.ROOT, "data", "mtf"); U = dt.timezone.utc
PLAN = {"1m": (dt.datetime(2025, 12, 10, tzinfo=U), 20), "5m": (dt.datetime(2025, 12, 10, tzinfo=U), 100),
        "30m": (dt.datetime(2024, 1, 1, tzinfo=U), 300), "1H": (dt.datetime(2024, 1, 1, tzinfo=U), 600), "4H": (dt.datetime(2024, 1, 1, tzinfo=U), 1000)}
END = dt.datetime(2026, 12, 22, tzinfo=U)


def work(q, tl, log):
    while True:
        try: pair, res = q.get_nowait()
        except queue.Empty: return
        fp = os.path.join(OUT, f"{pair}_{res}.csv")
        if os.path.exists(fp): continue
        start, step = PLAN[res]; rows, cur = [], start
        try:
            while cur < END:
                nx = min(cur + dt.timedelta(days=step), END)
                rows += tl.history(pair, res, int(cur.timestamp() * 1000), int(nx.timestamp() * 1000)); cur = nx
            d = pd.DataFrame(rows); d["time"] = pd.to_datetime(d.t, unit="ms", utc=True)
            d = d.drop(columns="t").drop_duplicates("time").sort_values("time").rename(columns={"o": "open", "h": "high", "l": "low", "c": "close", "v": "volume"})
            d.to_csv(fp, index=False); log.append((pair, res, len(d)))
        except Exception as e:
            log.append((pair, res, f"ERR {e}"))


def main():
    os.makedirs(OUT, exist_ok=True)
    pairs = sorted(f[:-8] for f in os.listdir(os.path.join(C.ROOT, "data", "live_ext")) if f.endswith("_M15.csv"))
    q = queue.Queue(); log = []
    for res in ("4H", "1H", "30m", "5m", "1m"):
        for p in pairs: q.put((p, res))
    ths = [threading.Thread(target=work, args=(q, TradeLocker("live", allow_live=True), log)) for _ in range(4)]
    [t.start() for t in ths]
    n0 = q.qsize()
    while any(t.is_alive() for t in ths):
        time.sleep(30); print(f"remaining {q.qsize()}/{n0}  done {len(log)}  errors {sum(1 for x in log if isinstance(x[2], str))}", flush=True)
    print("ERRORS:", [x for x in log if isinstance(x[2], str)])


if __name__ == "__main__":
    main()
