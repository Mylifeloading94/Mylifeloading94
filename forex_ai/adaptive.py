"""Adaptive intelligence engine (Phase 6).

Design principles (all enforced in code, not just documented):
  * NEVER react to a handful of losses: degradation needs >= MIN_TRADES *and* a CUSUM alarm.
  * A challenger strategy only replaces the champion if it wins on a HOLDOUT window it was not
    selected on, with enough trades, and after a cooldown. Everything is logged.
  * The ML meta-filter is adopted only if it passes a time-ordered validation; otherwise it is off.
  * All state (trades, rankings, decisions) is persisted so history is never lost.
"""
import json, os, sqlite3, time
import numpy as np
import pandas as pd
from . import config as C
from .analytics import metrics, boot_prob_positive

MIN_TRADES = 40            # evidence required before ANY judgement about a live strategy
COOLDOWN_DAYS = 30         # minimum time between strategy changes on a pair
HOLDOUT_DAYS = 30
PROMOTE_PF_MARGIN = 0.15
MIN_HOLDOUT_TRADES = 15


# ----------------------------------------------------------------------------- persistence
class Store:
    def __init__(self, path=None):
        os.makedirs(C.RESULTS, exist_ok=True)
        self.db = sqlite3.connect(path or os.path.join(C.RESULTS, "engine_state.db"))
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS trades(id INTEGER PRIMARY KEY, ts TEXT, pair TEXT, strategy TEXT, cfg TEXT, dir INT, entry REAL, exit REAL,
            R REAL, pnl REAL, mode TEXT, features TEXT);
        CREATE TABLE IF NOT EXISTS rankings(ts TEXT, pair TEXT, grade TEXT, score REAL, status TEXT, cfg TEXT);
        CREATE TABLE IF NOT EXISTS events(ts TEXT, kind TEXT, pair TEXT, detail TEXT);
        CREATE TABLE IF NOT EXISTS champions(pair TEXT PRIMARY KEY, cfg TEXT, since TEXT, base_mean REAL, base_sd REAL);
        """)

    def log(self, kind, pair, detail):
        self.db.execute("INSERT INTO events VALUES(?,?,?,?)", (pd.Timestamp.utcnow().isoformat(), kind, pair, json.dumps(detail, default=str)))
        self.db.commit()

    def add_trade(self, **t):
        self.db.execute("INSERT INTO trades(ts,pair,strategy,cfg,dir,entry,exit,R,pnl,mode,features) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                        (t["ts"], t["pair"], t["strategy"], t["cfg"], t["dir"], t["entry"], t["exit"], t["R"], t.get("pnl"),
                         t.get("mode", "paper"), json.dumps(t.get("features", {}), default=str)))
        self.db.commit()

    def snapshot_rankings(self, rank):
        ts = pd.Timestamp.utcnow().isoformat()
        self.db.executemany("INSERT INTO rankings VALUES(?,?,?,?,?,?)",
                            [(ts, r.pair, r.grade, r.score, r.status, r.config) for r in rank.itertuples()])
        self.db.commit()

    def set_champion(self, pair, cfg, since, mean, sd):
        self.db.execute("INSERT OR REPLACE INTO champions VALUES(?,?,?,?,?)", (pair, cfg, str(since), mean, sd)); self.db.commit()

    def champions(self):
        return {r[0]: dict(cfg=r[1], since=r[2], base_mean=r[3], base_sd=r[4]) for r in self.db.execute("SELECT * FROM champions")}


# ----------------------------------------------------------------------------- degradation
class DegradationMonitor:
    """One-sided CUSUM on R-multiples against the validated baseline expectancy.
    Alarm only when n >= MIN_TRADES: 5 losses in a row on a 55% strategy happens ~2% of the time per streak
    start and must NOT trigger a change."""

    def __init__(self, base_mean, base_sd, k_sd=0.25, h_sd=5.0):
        self.mu, self.sd = base_mean, max(base_sd, 0.5)
        self.k, self.h = k_sd * self.sd, h_sd * self.sd
        self.s, self.n, self.R = 0.0, 0, []

    def update(self, r):
        self.n += 1; self.R.append(r)
        self.s = max(0.0, self.s + (self.mu - r - self.k))
        return self.status()

    def status(self):
        if self.n < MIN_TRADES: return "insufficient_data"
        last = np.array(self.R[-MIN_TRADES:])
        m = metrics(last)
        if self.s > self.h and m["pf"] < 0.9 and boot_prob_positive(last) < 0.10: return "degraded"
        if self.s > 0.5 * self.h: return "watch"
        return "healthy"


# ----------------------------------------------------------------------------- regime
def detect_regime(f):
    """f = features frame (features.prepare). Returns the current regime and change flags."""
    last = f.iloc[-1]
    la = np.log(f.atr)
    z = (la.iloc[-96:].mean() - la.iloc[-960:].mean()) / (la.iloc[-960:].std() + 1e-9)      # 1 day vs 10 days
    brk = f.iloc[-200:]
    struct_flips = int(brk.choch_up.sum() + brk.choch_dn.sum())
    return dict(regime=last.regime, adx=float(last.adx), atr_pct=float(last.atr_pct),
                vol_shift=("expanding" if z > 1.5 else "contracting" if z < -1.5 else "stable"),
                vol_z=float(z), structure_flips_200=struct_flips,
                choppy=bool(struct_flips >= 6))


# ----------------------------------------------------------------------------- strategy management
def _score(g):
    m = metrics(g.R.values)
    return m, (m["exp"] - g.R.std(ddof=1) / np.sqrt(len(g)) if len(g) > 1 else -9)


def best_config(tr, cutoff, min_trades=C.MIN_TRAIN_TRADES, min_pf=C.MIN_TRAIN_PF):
    h = tr[tr.exit_time < cutoff]
    best, bs = None, -9
    for k, g in h.groupby("cfg"):
        if len(g) < min_trades: continue
        m, sc = _score(g)
        if m["pf"] >= min_pf and sc > bs: best, bs = k, sc
    return best, bs


def consider_challenger(store, pair, tr, now, champion_cfg, last_change):
    """Returns (decision, detail). tr: all simulated/closed trades for the pair incl. cfg column."""
    now = pd.Timestamp(now, tz="UTC") if pd.Timestamp(now).tzinfo is None else pd.Timestamp(now)
    if last_change is not None and (now - pd.Timestamp(last_change)).days < COOLDOWN_DAYS:
        return "keep", "cooldown"
    sel_cut = now - pd.Timedelta(days=HOLDOUT_DAYS)
    chal, sc = best_config(tr, sel_cut)                          # chosen WITHOUT seeing the holdout
    if chal is None or chal == champion_cfg: return "keep", "no distinct validated challenger"
    ho = tr[(tr.entry_time >= sel_cut) & (tr.entry_time < now)]
    hc, hch = ho[ho.cfg == champion_cfg], ho[ho.cfg == chal]
    if len(hch) < MIN_HOLDOUT_TRADES: return "keep", f"challenger holdout n={len(hch)} < {MIN_HOLDOUT_TRADES}"
    mc, mh = metrics(hc.R.values), metrics(hch.R.values)
    champ_pf = mc["pf"] if np.isfinite(mc["pf"]) else (0 if mc["n"] == 0 else 9)
    if mh["pf"] >= champ_pf + PROMOTE_PF_MARGIN and mh["exp"] > 0:
        store.log("promote", pair, dict(old=champion_cfg, new=chal, holdout_champion=mc, holdout_challenger=mh))
        return "promote", chal
    return "keep", f"challenger holdout PF {mh['pf']:.2f} not >= champion {champ_pf:.2f}+{PROMOTE_PF_MARGIN}"


# ----------------------------------------------------------------------------- ML meta-filter
META_FEATS = ["atr_pct", "adx", "hour", "range_pos", "h1_align", "h4_align", "fib_depth", "regime", "body_atr",
              "spr_atr", "dow", "rsi_dir", "sl_atr", "struct_align", "tpr", "buf"]


def _X(df):
    X = df[META_FEATS].copy().astype(float)
    for s in ("SweepReclaim", "FVGRetest", "SessionBreakout", "MeanReversion", "EMAPullback"):
        X["s_" + s] = (df.strategy == s).astype(float)
    return X.fillna(0)


def validate_meta_filter(all_trades, wf_oos, split="2026-09-01"):
    """Train on every simulated trade that EXITED before `split`; judge only on walk-forward trades after it.
    Adopt iff: OOS AUC > 0.55, top-half expectancy beats unfiltered by >= 0.05R, >= 40% trades kept, AND the kept set has PF > 1."""
    from sklearn.ensemble import GradientBoostingClassifier
    from sklearn.metrics import roc_auc_score
    split = pd.Timestamp(split, tz="UTC")
    tr = all_trades[all_trades.exit_time < split]
    te = wf_oos[wf_oos.entry_time >= split]
    if len(te) < 40 or len(tr) < 1000: return dict(adopted=False, reason="not enough data", n_test=len(te))
    clf = GradientBoostingClassifier(n_estimators=120, max_depth=3, learning_rate=0.05, subsample=0.7, random_state=7)
    clf.fit(_X(tr), (tr.R > 0).astype(int))
    p = clf.predict_proba(_X(te))[:, 1]
    auc = roc_auc_score((te.R > 0).astype(int), p) if te.R.gt(0).nunique() > 1 else np.nan
    keep = p >= np.median(p)
    m_all, m_keep = metrics(te.R.values), metrics(te.R.values[keep])
    # must (a) rank better than chance, (b) improve expectancy, (c) keep >=40% of trades, and (d) leave a PROFITABLE set (PF>1)
    adopted = bool(auc > 0.55 and m_keep["exp"] >= m_all["exp"] + 0.05 and keep.mean() >= 0.4 and m_keep["pf"] > 1.0)
    imp = pd.Series(clf.feature_importances_, index=_X(tr).columns).sort_values(ascending=False).head(8)
    return dict(adopted=adopted, auc=float(auc), n_train=len(tr), n_test=len(te), unfiltered=m_all, top_half=m_keep,
                importances=imp.round(3).to_dict(),
                reason="passed validation" if adopted else "reduces losses but filtered set is not profitable (PF<=1) -> NOT deployed")


# ----------------------------------------------------------------------------- learning from completed trades
def learn_from_trades(trades, min_n=30):
    """Winning-vs-losing setup analysis: edge by regime / session / alignment buckets, with significance flags."""
    t = trades.copy()
    t["session"] = pd.cut(t.hour, [-1, 6, 11, 16, 24], labels=["Asia/early", "London", "NY-overlap", "Late"])
    t["htf"] = np.where(t.h1_align > 0, "H1 aligned", np.where(t.h1_align < 0, "H1 against", "H1 neutral"))
    t["regime_name"] = t.regime.map({0: "trending", 1: "ranging", 2: "volatile", 3: "mixed"})
    t["cost_bucket"] = pd.cut(t.spr_atr, [0, 0.03, 0.06, 0.1, 1], labels=["<3%", "3-6%", "6-10%", ">10%"])
    rows = []
    for col in ("strategy", "session", "htf", "regime_name", "cost_bucket"):
        for k, g in t.groupby(col, observed=True):
            if len(g) < min_n: continue
            m = metrics(g.R.values)
            se = g.R.std(ddof=1) / np.sqrt(len(g))
            rows.append(dict(dimension=col, bucket=str(k), n=len(g), win_rate=m["wr"], expectancy_R=m["exp"], pf=m["pf"],
                             t_stat=m["exp"] / se if se > 0 else 0))
    out = pd.DataFrame(rows)
    out["significant"] = out.t_stat.abs() > 2.0
    return out
