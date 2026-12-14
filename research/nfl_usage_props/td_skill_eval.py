"""Fit and evaluate U1's optional player TD-skill term (params key `td_skill`). PAPER / 0u.

python research/nfl_usage_props/td_skill_eval.py --wh WH --freeze-utc T --report-out report.json

One walk with the committed params.json (TD skill off). For each eligible anytime-TD player-game the
engine's prior-weeks EW sums (observed vs usage-implied rush/rec TDs) scale rtd/ctd by
(obs + k) / (implied + k). k_r, k_c are picked on 2019-2024 REG log loss only, then scored on the
2025 + 2026 REG holdout, overall, by position, and with a game-clustered paired bootstrap.
"""
import argparse
import json
import math
import random
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fit_eval as F  # noqa: E402
import usage_props as U  # noqa: E402

GRID = (0.5, 1.0, 2.0, 3.0, 5.0, 8.0)


def loss(x, P, k):
    m = dict(x["m"])
    if k:
        o_r, x_r, o_c, x_c = x["f"]["td_ew"]
        m["rtd"] *= (o_r + k[0]) / (x_r + k[0])
        m["ctd"] *= (o_c + k[1]) / (x_c + k[1])
    p = min(max(U.prob_over("anytime_td", m, 0.5, P)[0], 1e-6), 1 - 1e-6)
    y = 1 if x["y"]["rtd"] + x["y"]["ctd"] >= 1 else 0
    return -(y * math.log(p) + (1 - y) * math.log(1 - p))


def mean_loss(sub, P, k):
    return sum(loss(x, P, k) for x in sub) / len(sub)


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("--wh", required=True)
    a.add_argument("--freeze-utc", required=True)
    a.add_argument("--report-out", required=True)
    x = a.parse_args(argv)
    P = json.loads((HERE / "params.json").read_text())
    P.pop("td_skill", None)
    recs = F.collect(U.load_warehouse(x.wh, x.freeze_utc, range(2019, 2027)), P)
    el = [r for r in recs if F.eligible("anytime_td", r["m"], r["pos"])]
    train = [r for r in el if r["season"] <= F.TRAIN[1]]
    hold = [r for r in el if r["season"] > F.TRAIN[1]]
    k = min(((kr, kc) for kr in GRID for kc in GRID), key=lambda kk: mean_loss(train, P, kk))
    g = defaultdict(float)
    for r in hold:
        g[r["game_id"]] += loss(r, P, None) - loss(r, P, k)
    v = list(g.values())
    random.seed(20261214)
    boot = sorted(sum(random.choice(v) for _ in v) for _ in range(2000))
    rep = {"status": U.STATUS, "freeze_utc": x.freeze_utc, "train": "2019-2024 REG", "holdout": "2025-2026 REG",
           "grid": GRID, "k_r": k[0], "k_c": k[1], "n_train": len(train), "n_holdout": len(hold),
           "train_logloss": {"base": mean_loss(train, P, None), "td_skill": mean_loss(train, P, k)},
           "holdout_logloss": {"base": mean_loss(hold, P, None), "td_skill": mean_loss(hold, P, k)},
           "by_pos": {pos: {"n": len(s), "base": mean_loss(s, P, None), "td_skill": mean_loss(s, P, k)}
                      for pos in ("QB", "RB", "WR", "TE")
                      for s in [[r for r in hold if r["pos"] == pos]] if s},
           "paired_gain_games": len(v), "paired_gain_total": sum(v),
           "paired_gain_ci95": [boot[50], boot[1949]],
           "p_gain_le_0": sum(b <= 0 for b in boot) / len(boot)}
    Path(x.report_out).write_text(json.dumps(rep, indent=1, sort_keys=True))
    print(json.dumps(rep, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
