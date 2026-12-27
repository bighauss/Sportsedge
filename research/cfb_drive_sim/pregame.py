"""Point-in-time pregame inputs of the drive simulator. PAPER / 0u.

Three walk-forward ridge fits (long, short and this-season memory) of opponent-adjusted efficiency are
combined by one linear map fitted on finished seasons. Output per team-game: `s` = expected offensive
points per drive on that matchup, `spp` = expected seconds of clock per play of that offence, `pts` =
expected points. No sportsbook number is read.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .ratings import walk_forward

STATS = ("pts", "ppd", "epa", "succ", "ypp", "spp", "n")
MEMORY = {"A": dict(half_life=400, season_keep=.6, ridge=1.0), "B": dict(half_life=60, season_keep=.6, ridge=.7),
          "C": dict(half_life=120, season_keep=.05, ridge=1.0)}
SCREEN = dict(half_life=120.0, season_keep=1.0, ridge=8.0)  # research/cfb_opp_adj/screen.py, variant B
EFF = [m + k for m in MEMORY for k in STATS[:5]]
TARGETS = {"s": EFF + ["H", "Aspp", "An"], "spp": ["Aspp", "Bspp", "Cspp", "An", "H"], "pts": EFF + ["H", "Aspp", "An"]}
LAM = 200.0
# v2 adds signed talent (PREREG_ablations.md group T) to the strength and points maps
TALENT = ["Tgap", "Tfade"]
TARGETS_V2 = {"s": TARGETS["s"] + TALENT, "spp": TARGETS["spp"], "pts": TARGETS["pts"] + TALENT}


def talent_scores(recruits, seasons):
    """(team id, season) -> standardised mean grade of the four classes signed up to that season."""
    r = recruits[recruits.team_id.notna() & recruits.grade.notna()]
    out = {}
    for y in seasons:
        z = r[r.season.between(y - 3, y)].groupby("team_id").grade.agg(["mean", "size"])
        z = z[z["size"] >= 20]["mean"]
        out.update({(int(t), y): float(v) for t, v in ((z - z.mean()) / z.std()).items()})
    return out


def talent_columns(tg, scores):
    """Offence minus defence, and the same faded to zero over eight weeks. Non-FBS sides sit at -2."""
    gap = np.array([scores.get((o, y), -2.0) - scores.get((d, y), -2.0) for o, d, y in zip(tg.o, tg.d, tg.season)])
    wk = (tg.day - tg.groupby("season").day.transform("min")).to_numpy() / 7
    return pd.DataFrame({"Tgap": gap, "Tfade": gap * np.clip(1 - wk / 8, 0, 1)}, index=tg.index)


def features(tg, seasons, only=None):
    """tg: team-game rows with season and outcome columns; rows of `seasons` get walk-forward features."""
    out = {}
    for m, kw in MEMORY.items():
        p, _ = walk_forward(tg, STATS, seasons, only, **kw)
        for j, s in enumerate(STATS):
            out[m + s] = p[:, j]
    out["H"] = np.where(tg.neutral_site, 0.0, np.where(tg.home, .5, -.5))
    return pd.DataFrame(out, index=tg.index)


def fit_combiner(tg, feat, seasons, targets=TARGETS):
    y = {"s": tg.pts / 12.0, "spp": tg.spp, "pts": tg.pts}
    out = {}
    for k, cols in targets.items():
        X = feat[cols].to_numpy(float)
        ok = np.isfinite(X).all(1) & tg.season.isin(list(seasons)).to_numpy() & tg.fbs.to_numpy() & y[k].notna().to_numpy()
        mu, sd = X[ok].mean(0), X[ok].std(0) + 1e-9
        A = np.c_[(X[ok] - mu) / sd, np.ones(ok.sum())]
        R = np.eye(len(cols) + 1) * LAM
        R[-1, -1] = 0
        b = np.linalg.solve(A.T @ A + R, A.T @ y[k].to_numpy(float)[ok])
        coef = b[:-1] / sd
        out[k] = {"cols": cols, "coef": coef.tolist(), "icpt": float(b[-1] - coef @ mu), "n": int(ok.sum())}
    return out


def apply_combiner(comb, feat):
    return pd.DataFrame({k: feat[c["cols"]].to_numpy(float) @ np.array(c["coef"]) + c["icpt"] for k, c in comb.items()},
                        index=feat.index)


def screen_baseline(tg, seasons):
    """The repo's opponent-adjusted ridge on points alone (screen.py settings): expected points per row."""
    p, h = walk_forward(tg, ("pts",), seasons, **SCREEN)
    return p[:, 0] + h[:, 0] * np.where(tg.neutral_site, 0.0, np.where(tg.home, .5, -.5))
