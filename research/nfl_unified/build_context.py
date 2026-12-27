"""Cache the context table and the walk-forward regression frame for the never-tested inputs. PAPER / 0u."""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from . import context as C
from . import volume as V

SHRINK = {"cpoe": 150.0, "pressure": 150.0, "fourth": 15.0, "tempo": 200.0, "nohuddle": 200.0}


def frame(cache, first=2019):
    """One row per team-game: realised drive residuals, the shift already used, and each candidate as of the week."""
    c = Path(cache)
    dr, pl, t = (pd.read_parquet(c / f"{k}.parquet") for k in ("drives", "plays", "context"))
    x, cell = V.drive_features(dr, pl), V.cells(dr)
    rows = []
    for s in sorted(dr.season.unique()):
        if s < first:
            continue
        base = (dr.season < s).to_numpy()
        r = V.residualise(x, cell, base)
        tg = V.team_games(dr, pl, r)
        qb = tg.set_index(["game_id", "off"]).qb
        now = tg[tg.season == s]
        for w, z in now.groupby("week"):
            date = z.date.min()
            T, K = V.Tendencies(tg, date, s), C.Context(t, qb, date, s)
            for g in z.itertuples():
                sh = T.shift(g.off, g.dfn, g.qb)
                o = dict(game_id=g.game_id, season=s, week=w, off=g.off, dfn=g.dfn, n=g.n)
                o.update({f"y_{f}": getattr(g, f) / g.n for f in V.FEATURES})
                o.update({f"s_{f}": sh[j] for j, f in enumerate(V.FEATURES)})
                for name, k in SHRINK.items():
                    for side, key in (("off", g.off), ("def", g.dfn), ("qb", g.qb)):
                        o[f"{name}_{side}"] = K.get(name, side, key, k)
                rows.append(o)
    return pd.DataFrame(rows)


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--data", required=True)
    a.add_argument("--cache", required=True)
    a.add_argument("--first", type=int, default=2018)
    a.add_argument("--last", type=int, default=2026)
    a = a.parse_args()
    C.table(a.data, a.first, a.last).to_parquet(Path(a.cache) / "context.parquet")
    f = frame(a.cache)
    fg = pd.read_parquet(Path(a.cache) / "drives.parquet")
    fg = fg.assign(fga=fg.fg_dist > 0).groupby(["game_id", "off"]).fga.sum()
    f["y_fga"] = fg.reindex(pd.MultiIndex.from_frame(f[["game_id", "off"]])).to_numpy()
    f.to_parquet(Path(a.cache) / "context_frame.parquet")
    print(f.shape, np.round(f[[c for c in f if c.startswith("cpoe") or c.startswith("press")]].std(), 4).to_dict())


if __name__ == "__main__":
    main()
