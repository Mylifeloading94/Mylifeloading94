"""Download real broker M15 history for every FOREX instrument + a live bid/ask spread snapshot.

Usage: TL_EMAIL=.. TL_PASSWORD=.. TL_SERVER=.. python -m forex_ai.fetch_data
Bars are BID-sourced (broker 'barSource'); nothing is synthesised. A pair with missing
data is written as-is and flagged by the coverage report, never filled in.
Warm-up from 2025-10-01 feeds indicators only; trades are only taken from 2026-01-01.
"""
import datetime as dt, json, os, time
import pandas as pd
from .tl_client import TradeLocker

from . import config as C
DATA = C.DATA
START = dt.datetime(2025, 10, 1, tzinfo=dt.timezone.utc)
END = dt.datetime(2026, 12, 22, tzinfo=dt.timezone.utc)


def ms(d): return int(d.timestamp() * 1000)


def main():
    os.makedirs(DATA, exist_ok=True)
    env = C.COST_MODEL
    tl = TradeLocker(env, allow_live=(env == "live"))   # live use here is READ-ONLY market data
    names = tl.forex_names()
    spreads, cover = {}, []
    for n in names:
        q = tl.quote(n)
        if not (q.get("ap") and q.get("bp")):
            cover.append((n, 0, "no live quote -> not tradable, excluded", None)); continue
        rows, cur = [], START
        while cur < END:                       # 30k-bar request cap -> ~9 month chunks of M15
            nxt = min(cur + dt.timedelta(days=200), END)
            rows += tl.history(n, "15m", ms(cur), ms(nxt))
            cur = nxt
        df = pd.DataFrame(rows)
        if df.empty:
            cover.append((n, 0, None, None)); continue
        df["time"] = pd.to_datetime(df.t, unit="ms", utc=True)
        df = df.drop(columns="t").drop_duplicates("time").sort_values("time")
        df = df.rename(columns={"o": "open", "h": "high", "l": "low", "c": "close", "v": "volume"})
        df.to_csv(os.path.join(DATA, f"{n}_M15.csv"), index=False)
        if True:
            spreads[n] = {"bid": q["bp"], "ask": q["ap"], "spread": q["ap"] - q["bp"],
                          "time": dt.datetime.now(dt.timezone.utc).isoformat()}
        cover.append((n, len(df), str(df.time.min()), str(df.time.max())))
        print(f"{n:8s} {len(df):6d} bars  {df.time.min()} -> {df.time.max()}", flush=True)
        time.sleep(0.2)
    json.dump(spreads, open(os.path.join(DATA, "spread_snapshot.json"), "w"), indent=1)
    pd.DataFrame(cover, columns=["pair", "bars", "first", "last"]).to_csv(os.path.join(DATA, "coverage.csv"), index=False)


if __name__ == "__main__":
    main()
