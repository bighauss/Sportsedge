"""Golfer skill from round scores only (no strokes gained). CHALLENGER, PAPER / 0u, unvalidated.

    strokes = event_round effect - skill_i + week_i,event + noise_i

The event-round effect takes out course, weather and field strength together: it is solved jointly with
the skills, so beating a strong field counts for more. Skills are a normal prior around the average
golfer in the data (ridge), older rounds count less (half-life), and rounds from one event share a week
effect, so four rounds in one week are not four independent looks. Recent form and course history are
small, separately shrunk averages of what the long-run skill did not explain.

Round SD comes only from R1-R2 and R3-R4 differences of the same golfer in the same event. That removes
skill, week and course effects, and is not distorted by who makes the cut.

Point in time: `fit(..., as_of)` drops every event that ended on or after `as_of`.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import math

import numpy as np
import pandas as pd

from research.pga_hole_sim.engine import Golfer

COLUMNS = ("event_id", "event_end", "course_id", "round", "player_id", "strokes")


@dataclass(frozen=True)
class Params:
    """Starting values and smoothing choices. All are assumptions until tuned on permitted data."""
    half_life: float = 365.0            # days, long-run skill
    max_age: float = 1500.0             # days
    form_half_life: float = 45.0
    form_sd: float = 0.35               # prior SD of recent form, strokes per round; 0 switches it off
    course_half_life: float = 1500.0
    course_sd: float = 0.25             # prior SD of golfer-by-course effect; 0 switches it off
    round_sd: float = 2.8               # start value, re-estimated
    week_sd: float = 0.6                # start value, re-estimated
    skill_sd: float = 1.5               # start value, re-estimated
    sd_prior_n: float = 40.0            # round-pairs of prior weight behind the average round SD


@dataclass(frozen=True)
class Fit:
    as_of: pd.Timestamp
    skill: pd.DataFrame                 # player_id index: skill, skill_var, form, form_var, round_sd, n_rounds
    course: dict                        # (player_id, course_id) -> (effect, variance)
    course_mean: dict                   # course_id -> average strokes of a skill-0 golfer
    mean_strokes: float
    round_sd: float
    week_sd: float
    skill_sd: float
    common_sd: float
    wave_sd: float | None
    params: Params
    n_rows: int
    last_event_end: pd.Timestamp


def check_rounds(rounds):
    """Validated copy. Duplicate, missing or impossible rows are refused, never dropped quietly."""
    missing = [c for c in COLUMNS if c not in rounds]
    if missing:
        raise ValueError("MISSING_COLUMNS:" + ",".join(missing))
    d = rounds.copy()
    if d[list(COLUMNS)].isna().any().any():
        raise ValueError("NULL_VALUES")
    d["event_end"] = pd.to_datetime(d["event_end"])
    if d["event_end"].dt.tz is not None:
        raise ValueError("EVENT_END_IS_A_DATE")
    s = d["strokes"].to_numpy(float)
    if (s != np.rint(s)).any() or (s < 50).any() or (s > 120).any() or not d["round"].isin((1, 2, 3, 4)).all():
        raise ValueError("INVALID_STROKES_OR_ROUND")
    if d.duplicated(["event_id", "round", "player_id"]).any():
        raise ValueError("DUPLICATE_ROUND")
    if (d.groupby("event_id")[["event_end", "course_id"]].nunique() > 1).any().any():
        raise ValueError("EVENT_NOT_CONSISTENT")
    return d.reset_index(drop=True)


def _solve(y, w, er, pl, R, P, lam):
    """Ridge skills with free event-round effects, by eliminating the event-round effects."""
    N = np.zeros((R, P))
    np.add.at(N, (er, pl), w)
    D = N.sum(1)
    A = np.diag(N.sum(0) + lam) - N.T @ (N / D[:, None])
    wy = np.bincount(er, w * y, R)
    inv = np.linalg.inv(A)
    a = inv @ (np.bincount(pl, w * y, P) - N.T @ (wy / D))
    mu = (wy - N @ a) / D
    return mu, a, np.diag(inv)


def _variances(d, resid, w):
    """Round and week variance from differences, given field-adjusted scores (event-round effect removed)."""
    n = d.groupby("er")["strokes"].transform("size").to_numpy()
    adj = d.assign(u=resid * np.sqrt(n / np.maximum(n - 1, 1)), w=w)
    wide = adj.pivot(index=["pl", "event_end", "event_id"], columns="round", values="u").reindex(columns=[1, 2, 3, 4])
    ww = adj.groupby(["pl", "event_end", "event_id"])["w"].mean().reindex(wide.index)
    pairs = pd.concat([pd.DataFrame({"pl": wide.index.get_level_values(0), "v": (wide[a] - wide[b]) ** 2 / 2, "w": ww})
                       for a, b in ((1, 2), (3, 4))]).dropna().reset_index(drop=True)
    if len(pairs) < 30:
        return None, None, pairs
    s2 = float(np.average(pairs["v"], weights=pairs["w"]))
    half = ((wide[1] + wide[2]) / 2).dropna().sort_index()
    step = half.groupby(level=0).diff().dropna()        # consecutive events of the same golfer
    week2 = float((step ** 2).mean() / 2 - s2 / 2) if len(step) >= 30 else None
    return s2, week2, pairs


def fit(rounds, as_of, params=Params(), *, checked=False):
    d = rounds if checked else check_rounds(rounds)
    as_of = pd.Timestamp(as_of)
    age = (as_of - d["event_end"]).dt.days
    d = d[(d["event_end"] < as_of) & (age <= params.max_age)]
    if d["event_id"].nunique() < 5 or len(d) < 200:
        raise ValueError("TOO_FEW_ROUNDS_BEFORE_AS_OF")
    d = d.reset_index(drop=True)
    age = (as_of - d["event_end"]).dt.days.to_numpy()
    er, er_key = pd.factorize(pd.MultiIndex.from_frame(d[["event_id", "round"]]))
    pl, ids = pd.factorize(d["player_id"])
    d["er"], d["pl"] = er, pl
    y, R, P = d["strokes"].to_numpy(float), len(er_key), len(ids)
    decay = .5 ** (age / params.half_life)
    m = d.groupby(["event_id", "player_id"])["round"].transform("size").to_numpy()
    s2, week2, tau2 = params.round_sd ** 2, params.week_sd ** 2, params.skill_sd ** 2
    base = y.mean()
    for step in range(4):
        w = decay * s2 / (s2 + m * week2)               # rounds of one week share its week effect
        mu, a, inv = _solve(y - base, w, er, pl, R, P, s2 / tau2)
        a_var = s2 * inv
        tau2 = float(np.clip(np.mean(a ** 2 + a_var), .05, 25))
        got_s2, got_week2, pairs = _variances(d, y - base - mu[er], decay)
        if got_s2:
            s2 = float(np.clip(got_s2, 1.0, 25.0))
        if got_week2 is not None:
            week2 = float(np.clip(got_week2, 0.0, 4.0))
    resid = -(y - base - mu[er] - a[pl])                # positive = better than the long-run skill says

    def small(half_life, sd, group):
        """Shrunk mean residual per group with its posterior variance."""
        ww = .5 ** (age / half_life) * s2 / (s2 + m * week2)
        g = pd.DataFrame({"k": group, "w": ww, "r": ww * resid}).groupby("k").sum()
        k = s2 / sd ** 2
        return g["r"] / (g["w"] + k), sd ** 2 * k / (g["w"] + k)

    skill = pd.DataFrame({"skill": -a, "skill_var": a_var, "n_rounds": np.bincount(pl, minlength=P)}, index=ids)
    skill["form"], skill["form_var"] = 0.0, params.form_sd ** 2
    if params.form_sd > 0:
        f, v = small(params.form_half_life, params.form_sd, pl)
        skill["form"], skill["form_var"] = f.to_numpy(), v.to_numpy()
    course = {}
    if params.course_sd > 0:
        f, v = small(params.course_half_life, params.course_sd, pd.Series(list(zip(d["player_id"], d["course_id"]))))
        course = {k: (float(f[k]), float(v[k])) for k in f.index}
    pw = pairs.assign(vw=pairs["v"] * pairs["w"]).groupby("pl")[["vw", "w"]].sum().reindex(range(P)).fillna(0)
    skill["round_sd"] = np.sqrt((params.sd_prior_n * s2 + pw["vw"].to_numpy()) / (params.sd_prior_n + pw["w"].to_numpy()))

    e = pd.DataFrame({"event_id": er_key.get_level_values(0), "mu": mu + base, "n": np.bincount(er, minlength=R)})
    g = e.groupby("event_id")
    dev = e["mu"] - g["mu"].transform("mean")
    dof = len(e) - g.ngroups
    common2 = float((dev ** 2).sum() / dof - (s2 / e["n"]).mean()) if dof > 0 else 0.0
    wave_sd = _wave_sd(d, resid, s2 + week2)
    if wave_sd:                                         # engine: a golfer without a wave plays in wave 0
        half = d["wave"].fillna(0).groupby(d["er"]).mean()
        common2 -= wave_sd ** 2 * float((half ** 2 + (1 - half) ** 2).mean())
    ev_course = d.drop_duplicates("event_id").set_index("event_id")["course_id"]
    ev_mean = g["mu"].mean()
    overall = float(ev_mean.mean())
    c = pd.DataFrame({"c": ev_course.reindex(ev_mean.index), "m": ev_mean}).groupby("c")["m"].agg(["sum", "size"])
    course_mean = ((c["sum"] + overall) / (c["size"] + 1)).to_dict()
    return Fit(as_of, skill, course, course_mean, overall, math.sqrt(s2), math.sqrt(week2), math.sqrt(tau2),
               math.sqrt(max(common2, 0)), wave_sd, params, len(d), d["event_end"].max())


def _wave_sd(d, resid, var):
    """SD of a tee-wave effect from the gap between wave averages; None without a wave column."""
    if "wave" not in d:
        return None
    t = d.assign(r=resid)[d["round"] <= 2].dropna(subset=["wave"])
    g = t.groupby(["er", "wave"])["r"].agg(["mean", "size"]).unstack()
    if g.shape[1] != 4 or len(g.dropna()) < 10:
        return None
    g = g.dropna()
    gap = g["mean"].iloc[:, 0] - g["mean"].iloc[:, 1]
    noise = var * (1 / g["size"].iloc[:, 0] + 1 / g["size"].iloc[:, 1])
    return math.sqrt(max(float((gap ** 2 - noise).mean()) / 2, 0))


def golfers(f, field, course_id, *, waves=None, p_no_start=0.0, p_wd_round=0.0, extra_sd=0.0):
    """Engine inputs for a field. A golfer with no rounds gets the average golfer's skill, the full
    prior uncertainty and appears in the second return value, so the caller can show it."""
    out, unseen = [], []
    p = f.params
    for pid in field:
        ce, cv = f.course.get((pid, course_id), (0.0, p.course_sd ** 2))
        if pid in f.skill.index:
            r = f.skill.loc[pid]
            mean, var, sd = r["skill"] + r["form"], r["skill_var"] + r["form_var"], r["round_sd"]
        else:
            unseen.append(pid)
            mean, var, sd = 0.0, f.skill_sd ** 2 + p.form_sd ** 2, f.round_sd
        out.append(Golfer(pid, float(mean + ce), max(float(sd), extra_sd + .5), math.sqrt(var + cv),
                          wave=tuple((waves or {}).get(pid, (0, 0, 0, 0))), p_no_start=p_no_start,
                          p_wd_round=p_wd_round))
    return out, unseen


__all__ = ["COLUMNS", "Fit", "Params", "check_rounds", "fit", "golfers", "replace"]
