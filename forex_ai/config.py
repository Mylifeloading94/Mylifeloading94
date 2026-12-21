"""Central configuration. Every assumption that affects results lives here and is echoed in the report."""
import json, os

ROOT = os.path.join(os.path.dirname(__file__), "..")
COST_MODEL = os.environ.get("COST_MODEL", "live")        # "live" = standard-spread live account, "demo" = raw-spread demo
EXT = os.environ.get("EXTENDED") == "1"                  # extended validation window Mar-2024 .. Dec-2026 (live data only)
DATA = os.path.join(ROOT, "data", "live_ext" if EXT else COST_MODEL)
RESULTS = os.path.join(ROOT, "results_ext" if EXT else ("results" if COST_MODEL == "live" else "results_demo"))

BT_START = "2024-03-01" if EXT else "2026-01-01"
BT_END = "2026-12-21 23:59"
OOS_WEEKS = ((__import__("pandas").Timestamp("2026-12-21") - __import__("pandas").Timestamp("2025-03-01")).days if EXT else 203) / 7
WF_FIRST_TEST_MONTH = "2025-03-01" if EXT else "2026-06-01"      # walk-forward: pick config on data < month start, trade that month
START_BALANCE = 10_000.0
RISK_PCT = 0.5                          # % of balance risked per trade in portfolio simulation
CONTRACT = 100_000                      # units per 1.00 lot
# Live account quotes ~0.7 pip on EURUSD => standard (spread-only) pricing: commission assumed 0.
# Demo account quotes 0.1 pip => raw-spread pricing: ASSUMED $7 round-trip per lot. (API does not expose commission.)
COMMISSION_RT_PER_LOT = 0.0 if COST_MODEL == "live" else 7.0
SLIP_SPREAD_FRAC = 0.25                 # slippage = max(0.2 pip, 25% of spread) on market entry and stop exits
SPREAD_FLOOR_PIPS = 0.25               # a one-off quote snapshot can understate the average spread -> floor it
SPREAD_MULT = 1.0                       # stress test knob (1.5 = 50% wider spreads)
MAX_COST_FRAC = float(os.environ.get("MAX_COST_FRAC", "0.15"))   # skip trade if spread > this fraction of the stop distance
ENTRY_HOURS = (6, 17)                   # UTC bar-open hours in which signals may fire
FLAT_HOUR = 20.75                       # force-flat time (UTC) -> no overnight holding
MAX_BARS = 32                           # time stop: 8h of M15 bars
MAX_CONCURRENT = 4
MAX_PER_CURRENCY = 2

GEOMS = [(b, r) for b in (0.3, 1.0) for r in (0.6, 1.0, 1.5, 2.0)]   # (stop buffer xATR, TP in R)

MIN_TRAIN_TRADES = 25
MIN_TRAIN_PF = 1.10


def pip_size(price):
    if price > 1000: return 0.1        # gold: 1 pip = $0.10
    return 0.01 if price > 20 else 0.0001


def contract(pair):
    return 100 if pair == "XAUUSD" else CONTRACT      # lotSize from the broker: 100 oz per lot


def spread_mult_by_hour(h):
    """Snapshot spread is taken in liquid hours; scale other sessions (documented assumption)."""
    if 7 <= h < 17: return 1.0
    if 6 <= h < 7 or 17 <= h < 21: return 1.3
    return 2.0


def load_spreads():
    p = os.path.join(DATA, "spread_snapshot.json")
    return json.load(open(p)) if os.path.exists(p) else {}
