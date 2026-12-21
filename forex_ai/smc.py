"""SMC "Sniper" strategy — implemented to the written spec (see .claude skill sniper-smc). One FIXED rule set, no per-pair tuning.

Sequence (all on closed bars; the limit order is only placed AFTER the setup bar closes):
 1. HTF bias    : 1H BOS/CHoCH state machine must be LONG (shorts: SHORT). NONE => no trade.
 2. 4H location : the ENTRY level must sit in the lower 40% of the last-20-bar 4H dealing range (shorts: upper 40%).
 3. Sweep       : of NAMED liquidity (PDH/PDL, Asian range, London range) with penetration 0.05-1.5 ATR and a close back
                  inside within 3 bars.
 4. MSS         : displacement candle (body >= 1.1 ATR) closing through the live M15 swing (BOS/CHoCH flag) whose
                  3-candle leg contains a fresh FVG >= 0.15 ATR.
 5. Entry       : limit at the OTE retrace of the leg (0.62) [variant CE: FVG midpoint]; valid for 16 bars; fills only on
                  trade-through (1 pip) and pays the spread; cancelled if the sweep extreme is breached first.
 6. Stop        : sweep extreme -/+ max(0.4 ATR, 3 x spread, 2 pips).
 7. Targets     : TP1 = 1R (close 50%, stop -> breakeven); TP2 = min(tp2_R x risk, next liquidity pool - 0.1 ATR).
 8. Gates       : >= 1.6R of room to the next liquidity pool; killzones 07:00-10:30 / 12:00-15:30 UTC; ATR percentile 30-90;
                  skip if the day's range >= 1.3 x ADR20; max 4 setups per day; flat by 20:45 UTC; one position per pair.
Not modelled: news filter (no calendar data).
Conservative fills: a bar touching both stop and target = stop; no target credit on the fill bar; stop gaps fill at the open.
"""
import numpy as np
import pandas as pd
from . import config as C
from .features import structure

KZ = ((7.0, 10.5), (12.0, 15.5))
FUNNEL = {}


def _f(k): FUNNEL[k] = FUNNEL.get(k, 0) + 1


def smc_prep(f, bias_rule="1h"):
    d = f[["open", "high", "low", "close"]]
    agg = {"open": "first", "high": "max", "low": "min", "close": "last"}
    h1 = d.resample(bias_rule, label="left", closed="left").agg(agg).dropna()      # bias timeframe (1H for M15 entries)
    st = structure(h1.high.values, h1.low.values, h1.close.values)["state"]
    h1_state = pd.Series(st, index=h1.index).shift(1).reindex(f.index, method="ffill").fillna(0).values
    h4 = d.resample("4h", label="left", closed="left").agg(agg).dropna()
    hi = h4.high.rolling(20).max().shift(1).reindex(f.index, method="ffill")
    lo = h4.low.rolling(20).min().shift(1).reindex(f.index, method="ffill")
    h4_pos = ((f.close - lo) / (hi - lo).replace(0, np.nan)).values
    h4_hi, h4_lo = hi.values, lo.values
    day = pd.Series(f.index.normalize(), index=f.index)
    dly = d.resample("1D").agg({"high": "max", "low": "min"}).dropna()
    adr = (dly.high - dly.low).rolling(20).mean().shift(1)
    pdh, pdl = dly.high.shift(1), dly.low.shift(1)
    P = {k: day.map(v).values for k, v in (("pdh", pdh), ("pdl", pdl), ("adr", adr))}
    hr = f.hour.values
    def sess(lo_h, hi_h, avail_h):
        m = (hr >= lo_h) & (hr < hi_h)
        g = f[m].groupby(f[m].index.normalize())
        H, L = g.high.max(), g.low.min()
        ok = hr >= avail_h
        return np.where(ok, day.map(H).values, np.nan), np.where(ok, day.map(L).values, np.nan)
    P["ah"], P["al"] = sess(0, 7, 7)          # Asian range (known from 07:00)
    P["lh"], P["ll"] = sess(7, 12, 12)        # London range (known from 12:00)
    run_hi = f.high.groupby(day).cummax(); run_lo = f.low.groupby(day).cummin()
    P["day_range"] = (run_hi - run_lo).values
    P["h1_state"], P["h4_pos"], P["h4_hi"], P["h4_lo"] = h1_state, h4_pos, h4_hi, h4_lo
    return P


def find_setups(P, S, entry_mode="OTE", strict=False):
    """Scan bars once, returning the list of limit-order setups (formed at bar close `i`)."""
    f = P.f; N = len(f)
    o, h, l, c, atr = P.o, P.h, P.l, P.c, P.atr
    body = f.body_atr.values; bos = (f.bos_up.values | f.choch_up.values); brk = (f.bos_dn.values | f.choch_dn.values)
    bull = c > o; bear = c < o
    apct = f.atr_pct.values; hf = P.hourf; dow = f.dow.values
    days = f.index.normalize().values
    out, active = [], []          # active sweeps: dict(dir, lvl, ext, j, conf)
    per_day = {}
    start = max(P.start_i - 5, 3)
    for i in range(start, N):
        a = atr[i]
        if not np.isfinite(a) or a <= 0: continue
        # --- new sweeps of named liquidity
        for lv in (S["pdl"][i], S["al"][i], S["ll"][i]):
            if np.isfinite(lv) and l[i] < lv - 0.05 * a and (lv - l[i]) <= 1.5 * a and not any(s["dir"] == 1 and s["lvl"] == lv for s in active):
                _f('sweep'); active.append(dict(dir=1, lvl=lv, ext=l[i], j=i, conf=c[i] > lv))
        for lv in (S["pdh"][i], S["ah"][i], S["lh"][i]):
            if np.isfinite(lv) and h[i] > lv + 0.05 * a and (h[i] - lv) <= 1.5 * a and not any(s["dir"] == -1 and s["lvl"] == lv for s in active):
                _f('sweep'); active.append(dict(dir=-1, lvl=lv, ext=h[i], j=i, conf=c[i] < lv))
        keep = []
        for s in active:
            if s["j"] < i:                                   # update extreme / confirmation on later bars
                if s["dir"] == 1:
                    s["ext"] = min(s["ext"], l[i]); s["conf"] = s["conf"] or c[i] > s["lvl"]
                else:
                    s["ext"] = max(s["ext"], h[i]); s["conf"] = s["conf"] or c[i] < s["lvl"]
            if (not s["conf"] and i - s["j"] > getattr(P, "w_conf", 3)) or i - s["j"] > getattr(P, "w_life", 12): continue
            if (s["dir"] == 1 and (lv_pen := s["lvl"] - s["ext"]) > 1.5 * a) or (s["dir"] == -1 and s["ext"] - s["lvl"] > 1.5 * a): continue
            keep.append(s)
        active = keep
        if i < P.start_i or i < 2: continue
        # --- MSS: displacement bar k=i-1 with FVG completed by bar i (candles i-2, i-1, i)
        k = i - 1
        for s in list(active):
            if not s["conf"] or s["j"] > k: continue
            d = s["dir"]; _f('confirmed_alive')
            if d == 1:
                if not (bull[k] and body[k] >= 1.1 and bos[k] and l[i] - h[i - 2] >= 0.15 * a): continue
                fvg_lo, fvg_hi = h[i - 2], l[i]
                leg_ext, leg_far = s["ext"], max(h[s["j"]:i + 1])
                E = (fvg_lo + fvg_hi) / 2 if entry_mode == "CE" else leg_far - 0.62 * (leg_far - leg_ext)
                if not (E < c[i] and E > leg_ext): continue
            else:
                if not (bear[k] and body[k] >= 1.1 and brk[k] and l[i - 2] - h[i] >= 0.15 * a): continue
                fvg_hi, fvg_lo = l[i - 2], h[i]
                leg_ext, leg_far = s["ext"], min(l[s["j"]:i + 1])
                E = (fvg_lo + fvg_hi) / 2 if entry_mode == "CE" else leg_far + 0.62 * (leg_ext - leg_far)
                if not (E > c[i] and E < leg_ext): continue
            _f('mss')
            # gates -------------------------------------------------------------------------------------------
            if not any(lo_ <= hf[i] < hi_ for lo_, hi_ in KZ) or dow[i] >= 5: continue
            _f('killzone')
            if S["h1_state"][i] != d: continue
            _f('h1_bias')
            if strict:
                rng4 = S["h4_hi"][i] - S["h4_lo"][i]                  # 4H location is judged at the ENTRY level, not the displacement close
                pos = (E - S["h4_lo"][i]) / rng4 if rng4 > 0 else np.nan
                if not np.isfinite(pos) or (d == 1 and pos > 0.40) or (d == -1 and pos < 0.60): continue
            _f('h4_pd')
            if strict and not (0.30 <= apct[i] <= 0.90): continue
            _f('atr_pct')
            if strict and np.isfinite(S["adr"][i]) and S["day_range"][i] >= 1.3 * S["adr"][i]: continue
            cands = [x for x in (S["pdh"][i], S["ah"][i], S["lh"][i], P.f.hi40.values[i]) if np.isfinite(x) and x > E] if d == 1 else \
                    [x for x in (S["pdl"][i], S["al"][i], S["ll"][i], P.f.lo40.values[i]) if np.isfinite(x) and x < E]
            _f('adr')
            if strict and not cands: continue
            dol = (min(cands) if d == 1 else max(cands)) if cands else np.nan
            key = days[i]
            if per_day.get(key, 0) >= 4: continue
            per_day[key] = per_day.get(key, 0) + 1
            _f('setup'); out.append(dict(i=i, dir=d, E=E, ext=s["ext"], dol=dol))
            active = [x for x in active if x["dir"] != d]       # one setup per sweep burst (no duplicate orders)
            break
    return out


def simulate_setups(P, setups, tp2_r=2.5, fill_win=None, max_bars=None, strict=False):
    fill_win = fill_win or getattr(P, "w_fill", 16); max_bars = max_bars or getattr(P, "w_max", 48); gap = getattr(P, "gap_min", 60)
    N = len(P.c); o, h, l, c, atr, sp, slip = P.o, P.h, P.l, P.c, P.atr, P.sp, P.slip
    t = P.t; rows = []; free = 0
    for s in setups:
        i, d, E = s["i"], s["dir"], s["E"]
        if i < free or i + 1 >= N - 1: continue
        buf = max(0.4 * atr[i], 3 * sp[i], 2 * P.pip)
        sl = s["ext"] - buf if d == 1 else s["ext"] + buf
        sl_dist = abs(E - sl)
        if not (0.4 * atr[i] <= sl_dist <= 3.5 * atr[i]): continue
        tp1 = E + d * sl_dist
        if strict:
            if (s["dol"] - E) * d < 1.6 * sl_dist: continue                # draw-on-liquidity room gate
            tp2 = E + d * min(tp2_r * sl_dist, (s["dol"] - E) * d - 0.1 * atr[i])
            if (tp2 - E) * d < 1.2 * sl_dist: continue
        else:
            tp2 = E + d * tp2_r * sl_dist
        tt = P.pip
        b = None
        for k in range(i + 1, min(i + 1 + fill_win, N - 1)):
            if t[k] - t[k - 1] > gap or P.hourf[k] >= 17: break
            if (d == 1 and l[k] <= s["ext"]) or (d == -1 and h[k] >= s["ext"]): break             # sweep extreme broken first
            if (d == 1 and l[k] + sp[k] <= E - tt) or (d == -1 and h[k] >= E + tt):
                b = k; break
        if b is None: continue
        # ---- manage the position
        stop = sl; tp1_done = False; r1 = 0.0
        exit2, reason, kx = None, "TIME", min(b + max_bars, N - 1)
        if (d == 1 and l[b] <= sl) or (d == -1 and h[b] + sp[b] >= sl):                          # fill bar breaches stop = loss
            exit2, reason, kx = sl - d * slip[b], "SL", b
        else:
            for k in range(b + 1, min(b + max_bars, N - 1) + 1):
                if t[k] - t[k - 1] > gap or P.hourf[k] >= C.FLAT_HOUR:
                    exit2 = (o[k] - slip[k]) if d == 1 else (o[k] + sp[k] + slip[k]); reason, kx = "EOD", k; break
                if d == 1:
                    hit_stop = l[k] <= stop; hit_tp1 = (not tp1_done) and h[k] >= tp1 + 0.1 * sp[k]; hit_tp2 = tp1_done and h[k] >= tp2 + 0.1 * sp[k]
                    gapped = o[k] <= stop
                else:
                    hit_stop = h[k] + sp[k] >= stop; hit_tp1 = (not tp1_done) and l[k] + sp[k] <= tp1 - 0.1 * sp[k]; hit_tp2 = tp1_done and l[k] + sp[k] <= tp2 - 0.1 * sp[k]
                    gapped = o[k] + sp[k] >= stop
                if hit_stop:
                    px = o[k] if gapped else stop
                    exit2 = px - d * slip[k] if d == 1 else px + slip[k]
                    reason, kx = ("BE" if tp1_done else "SL"), k; break
                if hit_tp2: exit2, reason, kx = tp2, "TP2", k; break
                if hit_tp1: tp1_done = True; r1 = 1.0; stop = E
            if exit2 is None:
                exit2 = c[kx] if d == 1 else c[kx] + sp[kx]
        r2 = d * (exit2 - E) / sl_dist
        R = (0.5 * r1 + 0.5 * r2) if tp1_done else r2
        comm_px = P.comm / (C.contract(P.pair) * P.conv[b]) if P.conv[b] > 0 else 0
        R -= comm_px / sl_dist
        avg_exit = (0.5 * tp1 + 0.5 * exit2) if tp1_done else exit2
        rows.append(dict(pair=P.pair, strategy="SMC-Sniper", dir=d, entry_min=t[b], exit_min=t[kx], entry=E, exit=avg_exit, sl=sl, tp=tp2,
                         sl_dist=sl_dist, R=R, reason=reason, tp1_hit=tp1_done, bars=kx - b, conv=P.conv[b], buf=0.0, tpr=tp2_r, hour=int(P.f.hour.values[b])))
        free = kx + 1
    df = pd.DataFrame(rows)
    if len(df):
        df["entry_time"] = pd.to_datetime(df.entry_min * 60, unit="s", utc=True); df["exit_time"] = pd.to_datetime(df.exit_min * 60, unit="s", utc=True)
    return df


# (level, entry mode, TP2 in R). Core|OTE|2.5 is the PRIMARY (the skill's validated final config); the rest are sensitivity checks.
VARIANTS = (("Core", "OTE", 2.5), ("Core", "CE", 2.5), ("Core", "OTE", 2.0), ("Core", "OTE", 3.0), ("Strict", "OTE", 2.5))
PRIMARY = "Core|OTE|2.5"


def run_pair_smc(P, variants=VARIANTS, bias_rule="1h"):
    S = smc_prep(P.f, bias_rule); out = []; cache = {}
    for level, mode, tp2 in variants:
        key = (level, mode)
        if key not in cache: cache[key] = find_setups(P, S, mode, strict=(level == "Strict"))
        df = simulate_setups(P, cache[key], tp2_r=tp2, strict=(level == "Strict"))
        if len(df): df["variant"] = f"{level}|{mode}|{tp2}"; out.append(df)
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()
