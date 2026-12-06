"""DVP-R1: opponent-adjusted defense-vs-position multiplier. PAPER / 0u. Research only; no locked model touched.
Residual of a player's stat vs his OWN prior-only baseline (recency-weighted mean of earlier games), aggregated by
(defteam, pos) using ONLY games strictly earlier than the target (season, week), shrunk toward 0 with k pseudo-games,
scaled by lam, clipped to [lo, hi]. split_predict applies DVP separately to usage (targets/carries/attempts) and
efficiency (yards per opportunity) so matchup and role effects are not conflated.
"""
import numpy as np
import pandas as pd


def baseline(df, stat, half_life=4.0, min_games=3):
    d = df.sort_values(["player_id", "season", "week"]).reset_index(drop=True)
    v = d[stat].to_numpy(dtype=float)
    out = np.full(len(d), np.nan)
    for idx in d.groupby("player_id").indices.values():
        for j in range(min_games, len(idx)):
            w = 0.5 ** ((j - 1 - np.arange(j)) / half_life)
            out[idx[j]] = float(np.dot(w, v[idx[:j]]) / w.sum())
    d["base_" + stat] = out
    return d


def dvp_table(d, stat, season, week, k=60.0, lam=0.5, lo=0.75, hi=1.25):
    b = d["base_" + stat]
    prior = d[((d.season < season) | ((d.season == season) & (d.week < week))) & b.notna() & (b > 0)]
    rr = (prior[stat] - prior["base_" + stat]) / prior["base_" + stat]
    g = rr.groupby([prior.defteam, prior.pos]).agg(["sum", "count"])
    return (1 + lam * g["sum"] / (g["count"] + k)).clip(lo, hi).rename("mult")


def apply_dvp(d, stat, k=60.0, lam=0.5):
    parts = []
    for (s, w), grp in d.groupby(["season", "week"]):
        m = dvp_table(d, stat, s, w, k=k, lam=lam)
        x = grp.join(m, on=["defteam", "pos"])
        x["mult_" + stat] = x["mult"].fillna(1.0)
        parts.append(x.drop(columns="mult"))
    out = pd.concat(parts)
    out["pred_" + stat] = out["base_" + stat] * out["mult_" + stat]
    return out


def split_predict(df, usage, yds, k=60.0, lam=0.5):
    """pred_yds = (usage baseline x usage DVP) x (yards-per-opportunity baseline x efficiency DVP)."""
    d = df.copy()
    d["eff"] = np.where(d[usage] > 0, d[yds] / d[usage].where(d[usage] > 0), np.nan)
    d = baseline(baseline(baseline(d, usage), yds), "eff")
    d = apply_dvp(d, usage, k, lam)
    d = apply_dvp(d, "eff", k, lam)
    d["pred_split"] = d["pred_" + usage] * d["pred_eff"]
    d["pred_plain"] = d["base_" + yds]
    d["pred_dvp_yds"] = apply_dvp(d, yds, k, lam)["pred_" + yds]
    return d
