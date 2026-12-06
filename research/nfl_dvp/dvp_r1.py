"""DVP-R1 (rev A1): opponent-adjusted defense-vs-position challenger. PAPER / 0u. Research only; no locked model touched.

A1 fixes (reproduced by ChatGPT on a20768a5): (1) NaN/zero-opportunity rows no longer poison baselines: every baseline
averages only prior FINITE (and, for efficiency, positive-opportunity) observations; (2) duplicate (player_id, season, week)
keys raise ValueError and baselines use ONLY rows with strictly earlier (season, week), independent of sort order.

Pseudo-game weights: obs j games back (1 = most recent valid) gets weight 0.5 ** ((j - 1) / half_life); shrinkage of the
defense residual uses k pseudo-games: mult = 1 + lam * sum(rr) / (n + k), clipped to [lo, hi].
Usage (targets/carries/attempts) is fit on prior ACTIVE games (zero allowed); efficiency (output per opportunity) only on
prior positive-opportunity games. Evaluation uses common support: rows where every compared predictor is finite.
"""
import numpy as np
import pandas as pd

KEY = ["player_id", "season", "week"]


def check_keys(df):
    dup = df.duplicated(KEY, keep=False)
    if dup.any():
        raise ValueError("DUPLICATE_PLAYER_SEASON_WEEK_KEYS:%d" % int(dup.sum()))


def baseline(df, stat, half_life=4.0, min_games=3, valid=None):
    """base_<stat>, n_<stat>: recency-weighted mean of prior finite (and valid) observations only."""
    check_keys(df)
    d = df.sort_values(KEY).reset_index(drop=True)
    v = d[stat].to_numpy(dtype=float)
    ok = np.isfinite(v) if valid is None else (np.isfinite(v) & valid(d).to_numpy())
    t = (d.season * 100 + d.week).to_numpy()
    base = np.full(len(d), np.nan)
    cnt = np.zeros(len(d), dtype=int)
    for idx in d.groupby("player_id").indices.values():
        for a, i in enumerate(idx):
            prior = [j for j in idx[:a] if t[j] < t[i] and ok[j]]
            cnt[i] = len(prior)
            if len(prior) >= min_games:
                w = 0.5 ** (np.arange(len(prior))[::-1] / half_life)
                base[i] = float(np.dot(w, v[prior]) / w.sum())
    d["base_" + stat] = base
    d["n_" + stat] = cnt
    return d


def dvp_table(d, stat, season, week, k=60.0, lam=0.5, lo=0.75, hi=1.25, min_base=0.5):
    b = d["base_" + stat]
    m = ((d.season < season) | ((d.season == season) & (d.week < week))) & b.notna() & (b >= min_base) & np.isfinite(d[stat])
    p = d[m]
    rr = (p[stat] - p["base_" + stat]) / p["base_" + stat]
    g = rr.groupby([p.defteam, p.pos]).agg(["sum", "count"])
    return (1 + lam * g["sum"] / (g["count"] + k)).clip(lo, hi).rename("mult")


def apply_dvp(d, stat, k=60.0, lam=0.5):
    parts = []
    for (s, w), grp in d.groupby(["season", "week"]):
        x = grp.join(dvp_table(d, stat, s, w, k=k, lam=lam), on=["defteam", "pos"])
        x["mult_" + stat] = x["mult"].fillna(1.0)
        parts.append(x.drop(columns="mult"))
    out = pd.concat(parts)
    out["pred_" + stat] = out["base_" + stat] * out["mult_" + stat]
    return out


def split_predict(df, usage, out, k=60.0, lam=0.5):
    """Columns: pred_plain, pred_usage_only (usage base x eff base, no DVP), pred_dvp_single, pred_split."""
    d = df.copy()
    d["eff"] = np.where(d[usage] > 0, d[out] / d[usage].where(d[usage] > 0), np.nan)
    d = baseline(d, usage)
    d = baseline(d, out)
    d = baseline(d, "eff", valid=lambda x: x[usage] > 0)
    d = apply_dvp(d, usage, k, lam)
    d = apply_dvp(d, "eff", k, lam)
    d = apply_dvp(d, out, k, lam)
    d["pred_plain"] = d["base_" + out]
    d["pred_usage_only"] = d["base_" + usage] * d["base_eff"]
    d["pred_dvp_single"] = d["pred_" + out]
    d["pred_split"] = d["pred_" + usage] * d["pred_eff"]
    return d


PREDS = ["pred_plain", "pred_usage_only", "pred_dvp_single", "pred_split"]


def common_support(d, out):
    return d[np.isfinite(d[out]) & np.isfinite(d[PREDS]).all(axis=1)]


def paired_boot(e_a, e_b, clusters, reps=2000, seed=20261206):
    """Mean(e_a - e_b) squared-error difference with cluster bootstrap CI; negative favours A."""
    diff = pd.Series(np.asarray(e_a) ** 2 - np.asarray(e_b) ** 2).groupby(np.asarray(clusters)).agg(["sum", "count"])
    r = np.random.default_rng(seed)
    s, c = diff["sum"].to_numpy(), diff["count"].to_numpy()
    idx = r.integers(0, len(s), (reps, len(s)))
    stats = s[idx].sum(1) / c[idx].sum(1)
    return float(s.sum() / c.sum()), [float(np.percentile(stats, 2.5)), float(np.percentile(stats, 97.5))], int(len(s))


def evaluate(d, out, reps=2000):
    c = common_support(d, out)
    res = {"n_rows": int(len(c)), "n_game_weeks": int(c.groupby(["season", "week"]).ngroups)}
    cl = (c.season * 100 + c.week).to_numpy()
    for p in PREDS:
        e = c[out] - c[p]
        res[p] = {"rmse": float(np.sqrt((e ** 2).mean())), "mae": float(e.abs().mean()), "bias": float(-e.mean())}
    for p in PREDS[1:]:
        m, ci, ng = paired_boot(c[out] - c[p], c[out] - c["pred_plain"], cl, reps)
        res["mse_diff_%s_minus_plain" % p] = {"mean": m, "ci95": ci, "clusters": ng}
    m, ci, ng = paired_boot(c[out] - c["pred_split"], c[out] - c["pred_dvp_single"], cl, reps)
    res["mse_diff_split_minus_dvp_single"] = {"mean": m, "ci95": ci, "clusters": ng}
    m, ci, ng = paired_boot(c[out] - c["pred_split"], c[out] - c["pred_usage_only"], cl, reps)
    res["mse_diff_split_minus_usage_only"] = {"mean": m, "ci95": ci, "clusters": ng}
    return res
