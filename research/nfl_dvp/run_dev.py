"""Run DVP-R1 on the committed nflverse weekly player-stats CSV. DEV 2023-2024 only by default.
Refuses 2025+ unless --holdout-freeze-sha is given (the 2025 holdout is evaluated once, after freeze).
No prices are used: accuracy vs actuals only (RMSE/MAE/bias, paired cluster-bootstrap CIs). PAPER / 0u.
"""
import argparse, json, sys
import numpy as np
import pandas as pd
from dvp_r1 import split_predict, evaluate

NEED = ["game_id", "season", "week", "team", "opponent_team", "player_id", "position", "targets", "receptions",
        "receiving_yards", "attempts", "passing_yards"]
FAMILIES = {  # name: (positions, usage col, output col)
    "receiving_yards": (("WR", "TE", "RB"), "targets", "receiving_yards"),
    "receptions": (("WR", "TE", "RB"), "targets", "receptions"),
    "passing_yards": (("QB",), "attempts", "passing_yards"),
}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True)
    ap.add_argument("--seasons", type=int, nargs="+", default=[2023, 2024])
    ap.add_argument("--holdout-freeze-sha")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if max(a.seasons) >= 2025 and not a.holdout_freeze_sha:
        sys.exit("REFUSED: 2025+ is the untouched holdout; supply --holdout-freeze-sha after freeze")
    df = pd.read_csv(a.csv, low_memory=False)
    miss = [c for c in NEED if c not in df.columns]
    if miss:
        sys.exit("SCHEMA_MISSING_COLUMNS:" + ",".join(miss))
    df = df[df.season.isin(a.seasons) & (df.season_type == "REG" if "season_type" in df.columns else True)]
    df = df.rename(columns={"opponent_team": "defteam", "position": "pos"})
    out = {"seasons": a.seasons, "rows_in": int(len(df)), "families": {}}
    for fam, (pos, usage, y) in FAMILIES.items():
        sub = df[df.pos.isin(pos)].copy()
        if "snap_present" in sub.columns:
            sub = sub[sub.snap_present.fillna(1) > 0]
        sub = sub.dropna(subset=[usage, y])
        out["families"][fam] = {"dup_keys_dropped": int(sub.duplicated(["player_id", "season", "week"], keep=False).sum())}
        sub = sub.drop_duplicates(["player_id", "season", "week"], keep=False)
        out["families"][fam].update(evaluate(split_predict(sub, usage, y), y))
    json.dump(out, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    main()
