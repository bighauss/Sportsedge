#!/usr/bin/env python3
"""N2-NGS challenger — deterministic re-run of fit_ngs.py's FEATURE STAGE ONLY,
to persist the artifacts the original fit computed in-memory and discarded:
  (1) the three position-means tables (per target stat, per position x feature),
  (2) the per-player shrunk feature aggregates (design vectors) for TRAIN rows,
  (3) full-precision betas, re-solved by the exact no-intercept OLS of PREREG.md.

The code path below replicates fit_ngs.py verbatim in logic (same inputs, same
order of operations, same SHRINK_K); fit_ngs.py itself is NOT imported or executed
and stays read-only. After computing, the script VERIFIES the reproduction anchors
against fit_result.json (per-stat n, n_qualified, betas at 5dp, f_mean / f_p10 /
f_p90, RMSE and mean-residual before/after, total TRAIN rows 214,456). Any anchor
mismatch is reported exactly in refit_verification.json and the script exits 2 —
nothing is adjusted to force a match.

Outputs (new files, alongside):
  ngs_position_means_train.json      — the three position-means tables
  ngs_train_shrunk_features.parquet  — per-row shrunk aggregates + design vectors
  ngs_refit_artifacts.json           — full-precision betas + diagnostics
  refit_verification.json            — anchor-by-anchor verification results
PAPER / 0u. Construction only — NOT validation (PREREG amendment A1).
"""
import bisect
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import my_chain as C  # noqa: E402

TRAIN = range(2018, 2025)
SHRINK_K = 4  # fixed in PREREG — identical to fit_ngs.py

# ================================================================ inputs (as fit_ngs.py)
print("loading stats + chain inputs…", flush=True)
rows = C.load_stats()
H = C.History(rows)
U = C.Usage(rows)
inj, _ = C.load_injuries(list(TRAIN), C.DATA / "games.csv")
c1 = json.loads((C.DATA / "n1_params_fit_2018_2024.json").read_text())["coef"]
c2 = json.loads((C.DATA / "n2_params_fit_2025.json").read_text())["coef"]
depth = {y: C.DepthOld(C.DATA / f"depth_{y}.parquet") for y in TRAIN}

# ================================================================ NGS STD features (verbatim logic)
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

# ================================================================ TRAIN player-games (verbatim logic)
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
print(f"TRAIN player-game/stat rows: {len(games)}", flush=True)

# ================================================================ shrinkage to position means (verbatim logic) + persist tables
STAT_COLS = (("receptions", REC_FEATS), ("receiving_yards", REC_FEATS), ("rushing_yards", RUSH_FEATS))
position_means = {}
for stat, cols in STAT_COLS:
    sub = [r for r in games if r["stat"] == stat]
    pos_mean = {}
    by_pos = defaultdict(list)
    for r in sub:
        if r["feats"] is not None:
            by_pos[r["pos"]].append(r["feats"])
    for pos, fs in by_pos.items():
        pos_mean[pos] = {c: float(np.mean([f[c] for f in fs])) for c in cols}
    position_means[stat] = pos_mean
    for r in sub:
        if r["feats"] is None:
            r["x"] = [0.0] * len(cols) + [0.0]
        else:
            w = r["nq"] / (r["nq"] + SHRINK_K)
            pm = pos_mean[r["pos"]]
            r["x"] = [w * r["feats"][c] + (1 - w) * pm[c] for c in cols] + [1.0]

(HERE / "ngs_position_means_train.json").write_text(
    json.dumps(position_means, indent=1, sort_keys=True) + "\n")
print("wrote ngs_position_means_train.json", flush=True)

# ================================================================ persist per-row shrunk aggregates
agg_rows = []
for r in games:
    cols = REC_FEATS if r["stat"] in ("receptions", "receiving_yards") else RUSH_FEATS
    d = dict(season=r["season"], week=r["week"], pid=r["pid"], pos=r["pos"], stat=r["stat"],
             proj_n2=r["proj"], actual=r["actual"], qualified=r["feats"] is not None, nq=r["nq"])
    for c in REC_FEATS + RUSH_FEATS:
        d[f"raw_{c}"] = (r["feats"].get(c) if r["feats"] is not None else np.nan) \
            if c in cols else np.nan
        d[f"x_{c}"] = r["x"][cols.index(c)] if c in cols else np.nan
    d["x_QUALIFIED_FLAG"] = r["x"][-1]
    agg_rows.append(d)
agg = pd.DataFrame(agg_rows)
agg.to_parquet(HERE / "ngs_train_shrunk_features.parquet", index=False)
print(f"wrote ngs_train_shrunk_features.parquet ({len(agg)} rows)", flush=True)

# ================================================================ OLS per stat (verbatim logic) at full precision
artifact = json.loads((HERE / "fit_result.json").read_text())
refit = {"status": "CONSTRUCTION_ONLY_NOT_VALIDATION", "train_seasons": list(TRAIN),
         "shrink_k": SHRINK_K,
         "note": "Deterministic re-run of fit_ngs.py feature stage + OLS (refit_feature_stage.py). "
                 "Full-precision betas; fit_ngs.py and fit_result.json untouched."}
for stat, cols in STAT_COLS:
    sub = [r for r in games if r["stat"] == stat]
    X = np.array([r["proj"] * np.array(r["x"]) for r in sub])
    y = np.array([r["actual"] - r["proj"] for r in sub])
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    f = np.clip(1 + X @ beta / np.array([r["proj"] for r in sub]), 0.2, None)
    resid0 = y
    resid1 = np.array([r["actual"] for r in sub]) - np.array([r["proj"] for r in sub]) * f
    names = cols + ["QUALIFIED_FLAG"]
    refit[stat] = dict(
        n=len(sub), n_qualified=int(sum(1 for r in sub if r["feats"] is not None)),
        features=names,
        beta={c: float(b) for c, b in zip(names, beta)},
        mean_resid_before=float(resid0.mean()), mean_resid_after=float(resid1.mean()),
        rmse_before=float(np.sqrt((resid0 ** 2).mean())),
        rmse_after=float(np.sqrt((resid1 ** 2).mean())),
        f_mean=float(f.mean()), f_p10=float(np.percentile(f, 10)),
        f_p90=float(np.percentile(f, 90)))
    print(stat, "n=", refit[stat]["n"], "nq=", refit[stat]["n_qualified"],
          "f_mean=", refit[stat]["f_mean"], flush=True)
(HERE / "ngs_refit_artifacts.json").write_text(json.dumps(refit, indent=1) + "\n")
print("wrote ngs_refit_artifacts.json", flush=True)

# ================================================================ VERIFY anchors vs fit_result.json
checks = []
def check(name, got, want, ok):
    checks.append(dict(anchor=name, refit=got, artifact=want, ok=bool(ok)))

total_n = sum(refit[s]["n"] for s, _ in STAT_COLS)
check("total_train_rows", total_n, 214456, total_n == 214456)
pooled_f_mean = float(np.average([refit[s]["f_mean"] for s, _ in STAT_COLS],
                                 weights=[refit[s]["n"] for s, _ in STAT_COLS]))
check("pooled_f_mean_vs_1.005", pooled_f_mean, 1.005, abs(pooled_f_mean - 1.005) < 5e-4)
for stat, cols in STAT_COLS:
    a, r = artifact[stat], refit[stat]
    check(f"{stat}.n", r["n"], a["n"], r["n"] == a["n"])
    check(f"{stat}.n_qualified", r["n_qualified"], a["n_qualified"],
          r["n_qualified"] == a["n_qualified"])
    for c in cols + ["QUALIFIED_FLAG"]:
        rb, ab = r["beta"][c], a["beta"][c]
        check(f"{stat}.beta[{c}]_5dp", round(rb, 5), ab, round(rb, 5) == ab)
        check(f"{stat}.beta[{c}]_within_rounding", abs(rb - ab), "<=5e-6",
              abs(rb - ab) <= 5e-6 + 1e-12)
    check(f"{stat}.f_mean_4dp", round(r["f_mean"], 4), a["f_mean"],
          round(r["f_mean"], 4) == a["f_mean"])
    check(f"{stat}.f_p10_3dp", round(r["f_p10"], 3), a["f_p10"],
          round(r["f_p10"], 3) == a["f_p10"])
    check(f"{stat}.f_p90_3dp", round(r["f_p90"], 3), a["f_p90"],
          round(r["f_p90"], 3) == a["f_p90"])
    check(f"{stat}.rmse_before_3dp", round(r["rmse_before"], 3), a["rmse_before"],
          round(r["rmse_before"], 3) == a["rmse_before"])
    check(f"{stat}.rmse_after_3dp", round(r["rmse_after"], 3), a["rmse_after"],
          round(r["rmse_after"], 3) == a["rmse_after"])
    check(f"{stat}.mean_resid_before_4dp", round(r["mean_resid_before"], 4),
          a["mean_resid_before"], round(r["mean_resid_before"], 4) == a["mean_resid_before"])
    check(f"{stat}.mean_resid_after_4dp", round(r["mean_resid_after"], 4),
          a["mean_resid_after"], round(r["mean_resid_after"], 4) == a["mean_resid_after"])

failed = [c for c in checks if not c["ok"]]
verdict = dict(all_anchors_pass=not failed, n_checks=len(checks),
               n_failed=len(failed), failed=[c["anchor"] for c in failed],
               checks=checks)
(HERE / "refit_verification.json").write_text(json.dumps(verdict, indent=1) + "\n")
print(f"anchors: {len(checks) - len(failed)}/{len(checks)} pass; "
      f"failed: {[c['anchor'] for c in failed]}", flush=True)
if failed:
    print("ANCHOR MISMATCH — reproduction FAILED; see refit_verification.json", flush=True)
    sys.exit(2)
print("ALL ANCHORS REPRODUCED", flush=True)
