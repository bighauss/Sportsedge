"""Run PREREG_ablations.md. python3 -m research.cfb_drive_sim.ablate_inputs DATA RECRUITS OUT. PAPER / 0u."""
from __future__ import annotations

import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd

from sportsedge.sim.evaluate import score_numeric

from . import build as B, pregame
from .ratings import walk_forward

LINE = ("sackr", "epa_rush", "epa_pass")
LAM = pregame.LAM


def map_errors(tg, X, train, test):
    ok = np.isfinite(X).all(1) & tg.fbs.to_numpy()
    tr, te = ok & tg.season.isin(train).to_numpy(), ok & tg.season.isin(test).to_numpy()
    mu, sd = X[tr].mean(0), X[tr].std(0) + 1e-9
    A = np.c_[(X - mu) / sd, np.ones(len(X))]
    R = np.eye(A.shape[1]) * LAM
    R[-1, -1] = 0
    b = np.linalg.solve(A[tr].T @ A[tr] + R, A[tr].T @ tg.pts.to_numpy(float)[tr])
    w = tg[te].assign(p=A[te] @ b).pivot(index="game_id", columns="home", values=["p", "pts"]).dropna()
    return (w["p"][True] - w["p"][False]), (w["pts"][True] - w["pts"][False])


def compare(tg, base, more, folds, block):
    rows = []
    for train, test in folds:
        p0, y = map_errors(tg, base, train, test)
        p1, _ = map_errors(tg, np.c_[base, more], train, test)
        j = pd.DataFrame({"p0": p0, "p1": p1, "y": y}).dropna()
        rows += [dict(pred=r.p1, dk=r.p0, actual=r.y, block=block[i]) for i, r in j.iterrows()]
    s = score_numeric(rows, block="block")
    return {"n": s["n"], "mae_with": s["mae"], "mae_without": s["vs_dk"]["mae_dk"], "diff": s["vs_dk"]["diff"]}


def main(root, recruits, out):
    g, d, tg = B.tables(root, 2026)
    f = pregame.features(tg, range(B.FIRST, 2027))
    base = f[pregame.TARGETS["pts"]].to_numpy(float)
    line = np.concatenate([walk_forward(tg, LINE, range(B.FIRST, 2027), **pregame.MEMORY[m])[0] for m in "AC"], 1)
    tal = pregame.talent_scores(B.recruits(recruits), range(B.FIRST, 2027))
    groups = {"L": line, "T": pregame.talent_columns(tg, tal).to_numpy()}
    block = dict(zip(g.game_id, g.season.astype(str) + "-" + g.season_type + "-" + g.week.astype(str)))
    folds = [(list(range(B.FIRST, y)), [y]) for y in range(2021, 2025)]
    rep = {"selection_2021_2024": {k: compare(tg, base, v, folds, block) for k, v in groups.items()}}
    keep = [k for k, v in rep["selection_2021_2024"].items() if v["diff"]["ci95"][1] < 0]
    rep["kept_for_confirmation"] = keep
    rep["confirmation_2025_2026"] = {k: compare(tg, base, groups[k], [(list(range(B.FIRST, 2025)), [2025, 2026])], block) for k in keep}
    Path(out, "ablation_report.json").write_text(json.dumps(rep, indent=1, default=float))
    print(json.dumps(rep, default=float))


if __name__ == "__main__":
    main(*sys.argv[1:4])
