"""Synthetic golf seasons with known truth, for engine proofs only. NEVER evidence of real performance.

mode "holes": rounds come from this package's own hole engine (tests the estimator and the plumbing).
mode "normal": rounded normal scores with skewed noise, a data source the hole engine did not make.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from research.pga_hole_sim.engine import Cut, Event, Golfer, simulate_arrays, standard_course

LABEL = "SYNTHETIC_NOT_REAL_GOLF"


def seasons(*, n_events=90, n_players=300, field=120, cut_top=65, seed=1, mode="holes", skill_sd=1.1, week_sd=.6,
            common_sd=.8, wave_sd=.5, course_sd=.25, n_courses=30, drift_sd=.08, sd_spread=.2, strong_share=.3,
            start="2020-01-05"):
    """Returns rounds, events, results, truth (true skill per golfer and event)."""
    rng = np.random.default_rng(seed)
    ids = np.array([f"g{i:03d}" for i in range(n_players)])
    skill = rng.normal(0, skill_sd, n_players)
    sd = np.clip(rng.normal(2.8, sd_spread, n_players), 2.3, 3.4)
    cfx = rng.normal(0, course_sd, (n_players, n_courses))
    cover = rng.normal(0, 1.2, n_courses)
    rows, events, results, truth = [], [], [], []
    for e in range(n_events):
        skill = skill + rng.normal(0, drift_sd, n_players) - .5 * (drift_sd / skill_sd) ** 2 * skill
        day = pd.Timestamp(start) + pd.Timedelta(days=7 * e)
        c = e % n_courses
        strong = rng.random() < strong_share            # strong fields pull in better golfers
        pick = np.sort(rng.choice(n_players, field, replace=False, p=_soft(skill * (1.5 if strong else .3))))
        wave = np.stack([[w, 1 - w, 0, 0] for w in rng.integers(0, 2, field)])
        true = skill[pick] + cfx[pick, c]
        if mode == "holes":
            a = simulate_arrays(
                Event(f"e{e:03d}", standard_course(over_par=float(cover[c])), (Cut(2, cut_top),), common_sd=common_sd,
                      wave_sd=wave_sd, week_sd=week_sd),
                [Golfer(ids[i], float(true[j]), float(sd[i]), wave=tuple(int(x) for x in wave[j]))
                 for j, i in enumerate(pick)], 1, int(rng.integers(2 ** 31)))
            strokes, state, made = a["strokes"][:, 0], a["state"][:, 0], a["made_cut"][0].astype(bool)
        else:
            common, wv = rng.normal(0, common_sd, (4, 1)), rng.normal(0, wave_sd, (4, 2))
            noise = (rng.gamma(16, 1, (4, field)) - 16) / 4 * sd[pick]              # right-skewed, SD = sd
            x = 72 + cover[c] - true + rng.normal(0, week_sd, field) + common + noise
            strokes = np.rint(x + np.stack([wv[r][wave[:, r]] for r in range(4)])).astype(int)
            two = strokes[:2].sum(0)
            made = two <= np.sort(two)[min(cut_top, field) - 1]
            state = np.where(np.arange(4)[:, None] < 2, 2, np.where(made, 2, 0))
        for r in range(4):
            on = state[r] == 2
            rows.append(pd.DataFrame({"event_id": f"e{e:03d}", "event_end": day + pd.Timedelta(days=3),
                                      "course_id": f"c{c}", "round": r + 1, "player_id": ids[pick][on],
                                      "strokes": strokes[r][on].astype(int), "wave": wave[on, r]}))
        events.append({"event_id": f"e{e:03d}", "event_start": day, "event_end": day + pd.Timedelta(days=3),
                       "course_id": f"c{c}", "rounds": 4, "cut_after": 2, "cut_top": cut_top, "cut_within": None})
        results.append(pd.DataFrame({"event_id": f"e{e:03d}", "player_id": ids[pick],
                                     "status": np.where(made, "FINISHED", "CUT")}))
        truth.append(pd.DataFrame({"event_id": f"e{e:03d}", "player_id": ids[pick], "skill": skill[pick],
                                   "course_effect": cfx[pick, c], "round_sd": sd[pick]}))
    return (pd.concat(rows, ignore_index=True), pd.DataFrame(events), pd.concat(results, ignore_index=True),
            pd.concat(truth, ignore_index=True))


def _soft(x):
    p = np.exp(x - x.max())
    return p / p.sum()
