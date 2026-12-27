"""Does pressure rate improve who gets the sacks? PAPER / 0u.

    python -m research.nfl_unified.ablate_defense --cache DIR

Weights are Poisson fits on 2020-2024; the score is the multinomial loss of the split of each 2025-26 team's
sacks among its own defenders, with and without expected snaps times pressure rate.
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from . import defense as DF
from . import summary as S


def frame(g, seasons, step):
    out = []
    for s in seasons:
        x = g[g.season == s]
        day = pd.to_datetime(x.date)
        for k, (w, y) in enumerate(x.groupby((day - day.min()).dt.days // 7)):
            if w < 1 or k % step:
                continue
            u = DF.DefUsage(g, y.date.min(), s)
            for r in y.itertuples():
                j = u.at.get(r.player_id)
                v, p = (u.v[j] if j is not None else np.zeros(8)), u.pos[r.pos]
                snap = (v[6] + 0.5 * p[4] * (0.4 if j is None else 1)) / (v[7] + 0.5)
                out.append((r.game_id, r.team, r.sacks, (v[0] + 4 * p[0]) / (v[3] + 4), snap * (v[1] + 2 * p[1]) / (v[5] + 2 * p[4])))
    t = pd.DataFrame(out, columns=["game_id", "team", "y", "history", "pressure"])
    t["total"] = t.groupby(["game_id", "team"]).y.transform("sum")
    return t[t.total > 0]


def split_loss(train, test, cols):
    x, y, w = train[cols].to_numpy(), train.y.to_numpy(), train.total.to_numpy()
    b = np.full(len(cols), 1 / len(cols))
    for _ in range(300):                                  # expectation-maximisation: additive Poisson, no negative weight
        b *= (x * (y / np.maximum(x @ b, 1e-6))[:, None]).sum(0) / (x * w[:, None]).sum(0)
    m = pd.Series(test[cols].to_numpy() @ b, index=test.index)
    return b, -test.y * np.log(m / m.groupby([test.game_id, test.team]).transform("sum"))


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--cache", required=True)
    g = pd.read_parquet(Path(a.parse_args().cache) / "defense.parquet")
    train, test = frame(g, range(2020, 2025), 4), frame(g, (2025, 2026), 1)
    (_, base), (b, new) = split_loss(train, test, ["history"]), split_loss(train, test, ["history", "pressure"])
    d = (new - base).groupby([test.game_id, test.team]).sum().reset_index(name="d")
    print(dict(weights=b.round(3).tolist(), team_games=len(d), loss_per_sack_history=float(base.sum() / test.y.sum()), loss_per_sack_with_pressure=float(new.sum() / test.y.sum()),
               per_team_game=S.diff(d, d.d)))


if __name__ == "__main__":
    main()
