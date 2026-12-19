"""Do R2's wind/cold terms help? Walk-forward R2 with vs without use_weather, scored on
full-game total MAE. Uses nflverse games.csv OBSERVED game weather, i.e. the most favourable
case for the terms (a forecast can only be worse). Research only; no card, no fit to audited games.

python research/nfl_weather_terms/backtest.py games.csv [start_season end_season]
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "models" / "nfl" / "game_model_r2"))
import nfl_game_model as G  # noqa: E402

R2 = {"use_qb": True, "use_rest": True, "use_weather": True, "half_life_days": 120, "ridge": 8}
SUBSETS = {"wind>=15": lambda g: g["wind"] >= 15,
           "temp<=32": lambda g: g["temp"] <= 32,
           "wind>10|temp<40": lambda g: g["wind"] > 10 or g["temp"] < 40}


def weather_known(g):
    return not g["indoor"] and g["wind"] is not None and g["temp"] is not None


def paired_diffs(games, start, end):
    runs = {}
    for uw in (True, False):
        runs[uw] = {g["game_id"]: (g, p) for g, p in G.walk_forward([dict(x) for x in games], dict(R2, use_weather=uw), start, end)}
    out = []
    for k in sorted(set(runs[True]) & set(runs[False])):
        g, pw = runs[True][k]
        pn = runs[False][k][1]
        tot = g["home_score"] + g["away_score"]
        out.append((g, abs(pw["total"] - tot) - abs(pn["total"] - tot), pw["total"] - pn["total"]))
    return out


def main(path, start=2019, end=2026):
    rows = paired_diffs(G.qb_change_flags(G.load(path)), int(start), int(end))
    rng = np.random.default_rng(20261213)
    print(f"all games n={len(rows)} mean MAE diff (weather - no weather) = {np.mean([d for _, d, _ in rows]):+.3f}")
    for name, f in SUBSETS.items():
        sub = [(d, s) for g, d, s in rows if weather_known(g) and f(g)]
        d = np.array([x for x, _ in sub])
        bs = [rng.choice(d, len(d)).mean() for _ in range(2000)]
        print(f"{name:16s} n={len(d):4d} MAE diff={d.mean():+.3f} 95% CI [{np.percentile(bs, 2.5):+.3f}, "
              f"{np.percentile(bs, 97.5):+.3f}] mean total shift={np.mean([s for _, s in sub]):+.2f}")


if __name__ == "__main__":
    main(*sys.argv[1:])
