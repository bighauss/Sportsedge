"""What each input family is worth at the plate-appearance level. PAPER / 0u, research only.

    python -m research.mlb_pa_sim.ablate --data DIR --season 2024

Every number is a paired difference in log loss x 100,000 with a whole-day bootstrap interval; coefficients come from
2022 .. season-1. Positive "cost" means the forecast gets worse without the family.
"""
from __future__ import annotations

import argparse
import json
import os

import numpy as np

from . import forecast, frame, quality
from .score import paired

RATE_FAMILIES = {"umpire": ("ump",), "catcher": ("cat",), "defence": ("defence",), "park": ("park",),
                 "platoon": ("bat_split", "pit_split"), "home": ("home",), "times_through_order": ("role",)}


def run(data, season):
    fr = frame.load(data, range(2021, season + 1))
    c = json.load(open(os.path.join(os.path.dirname(__file__), "rates_config.json")))
    kw = dict(rate_cfg=c["cfg"], league_tau=c["league_tau"])
    daily = quality.load_daily(data, range(2021, season + 1), fr.code["player"])
    pa, lp, Z = forecast.pa_walk(fr, daily, **kw)
    cls, reg = pa.cls.to_numpy(), (pa.game_type == "R").to_numpy()
    tr = reg & pa.season.between(2022, season - 1).to_numpy() & ~pa.pitcher_bats.to_numpy()
    te = reg & (pa.season == season).to_numpy()
    y, day = cls[te], pa.known.to_numpy()[te]
    diff = lambda a, b: [round(1e5 * x, 1) for x in paired((a - b).astype(float), day)]
    base = -lp[te, y]

    def loss(cols):
        B = quality.fit(lp[tr], Z[tr][:, cols], cls[tr], forecast.RIDGE)
        return -np.log(quality.apply(np.exp(lp[te]), Z[te], B, cols)[np.arange(len(y)), y])
    used = quality.USED
    full = loss(used)
    out = {"season": season, "n": int(te.sum()), "unit": "log loss x 1e5", "log_loss_results_only": float(base.mean()),
           "log_loss_full": float(full.mean()), "statcast_minus_results_only": diff(full, base), "cost_of_dropping": {},
           "adding": {}}
    for f in sorted(set(quality.FAMILY.values())):
        cols = [i for i, n in enumerate(quality.NAMES) if quality.FAMILY[n] == f]
        if f in quality.DROPPED:
            out["adding"][f] = diff(loss(sorted(used + cols)), full)
        else:
            out["cost_of_dropping"][f] = diff(loss([i for i in used if i not in cols]), full)
        print(f, flush=True)
    for name, fam in RATE_FAMILIES.items():
        _, l2, _ = forecast.pa_walk(fr, daily, drop=("slot",) + fam, features=False, **kw)
        out["cost_of_dropping"][name] = diff(-l2[te, y], base)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--season", type=int, required=True)
    a = ap.parse_args()
    print(json.dumps(run(a.data, a.season), indent=1))


if __name__ == "__main__":
    main()
