import os, sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import r2 as R  # noqa: E402


def _league(seed=1):
    """Two conferences 20 points per 100 apart, few cross games, stronger side always at home in them."""
    rng = np.random.default_rng(seed); conf = {t: "A" if t < 8 else "B" for t in range(16)}; games = []
    def add(h, a, day):
        gap = (10 if conf[h] == "A" else -10) - (10 if conf[a] == "A" else -10)
        games.append(dict(id=len(games), tip=f"2025-11-{day:02d}T00:00:00Z", day=f"2025-11-{day:02d}", h=h, a=a, poss=70.0,
                          neutral=False, dk=None, hp=(100 + gap / 2 + 1.5 + rng.normal(0, 3)) * .7,
                          ap=(100 - gap / 2 - 1.5 + rng.normal(0, 3)) * .7))
    for day in range(1, 15):
        for c in (0, 8):
            o = list(rng.permutation(8) + c)
            for i in range(0, 8, 2):
                add(o[i], o[i + 1], day)
    for t in range(4):
        add(t, 8 + t, 15)
    return games, conf


def test_conference_level_recovers_a_gap_team_shrinkage_loses():
    games, conf = _league(); eq = R.normal_equations(games, conf)
    g = dict(h=7, a=15, neutral=True)                                    # neither played outside its conference
    weak = R.project(eq, R.solve(eq, 25.0, 1e9), conf, g, 100.0)["margin"]  # conference level switched off
    r2 = R.project(eq, R.solve(eq, 25.0, .3), conf, g, 100.0)["margin"]
    assert abs(r2 - 20) < abs(weak - 20)


def test_conference_level_off_equals_the_p1_replica():
    games, conf = _league(); eq = R.normal_equations(games, conf); beta = R.solve(eq, 3.0, 1e12)
    ix, T, b = R.S.fit_ratings(games)
    g = games[0]; mine = R.project(eq, beta, conf, g, 70.0)
    home = (b[ix[g["h"]]] + b[T + ix[g["a"]]] + b[2 * T] + b[2 * T + 1] / 2) * .7
    assert abs(mine["home_points"] - home) < 1e-6


def test_later_games_never_reach_an_earlier_window():
    games, conf = _league(); first = R.date(2025, 11, 10)
    early = lambda gs: [(r["g"]["id"], r[(12.0, 1.0)]["margin"]) for r in R.run(gs, conf, first) if r["g"]["day"] < "2025-11-14"]
    changed = [dict(g, hp=g["hp"] + 40) if g["day"] >= "2025-11-14" else g for g in games]
    assert early(games) and early(games) == early(changed)


def test_verdict_needs_every_condition():
    a = lambda m, t: {"margin": {"mae": m}, "total": {"mae": t}}
    v = lambda r2, hi: R.verdict(a(10, 14), r2, {"ci95": [-1, hi]})
    assert v(a(9.8, 14.05), -.01) == "SURVIVES_TO_FORWARD_WINDOW"
    assert {v(a(9.81, 14), -.01), v(a(9.8, 14), 0), v(a(9.8, 14.06), -.01)} == {"KILLED"}
