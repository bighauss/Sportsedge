"""Do CPOE, pressure, fourth-down or tempo rates add to what the drive tendencies already know? PAPER / 0u.

    python -m research.nfl_unified.ablate_inputs --cache DIR --test 2022,2023,2024

For each target (a team's per-drive residual in one game) a ridge on the shift already in use is compared
with the same ridge plus each candidate group, fitted on earlier seasons only. Negative change = the group
helps. p-values are two-sided normal on the game-paired squared-error difference, Holm-adjusted.
"""
import argparse
import math
from pathlib import Path

import numpy as np
import pandas as pd

from sportsedge.sim.evaluate import holm

GROUPS = {"cpoe": ["cpoe_qb", "cpoe_def"], "pressure": ["pressure_off", "pressure_def", "pressure_qb"], "fourth": ["fourth_off"],
          "tempo": ["tempo_off", "tempo_def", "nohuddle_off"]}
TARGETS = ("dropbacks", "runs", "pass_yds_eff", "sack_eff", "comp_eff", "pace", "fga")


def _fit_predict(a, b, cols, y, ridge=5.0):
    x = lambda d: np.column_stack([np.ones(len(d)), d[cols]])  # noqa: E731
    m, s = x(a).mean(0), x(a).std(0) + 1e-9
    m[0], s[0] = 0, 1
    w = a.n.to_numpy()[:, None] ** 0.5
    A = (x(a) - m) / s * w
    c = np.linalg.solve(A.T @ A + np.diag([0] + [ridge] * (A.shape[1] - 1)), A.T @ (a[y].to_numpy() * w[:, 0]))
    return (x(b) - m) / s @ c


def run(f, test):
    f, rows = f.dropna(), []
    for t in TARGETS:
        y = "y_" + t
        base = ["s_" + t] if t != "fga" else ["s_dropbacks", "s_pace"]
        err = {}
        for name, cols in [("", []), *GROUPS.items()]:
            err[name] = pd.concat([((_fit_predict(f[f.season < s], f[f.season == s], base + cols, y) - f[f.season == s][y]) ** 2) for s in test])
        gid = f.loc[err[""].index, "game_id"]
        for name in GROUPS:
            d = (err[name] - err[""]).groupby(gid).sum()
            z = d.mean() / (d.std() / math.sqrt(len(d)))
            rows.append(dict(target=t, group=name, n=len(gid), games=len(d), mse=err[""].mean(), change_pct=100 * (err[name].sum() / err[""].sum() - 1), z=z,
                             p=math.erfc(abs(z) / math.sqrt(2))))
    r = pd.DataFrame(rows)
    r["p_holm"] = holm(list(r.p))
    r["keep"] = (r.change_pct < 0) & (r.p_holm < .05)
    return r


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--cache", required=True)
    a.add_argument("--test", required=True)
    a = a.parse_args()
    print(run(pd.read_parquet(Path(a.cache) / "context_frame.parquet"), [int(x) for x in a.test.split(",")]).round(3).to_string())
