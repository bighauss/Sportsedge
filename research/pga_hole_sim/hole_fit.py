"""Hole outcome shares and hole difficulty from hole-by-hole scores. CHALLENGER, PAPER / 0u.

Replaces engine.ASSUMED_BASE once a permitted hole-level source exists. Not yet run on real data.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from research.pga_hole_sim.engine import ASSUMED_BASE, REL

COLUMNS = ("course_id", "hole", "par", "player_id", "strokes")


def fit_holes(rows, as_of=None, *, field_skill=None, base_prior=200.0, hole_prior=150.0):
    """Returns (base, holes): outcome shares by par for Event.base, and {course_id: 18 (par, difficulty)}.

    field_skill: optional Series of golfer skill (strokes per round); difficulty is then stated for a
    skill-0 golfer instead of this field. Shares get `base_prior` pseudo-scores of ASSUMED_BASE and each
    hole is shrunk toward its par average by `hole_prior` scores.
    """
    missing = [c for c in (*COLUMNS, *(("event_end",) if as_of is not None else ())) if c not in rows]
    if missing:
        raise ValueError("MISSING_COLUMNS:" + ",".join(missing))
    d = rows
    if as_of is not None:
        d = d[pd.to_datetime(d["event_end"]) < pd.Timestamp(as_of)]
    if d.empty or d[list(COLUMNS)].isna().any().any():
        raise ValueError("NO_ROWS_OR_NULL_VALUES")
    if not d["par"].isin((3, 4, 5)).all() or not d["hole"].between(1, 18).all() or not d["strokes"].between(1, 20).all():
        raise ValueError("INVALID_HOLE_ROW")
    if (d.groupby(["course_id", "hole"])["par"].nunique() > 1).any():
        raise ValueError("HOLE_PAR_CHANGED")            # split such a course into two course ids
    rel = np.clip(d["strokes"] - d["par"], REL[0], REL[-1])
    base = {}
    for par, prior in ASSUMED_BASE.items():
        n = np.array([((d["par"] == par) & (rel == r)).sum() for r in REL], float) + base_prior * np.array(prior)
        base[par] = tuple(n / n.sum())
    over = rel.astype(float)
    if field_skill is not None:
        over = over + d["player_id"].map(field_skill).fillna(0.0) / 18
    par_mean = over.groupby(d["par"]).mean()
    g = over.groupby([d["course_id"], d["hole"]]).agg(["sum", "size"])
    pars = d.groupby(["course_id", "hole"])["par"].first()
    diff = (g["sum"] + hole_prior * pars.map(par_mean)) / (g["size"] + hole_prior)
    holes = {}
    for c in pars.index.get_level_values(0).unique():
        if len(pars[c]) != 18:
            raise ValueError(f"COURSE_NEEDS_18_HOLES:{c}")
        holes[c] = tuple((int(pars[c][h]), float(diff[c][h])) for h in range(1, 19))
    return tuple(sorted(base.items())), holes
