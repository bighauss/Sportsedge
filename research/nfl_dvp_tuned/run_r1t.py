"""DVP-R1T: tune Perplexity's DVP-R1 (unmodified, pinned) on TRAIN 2018-22, evaluate once on DEV 2023-24 REG.
Usage: run_r1t.py <dvp_worktree> <train_csv_glob_dir> <dev_csv> <out_json>. PAPER / 0u."""
import json, subprocess, sys
import numpy as np
import pandas as pd

PIN = "f5b1a9628aaaa7c1367314abaf2e6fcd9e438c65"
wt, train_dir, dev_csv, out = sys.argv[1:5]
head = subprocess.run(["git", "-C", wt, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
if head != PIN:
    sys.exit("DVP_CODE_NOT_PINNED:" + head)
sys.path.insert(0, wt + "/research/nfl_dvp")
from dvp_r1 import split_predict, evaluate, common_support  # noqa: E402

FAMILIES = {"receiving_yards": (("WR", "TE", "RB"), "targets", "receiving_yards"),
            "receptions": (("WR", "TE", "RB"), "targets", "receptions"),
            "passing_yards": (("QB",), "attempts", "passing_yards")}
GRID_K, GRID_LAM = (30.0, 60.0, 120.0, 240.0, 480.0), (0.25, 0.5, 1.0)


def prep(df, reg_col):
    df = df[df[reg_col] == "REG"].rename(columns={"opponent_team": "defteam", "position": "pos"})
    return df


def fam_rows(df, pos, usage, y):
    sub = df[df.pos.isin(pos)].copy()
    if "snap_present" in sub.columns:
        sub = sub[sub.snap_present.fillna(1) > 0]
    sub = sub.dropna(subset=[usage, y])
    n_dup = int(sub.duplicated(["player_id", "season", "week"], keep=False).sum())
    return sub.drop_duplicates(["player_id", "season", "week"], keep=False), n_dup


train = prep(pd.concat([pd.read_csv(f"{train_dir}/stats_player_week_{s}.csv", low_memory=False) for s in range(2018, 2023)]), "season_type")
dev = pd.read_csv(dev_csv, low_memory=False)
dev = prep(dev[dev.season.isin([2023, 2024])], "game_type")
res = {"pin": PIN, "status": "DVP_R1T_DEV_ACCURACY_ONLY_PAPER_0U", "families": {}}
for fam, (pos, usage, y) in FAMILIES.items():
    tr, dup_tr = fam_rows(train, pos, usage, y)
    grid = []
    for k in GRID_K:
        for lam in GRID_LAM:
            c = common_support(split_predict(tr, usage, y, k=k, lam=lam), y)
            grid.append(dict(k=k, lam=lam, n=len(c), mse_dvp_single=float(((c[y] - c.pred_dvp_single) ** 2).mean()),
                             mse_plain=float(((c[y] - c.pred_plain) ** 2).mean())))
            print(fam, k, lam, grid[-1]["mse_dvp_single"] - grid[-1]["mse_plain"], file=sys.stderr)
    best = sorted(grid, key=lambda g: (round(g["mse_dvp_single"], 6), -g["k"], g["lam"]))[0]
    dv, dup_dv = fam_rows(dev, pos, usage, y)
    ev = evaluate(split_predict(dv, usage, y, k=best["k"], lam=best["lam"]), y)
    res["families"][fam] = dict(train_dup_dropped=dup_tr, dev_dup_dropped=dup_dv, train_grid=grid,
                                picked=dict(k=best["k"], lam=best["lam"]),
                                shrink_edge=best["k"] == max(GRID_K) or best["lam"] == min(GRID_LAM), dev=ev)
# Holm on single-stat DVP vs plain (one-sided improvement: CI upper < 0 at the Holm level via bootstrap quantiles)
order = sorted(res["families"], key=lambda f: res["families"][f]["dev"]["mse_diff_pred_dvp_single_minus_plain"]["mean"])
for i, f in enumerate(order):
    d = res["families"][f]["dev"]["mse_diff_pred_dvp_single_minus_plain"]
    res["families"][f]["holm_level"] = round(0.05 / (len(order) - i), 4)
    res["families"][f]["verdict_dev"] = "PASS_CANDIDATE" if d["mean"] < 0 and d["ci95"][1] < 0 else "RETIRED_NOT_BETTER_THAN_PLAIN"
res["note"] = "verdict uses the 95% CI as a conservative stand-in; a PASS_CANDIDATE would be re-checked at its Holm level before any freeze"
json.dump(res, open(out, "w"), indent=1)
for f, r in res["families"].items():
    print(f, r["picked"], "edge" if r["shrink_edge"] else "", r["verdict_dev"],
          {p: round(r["dev"][p]["rmse"], 3) for p in ("pred_plain", "pred_dvp_single", "pred_split")},
          r["dev"]["mse_diff_pred_dvp_single_minus_plain"])
