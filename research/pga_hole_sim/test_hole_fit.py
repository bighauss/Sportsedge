"""Synthetic hole scores with known shares and difficulty."""
import numpy as np
import pandas as pd
import pytest

from research.pga_hole_sim.engine import REL, Event, Golfer, _cdf, hole_thresholds, simulate_arrays
from research.pga_hole_sim.hole_fit import fit_holes

TRUE_BASE = {3: (.002, .15, .66, .16, .022, .004, .002), 4: (.004, .20, .59, .17, .03, .004, .002),
             5: (.03, .42, .42, .10, .025, .003, .002)}
HOLES = tuple((p, {3: .1, 4: .1, 5: -.3}[p] + d) for p, d in zip((4, 4, 3, 5, 4, 3, 4, 5, 4) * 2, np.linspace(-.2, .2, 18)))


def rows(n=3000, seed=0):
    rng = np.random.default_rng(seed)
    t = hole_thresholds(HOLES, TRUE_BASE.items())
    c = _cdf(t, 0.0, 1.0)
    out = []
    for h, (par, _) in enumerate(HOLES):
        y = REL[np.searchsorted(c[h], rng.random(n))]
        out.append(pd.DataFrame({"course_id": "c", "hole": h + 1, "par": par, "strokes": par + y,
                                 "player_id": "x", "event_end": "2024-01-01"}))
    return pd.concat(out, ignore_index=True)


def test_recovers_difficulty_and_plugs_into_the_engine():
    base, holes = fit_holes(rows(), "2024-02-01")
    assert [p for p, _ in holes["c"]] == [p for p, _ in HOLES]
    assert np.abs(np.array(holes["c"])[:, 1] - np.array(HOLES)[:, 1]).max() < .06
    a = simulate_arrays(Event("e", holes["c"], (), base=base), [Golfer("a", 0., 2.9), Golfer("b", 0., 2.9)], 8000, 1)
    want = sum(p + d for p, d in HOLES)
    assert a["strokes"].mean() == pytest.approx(want, abs=.15)


def test_field_skill_moves_difficulty_to_the_average_golfer():
    _, a = fit_holes(rows(500))
    _, b = fit_holes(rows(500), field_skill=pd.Series({"x": 1.8}))
    assert sum(d for _, d in b["c"]) - sum(d for _, d in a["c"]) == pytest.approx(1.8)


def test_refuses_bad_or_future_rows():
    r = rows(50)
    for bad in (r[r["hole"] < 18], r.assign(par=6), r.assign(strokes=0), r.drop(columns="par"), r.iloc[:0]):
        with pytest.raises(ValueError):
            fit_holes(bad)
    with pytest.raises(ValueError, match="NO_ROWS"):
        fit_holes(r, "2024-01-01")
    mixed = pd.concat([r, r[r["hole"] == 1].assign(par=5)])
    with pytest.raises(ValueError, match="PAR_CHANGED"):
        fit_holes(mixed)
