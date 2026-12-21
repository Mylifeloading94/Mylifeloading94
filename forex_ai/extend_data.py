"""Build an EXTENDED dataset (2024-01 .. 2026-12-21) for additional validation: fetch 2024-01..2025-09 for every pair in the
live watchlist and stitch it onto the existing 2026 files -> data/live_ext/. Read-only market data."""
import datetime as dt, os, time
import pandas as pd
from . import config as C
from .tl_client import TradeLocker

SRC = os.path.join(C.ROOT, "data", "live"); DST = os.path.join(C.ROOT, "data", "live_ext")
S, E = dt.datetime(2024, 1, 1, tzinfo=dt.timezone.utc), dt.datetime(2025, 10, 1, tzinfo=dt.timezone.utc)


def main():
    os.makedirs(DST, exist_ok=True)
    tl = TradeLocker("live", allow_live=True)                 # read-only history
    pairs = sorted(f[:-8] for f in os.listdir(SRC) if f.endswith("_M15.csv"))
    for n in pairs:
        out = os.path.join(DST, f"{n}_M15.csv")
        if os.path.exists(out): continue
        pre = os.path.join(SRC, "pre", f"{n}_M15.csv")
        if os.path.exists(pre): old = pd.read_csv(pre, parse_dates=["time"])
        else:
            rows, cur = [], S
            while cur < E:
                nxt = min(cur + dt.timedelta(days=200), E)
                rows += tl.history(n, "15m", int(cur.timestamp() * 1000), int(nxt.timestamp() * 1000)); cur = nxt
            old = pd.DataFrame(rows)
            old["time"] = pd.to_datetime(old.t, unit="ms", utc=True)
            old = old.drop(columns="t").rename(columns={"o": "open", "h": "high", "l": "low", "c": "close", "v": "volume"})
        new = pd.read_csv(os.path.join(SRC, f"{n}_M15.csv"), parse_dates=["time"])
        df = pd.concat([old, new]).drop_duplicates("time").sort_values("time")
        df.to_csv(out, index=False); print(n, len(df), df.time.min(), df.time.max(), flush=True)
    import shutil
    shutil.copy(os.path.join(SRC, "spread_snapshot.json"), os.path.join(DST, "spread_snapshot.json"))


if __name__ == "__main__":
    main()
