#!/usr/bin/env python3
"""N2-NGS challenger — TRAIN fit (construction only, PREREG.md + amendment A1).
f_NGS fit by OLS (no intercept) of (actual - N2 projection) on N2 projection x features,
TRAIN seasons 2018-2024, markets Receptions / Receiving Yards / Rushing Yards.
N2 projections come from my validated re-implementation of the frozen chain
(validation: 200/200 enrolled rows reproduced exactly). DEV does NOT run (AUDIT.md).
PAPER / 0u. In-TRAIN numbers below are construction diagnostics, NOT validation.
"""
import json, sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import my_chain as C  # noqa: E402

TRAIN = range(2018, 2025)
SHRINK_K = 4  # fixed in PREREG

print("loading stats + chain inputs…", flush=True)
rows = C.load_stats()
H = C.History(rows)
U = C.Usage(rows)
inj, _ = C.load_injuries(list(TRAIN), C.DATA / "games.csv")
c1 = json.loads((C.DATA / "n1_params_fit_2018_2024.json").read_text())["coef"]
c2 = json.loads((C.DATA / "n2_params_fit_2025.json").read_text())["coef"]
depth = {y: C.DepthOld(C.DATA / f"depth_{y}.parquet") for y in TRAIN}

# ---------------------------------------------------------------- NGS STD features
class StdFeatures:
    """Season-to-date NGS features for ANY game week: weighted means over the player's
    weekly rows with week < game week (carried forward across weeks with no qualifying
    row), plus the qualified-week count. Weekly rows only, REG only."""

    def __init__(self, parquet, weight_col, feat_cols):
        df = pd.read_parquet(parquet)
        df = df[(df["week"] > 0) & (df["season_type"] == "REG")]
        self.feat_cols = feat_cols
        self.store = {}
        for (pid, season), g in df.groupby(["player_gsis_id", "season"]):
            g = g.sort_values("week")
            weeks = g["week"].to_numpy(dtype=float)
            w = g[weight_col].fillna(0).to_numpy(dtype=float)
            cum = {"w": np.concatenate([[0.0], np.cumsum(w)])}
            for c in feat_cols:
                v = g[c].fillna(0).to_numpy(dtype=float)
                cum[c] = np.concatenate([[0.0], np.cumsum(w * v)])
            self.store[(pid, int(season))] = (weeks, cum)

    def at(self, pid, season, week):
        import bisect
        e = self.store.get((pid, int(season)))
        if e is None:
            return None, 0
        weeks, cum = e
        i = bisect.bisect_left(weeks, week)   # rows with week < game week
        if i == 0 or cum["w"][i] <= 0:
            return None, 0
        return {c: float(cum[c][i] / cum["w"][i]) for c in self.feat_cols}, i

REC_FEATS = ["avg_separation", "avg_yac_above_expectation", "avg_intended_air_yards", "catch_percentage"]
RUSH_FEATS = ["rush_yards_over_expected_per_att", "percent_attempts_gte_eight_defenders"]
print("building NGS season-to-date features…", flush=True)
ngs_rec = StdFeatures(HERE / "ngs_receiving.parquet", "targets", REC_FEATS)
ngs_rush = StdFeatures(HERE / "ngs_rushing.parquet", "rush_attempts", RUSH_FEATS)

# ---------------------------------------------------------------- TRAIN player-games
print("projecting TRAIN player-games with the frozen chain…", flush=True)
games = []   # dicts: season, week, pid, pos, stat -> (proj_n2, actual, feats_raw, nq)
pm_cache = {}
for g in rows:
    if g["season"] not in TRAIN or g["week"] > 18:
        continue
    if g["position"] == "QB":
        continue
    wk = C.key_of(g["season"], g["week"])
    if wk not in pm_cache:
        pm_cache[wk] = H.pos_means(wk)
    p = H.project(g["player_id"], g["position"], wk, pm_cache[wk], min_pct=0.0)
    if p["n_games"] < 3:
        continue
    rank, have = depth[g["season"]].at_week(g["player_id"], g["week"])
    mult2_base = C.role(rank)
    rec = dict(season=g["season"], week=g["week"], pid=g["player_id"], pos=g["position"])
    for stat in ("receptions", "receiving_yards", "rushing_yards"):
        mult1 = C.m1(c1[stat], C.inj_features(inj, U, g["season"], g["week"], g["team"], g["player_id"], stat))
        mult2 = C.m2(c2[stat], mult2_base)
        proj = p[stat] * mult1 * mult2
        if proj <= 0:
            continue
        src = ngs_rec if stat in ("receptions", "receiving_yards") else ngs_rush
        feats, nq = src.at(g["player_id"], g["season"], g["week"])
        games.append(dict(rec, stat=stat, proj=proj, actual=g[stat], feats=feats, nq=nq))
print(f"TRAIN player-game/stat rows: {len(games)}")

# ---------------------------------------------------------------- shrinkage to position means
for stat, cols in (("receptions", REC_FEATS), ("receiving_yards", REC_FEATS), ("rushing_yards", RUSH_FEATS)):
    sub = [r for r in games if r["stat"] == stat]
    pos_mean = {}
    by_pos = defaultdict(list)
    for r in sub:
        if r["feats"] is not None:
            by_pos[r["pos"]].append(r["feats"])
    for pos, fs in by_pos.items():
        pos_mean[pos] = {c: float(np.mean([f[c] for f in fs])) for c in cols}
    for r in sub:
        if r["feats"] is None:
            r["x"] = [0.0] * len(cols) + [0.0]
        else:
            w = r["nq"] / (r["nq"] + SHRINK_K)
            pm = pos_mean[r["pos"]]
            r["x"] = [w * r["feats"][c] + (1 - w) * pm[c] for c in cols] + [1.0]

# ---------------------------------------------------------------- OLS per stat
result = {"status": "CONSTRUCTION_ONLY_NOT_VALIDATION", "train_seasons": list(TRAIN), "shrink_k": SHRINK_K,
          "note": "DEV 2025 suspended per PREREG amendment A1 (AUDIT.md). Numbers below are in-TRAIN diagnostics."}
for stat, cols in (("receptions", REC_FEATS), ("receiving_yards", REC_FEATS), ("rushing_yards", RUSH_FEATS)):
    sub = [r for r in games if r["stat"] == stat]
    X = np.array([r["proj"] * np.array(r["x"]) for r in sub])
    y = np.array([r["actual"] - r["proj"] for r in sub])
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    f = np.clip(1 + X @ beta / np.array([r["proj"] for r in sub]), 0.2, None)
    resid0 = y
    resid1 = np.array([r["actual"] for r in sub]) - np.array([r["proj"] for r in sub]) * f
    result[stat] = dict(
        n=len(sub), n_qualified=int(sum(1 for r in sub if r["feats"] is not None)),
        features=cols + ["QUALIFIED_FLAG"],
        beta={c: round(float(b), 5) for c, b in zip(cols + ["QUALIFIED_FLAG"], beta)},
        mean_resid_before=round(float(resid0.mean()), 4), mean_resid_after=round(float(resid1.mean()), 4),
        rmse_before=round(float(np.sqrt((resid0 ** 2).mean())), 3),
        rmse_after=round(float(np.sqrt((resid1 ** 2).mean())), 3),
        f_mean=round(float(f.mean()), 4), f_p10=round(float(np.percentile(f, 10)), 3),
        f_p90=round(float(np.percentile(f, 90)), 3))
    print(stat, result[stat])
(HERE / "fit_result.json").write_text(json.dumps(result, indent=1) + "\n")
print("wrote fit_result.json")
