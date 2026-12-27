"""Hole-by-hole PGA tournament Monte Carlo with integer strokes. CHALLENGER, PAPER / 0u, unvalidated.

Why it exists: frozen models/pga/tournament_sim.py draws one continuous normal per round, so it has no
ties, birdies, bogeys, withdrawals or playoffs. Here every hole is one draw from an ordered-logit
outcome model, and round scores, birdies, bogeys, cuts, finishes and playoffs are all read from those
same draws.

One round for golfer i, in strokes over what a skill-0 golfer averages on this course:
    x = -skill_i + week_i + common_r + wave_rw + extra_ir
      week   one draw per golfer per event (in-tournament persistence; includes skill uncertainty)
      common one draw per round for the whole field; wave: one per round and tee-time wave
      extra  round-level noise beyond the hole-to-hole spread
x is turned into one latent shift applied to all 18 holes, chosen so the expected round score moves by
exactly x. A golfer-specific scale makes the conditional round SD equal the golfer's `round_sd`.

ASSUMED_BASE (outcome shares by hole par) is a round-number assumption, NOT fitted to any data set.
Pass `base` from fitted hole data when a permitted source exists.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from functools import lru_cache
import hashlib
import json
import math

import numpy as np

from sportsedge.sim import JointDraws
from sportsedge.sim.draws import NoModel

MODEL_VERSION = "pga-hole-sim-c1"
REL = np.arange(-2, 5)          # eagle or better, birdie, par, bogey, double, triple, four over or worse
ASSUMED_BASE = {3: (.0015, .125, .700, .150, .0200, .0030, .0005),
                4: (.0030, .165, .645, .162, .0210, .0030, .0010),
                5: (.0200, .390, .470, .100, .0160, .0030, .0010)}
COUNT_STATS = ("EAGLES", "BIRDIES", "BOGEYS", "DOUBLES")   # exactly -1 is BIRDIES, <= -2 is EAGLES
UNOFFICIAL = 1000               # FINISH of a golfer with no official position is 1000 + rank
NOT_STARTED, STARTED, COMPLETED = 0, 1, 2                  # ROUND_STATE values
_CHUNK = 500
_Z = np.linspace(-6, 6, 241)
_K = np.linspace(.45, 2.6, 44)


def _num(x, name, lo=-math.inf, hi=math.inf):
    if isinstance(x, bool) or not isinstance(x, (int, float, np.integer, np.floating)) \
            or not math.isfinite(x) or not lo <= x <= hi:
        raise ValueError("INVALID_" + name)
    return float(x)


@dataclass(frozen=True)
class Cut:
    """Keep the low `top` and ties after `after_round`, plus anyone within `within` of the lead."""
    after_round: int
    top: int
    within: int | None = None


@dataclass(frozen=True)
class Golfer:
    """skill: strokes per round better than a skill-0 golfer (positive = better). wave: 0/1 per round."""
    player_id: str
    skill: float
    round_sd: float
    skill_se: float = 0.0
    wave: tuple = (0, 0, 0, 0)
    p_no_start: float = 0.0     # withdraws before the first tee shot
    p_wd_round: float = 0.0     # per round: starts it, does not finish it


@dataclass(frozen=True)
class Event:
    """holes: 18 (par, expected strokes over par for a skill-0 golfer).

    cuts is required: () is a no-cut event. Every cut rule is event data the caller must supply.
    shift[r] is a known (forecast) strokes effect for round r; wave_shift[r] is added for wave 1.
    """
    event_id: str
    holes: tuple
    cuts: tuple
    rounds: int = 4
    common_sd: float = 0.0
    wave_sd: float = 0.0
    week_sd: float = 0.0
    extra_sd: float = 0.0
    shift: tuple = (0, 0, 0, 0)
    wave_shift: tuple = (0, 0, 0, 0)
    playoff_hole: int = 18
    base: tuple | None = None   # ((par, (7 outcome shares)), ...); None = ASSUMED_BASE


class GolfDraws(JointDraws):
    """JointDraws whose per-round legs grade 0 (no action) in draws where the round was not completed.

    An unplayed or unfinished round is stored as 0 strokes. Without this guard an UNDER would win there.
    Full-event score and count legs need every scheduled round completed.
    """
    rounds = 4
    has_cut = True

    def _action(self, subject, stat, period):
        stats = stat if isinstance(stat, tuple) else (stat,)
        if not {"STROKES", *COUNT_STATS} & set(stats):
            return None
        if period == "FG":
            return self.col(subject, "ROUNDS") == self.rounds
        return self.col(subject, "ROUND_STATE", period) == COMPLETED

    def grade(self, leg):
        g = super().grade(leg)
        ok = self._action(leg.subject, leg.stat, leg.period)
        return g if ok is None else np.where(ok, g, 0).astype(np.int8)


# -- hole outcome model ------------------------------------------------------------------------------
def _cdf(theta, z, k):
    """P(outcome <= c) on hole thresholds theta[h, c] at latent shift z and scale k."""
    a = np.asarray(k)[..., None, None] * (theta - np.asarray(z)[..., None, None])
    return 1 / (1 + np.exp(-np.clip(a, -40, 40)))


def _moments(theta, z, k):
    """Mean and variance of the 18-hole score over par, given the latent shift and scale."""
    c = _cdf(theta, z, k)
    p = np.diff(np.concatenate([np.zeros(c.shape[:-1] + (1,)), c, np.ones(c.shape[:-1] + (1,))], -1), axis=-1)
    m = (p * REL).sum(-1)
    return m.sum(-1), ((p * REL ** 2).sum(-1) - m ** 2).sum(-1)


@lru_cache(maxsize=4096)
def _threshold(shares, diff):
    p = np.asarray(shares, float)
    if p.shape != (7,) or (p <= 0).any() or abs(p.sum() - 1) > 1e-6:
        raise ValueError("INVALID_BASE_SHARES")
    t = np.cumsum(p)[:-1]
    t = np.log(t / (1 - t))
    lo, hi = -8.0, 8.0
    for _ in range(60):                                 # expected score rises with the shift
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if _moments(t[None], mid, 1.0)[0] < diff else (lo, mid)
    return tuple(t - (lo + hi) / 2)


def hole_thresholds(holes, base=None):
    """Ordered-logit thresholds per hole, shifted so a skill-0 golfer averages each hole's difficulty."""
    base = dict(base) if base is not None else ASSUMED_BASE
    if len(holes) != 18:
        raise ValueError("HOLES_REQUIRED_18")
    if any(type(par) is not int or par not in base for par, _ in holes):
        raise ValueError("INVALID_HOLE_PAR")
    return np.array([_threshold(tuple(base[par]), _num(diff, "HOLE_DIFFICULTY", -1.2, 1.5)) for par, diff in holes])


class _Response:
    """Per-golfer map from strokes over a skill-0 golfer to latent shift, with the golfer's scale."""

    def __init__(self, theta, skill, hole_sd):
        self.total = float(_moments(theta, 0.0, 1.0)[0])
        mean, var = _moments(theta, _Z[None, :], np.broadcast_to(_K[:, None], (len(_K), len(_Z))))
        self.k = np.zeros(len(skill))
        for i, (s, sd) in enumerate(zip(skill, hole_sd)):
            v = np.array([np.interp(np.interp(self.total - s, mean[j], _Z), _Z, var[j]) for j in range(len(_K))])
            if not v.min() <= sd ** 2 <= v.max():
                raise ValueError(f"ROUND_SD_UNATTAINABLE:{math.sqrt(v.min()):.2f}-{math.sqrt(v.max()):.2f}")
            self.k[i] = np.interp(-sd ** 2, -v, _K)     # variance falls as the scale rises
        self.mean = _moments(theta, np.broadcast_to(_Z, (len(skill), len(_Z))),
                             np.broadcast_to(self.k[:, None], (len(skill), len(_Z))))[0] - self.total

    def z(self, x):
        out = np.empty_like(x)
        for i in range(x.shape[1]):
            out[:, i] = np.interp(x[:, i], self.mean[i], _Z)
        return out


# -- event simulation --------------------------------------------------------------------------------
def _validate(event, golfers):
    if not isinstance(event, Event) or not str(event.event_id).strip():
        raise ValueError("EVENT_REQUIRED")
    if type(event.rounds) is not int or not 1 <= event.rounds <= 4:
        raise ValueError("ROUNDS_INVALID")
    for name in ("common_sd", "wave_sd", "week_sd", "extra_sd"):
        _num(getattr(event, name), name.upper(), 0, 10)
    if len(event.shift) != 4 or len(event.wave_shift) != 4:
        raise ValueError("SHIFT_NEEDS_4_ROUNDS")
    for v in (*event.shift, *event.wave_shift):
        _num(v, "SHIFT", -10, 10)
    if type(event.playoff_hole) is not int or not 1 <= event.playoff_hole <= 18:
        raise ValueError("INVALID_PLAYOFF_HOLE")
    if not isinstance(event.cuts, tuple):
        raise ValueError("CUT_RULE_REQUIRED")
    last = 0
    for c in event.cuts:
        if not isinstance(c, Cut) or type(c.after_round) is not int or type(c.top) is not int \
                or not last < c.after_round < event.rounds or c.top < 1:
            raise ValueError("INVALID_CUT")
        if c.within is not None:
            _num(c.within, "CUT_WITHIN", 0, 100)
        last = c.after_round
    if not 2 <= len(golfers) < UNOFFICIAL:
        raise ValueError("FIELD_REQUIRED")
    if len({g.player_id for g in golfers}) != len(golfers):
        raise ValueError("DUPLICATE_PLAYER")
    for g in golfers:
        if not isinstance(g.player_id, str) or not g.player_id.strip():
            raise ValueError("PLAYER_ID_REQUIRED")
        _num(g.skill, "SKILL", -25, 15)
        _num(g.round_sd, "ROUND_SD", .5, 10)
        _num(g.skill_se, "SKILL_SE", 0, 10)
        _num(g.p_no_start, "P_NO_START", 0, 1)
        _num(g.p_wd_round, "P_WD_ROUND", 0, 1)
        if len(g.wave) != 4 or any(w not in (0, 1) for w in g.wave):
            raise ValueError("INVALID_WAVE")


def _rank(key):
    """1-based competition rank and tie count inside each row."""
    s, p = key.shape
    off = np.arange(s)[:, None] * 10_000_000
    flat = np.sort(key + off, axis=1).ravel()
    lo = np.searchsorted(flat, key + off, "left")
    hi = np.searchsorted(flat, key + off, "right")
    return lo - np.arange(s)[:, None] * p + 1, hi - lo


def inputs_sha256(event, golfers):
    payload = {"model": MODEL_VERSION, "event": asdict(event), "base": sorted(ASSUMED_BASE.items()),
               "golfers": [asdict(g) for g in sorted(golfers, key=lambda g: g.player_id)]}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=float).encode()).hexdigest()


def simulate_arrays(event, golfers, n, seed):
    """Raw (n, golfer) arrays, golfers in player_id order so input order never changes a result."""
    golfers = list(golfers)
    _validate(event, golfers)
    if type(n) is not int or not 1 <= n <= 200_000 or type(seed) is not int or seed < 0:
        raise ValueError("INVALID_SIM_CONTROL")
    golfers.sort(key=lambda g: g.player_id)
    P, R = len(golfers), event.rounds
    theta = hole_thresholds(event.holes, event.base)
    par = sum(h[0] for h in event.holes)
    skill = np.array([g.skill for g in golfers])
    sd = np.array([g.round_sd for g in golfers])
    if (sd <= event.extra_sd).any():
        raise ValueError("ROUND_SD_BELOW_EXTRA_SD")
    resp = _Response(theta, skill, np.sqrt(sd ** 2 - event.extra_sd ** 2))
    week = np.sqrt(np.array([g.skill_se for g in golfers]) ** 2 + event.week_sd ** 2)
    wave = np.array([g.wave for g in golfers])
    p0, pw = np.array([g.p_no_start for g in golfers]), np.array([g.p_wd_round for g in golfers])
    out = {"strokes": np.zeros((4, n, P), np.int16), "state": np.zeros((4, n, P), np.int8),
           "counts": np.zeros((4, 4, n, P), np.int8), "made_cut": np.zeros((n, P), np.int8),
           "rounds": np.zeros((n, P), np.int8), "finish": np.zeros((n, P), np.int16),
           "ties": np.zeros((n, P), np.int16), "win": np.zeros((n, P), np.int8),
           "playoff": np.zeros((n, P), np.int8), "started": np.zeros((n, P), np.int8)}
    streams = np.random.SeedSequence(seed).spawn(-(-n // _CHUNK))
    for j, ss in enumerate(streams):
        a = j * _CHUNK
        _chunk(event, resp, theta, par, week, skill, wave, p0, pw, R, np.random.default_rng(ss),
               {k: v[..., a:a + _CHUNK, :] for k, v in out.items()})
    out["ids"], out["par"] = [g.player_id for g in golfers], par
    return out


def _chunk(event, resp, theta, par, week, skill, wave, p0, pw, R, rng, o):
    S, P = o["win"].shape
    base = -skill + week * rng.standard_normal((S, P))
    status = np.where(rng.random((S, P)) < p0, 3, 0)    # 0 playing, 1 missed a cut, 2 withdrew, 3 no start
    o["started"][:] = status == 0
    total = np.zeros((S, P), int)
    common = np.zeros((S, 1))
    cut_done = False
    for r in range(R):
        common = event.common_sd * rng.standard_normal((S, 1)) + event.shift[r]
        waves = event.wave_sd * rng.standard_normal((S, 2)) + np.array([0, event.wave_shift[r]])
        x = base + common + waves[:, wave[:, r]] + event.extra_sd * rng.standard_normal((S, P))
        v = resp.z(x)[..., None] + rng.logistic(size=(S, P, 18)) / resp.k[:, None]
        cat = np.stack([np.searchsorted(theta[h], v[..., h]) for h in range(18)])
        wd = (status == 0) & (rng.random((S, P)) < pw)
        done = (status == 0) & ~wd
        o["state"][r] = np.where(done, COMPLETED, np.where(wd, STARTED, NOT_STARTED))
        o["strokes"][r] = np.where(done, (cat - 2).sum(0) + par, 0)
        for c, hit in enumerate((cat == 0, cat == 1, cat == 3, cat >= 4)):
            o["counts"][c, r] = np.where(done, hit.sum(0), 0)
        status[wd] = 2
        total += o["strokes"][r]
        o["rounds"] += done
        for cut in event.cuts:
            if cut.after_round == r + 1:
                t = np.where(status == 0, total, 30_000)
                line = np.partition(t, min(cut.top, P) - 1, axis=1)[:, [min(cut.top, P) - 1]]
                if cut.within is not None:
                    line = np.maximum(line, t.min(1, keepdims=True) + cut.within)
                keep = (status == 0) & (t <= line)
                if not cut_done:
                    o["made_cut"][:] = keep
                    cut_done = True
                status[(status == 0) & ~keep] = 1
    rank, ties = _rank(status * 1_000_000 + (R - o["rounds"].astype(int)) * 10_000 + total)
    official = status == 0
    o["finish"][:] = np.where(official, rank, UNOFFICIAL + rank)
    o["ties"][:] = ties
    lead = official & (rank == 1)
    o["win"][:] = lead
    rows = np.flatnonzero(lead.sum(1) > 1)
    if len(rows):                                       # sudden death; its strokes never count
        live, zed = lead[rows], resp.z((base + common)[rows])
        o["playoff"][rows] = live
        h = event.playoff_hole - 1
        for _ in range(500):
            if (live.sum(1) == 1).all():
                break
            c = np.searchsorted(theta[h], zed + rng.logistic(size=zed.shape) / resp.k)
            c = np.where(live, c, 99)
            live = live & (c == c.min(1, keepdims=True))
        else:
            live = np.arange(P) == live.argmax(1)[:, None]
        was, t = lead[rows], lead[rows].sum(1, keepdims=True)
        o["win"][rows] = live
        o["finish"][rows] = np.where(was & ~live, 2, o["finish"][rows])
        o["ties"][rows] = np.where(was, np.where(live, 1, t - 1), o["ties"][rows])


def simulate_event(event, golfers, *, n=10_000, seed=17, asof_utc, count_players=None):
    """GolfDraws for the whole field.

    Per golfer: STROKES, EAGLES, BIRDIES, BOGEYS, DOUBLES (R1-R4 and FG, completed rounds only),
    ROUND_STATE (R1-R4: 0 not started, 1 started, 2 completed), STARTED, ROUNDS, MADE_CUT (events with a
    cut only), FINISH with FINISH_TIES (golfers sharing that place), WIN, PLAYOFF.
    `count_players` limits the four count stats to some golfers, to save memory on big fields.
    """
    golfers = list(golfers)
    a = simulate_arrays(event, golfers, n, seed)
    d = GolfDraws(sport="PGA", event_id=event.event_id, n=n, seed=seed, model_version=MODEL_VERSION,
                  asof_utc=asof_utc, inputs_sha256=inputs_sha256(event, golfers))
    d.rounds, d.has_cut, d.player_ids = event.rounds, bool(event.cuts), tuple(a["ids"])
    counts_for = set(a["ids"]) if count_players is None else set(count_players)
    if counts_for - set(a["ids"]):
        raise ValueError("COUNT_PLAYER_NOT_IN_FIELD")
    for i, pid in enumerate(a["ids"]):
        for r in range(event.rounds):
            d.add(pid, "STROKES", a["strokes"][r, :, i], f"R{r + 1}")
            d.add(pid, "ROUND_STATE", a["state"][r, :, i], f"R{r + 1}")
        d.add(pid, "STROKES", a["strokes"][:, :, i].sum(0))
        if pid in counts_for:
            for c, stat in enumerate(COUNT_STATS):
                for r in range(event.rounds):
                    d.add(pid, stat, a["counts"][c, r, :, i], f"R{r + 1}")
                d.add(pid, stat, a["counts"][c, :, :, i].sum(0))
        for stat, k in (("STARTED", "started"), ("ROUNDS", "rounds"), ("FINISH", "finish"),
                        ("FINISH_TIES", "ties"), ("WIN", "win"), ("PLAYOFF", "playoff")):
            d.add(pid, stat, a[k][:, i])
        if event.cuts:
            d.add(pid, "MADE_CUT", a["made_cut"][:, i])
    return d


def standard_course(par3=4, par5=4, over_par=0.0):
    """18 holes with `over_par` spread evenly on top of the assumed shares. A stand-in when only a
    course's par split and average score are known; real hole difficulties should be passed instead."""
    pars = [3] * par3 + [5] * par5 + [4] * (18 - par3 - par5)
    means = {p: float((np.asarray(s) * REL).sum()) for p, s in ASSUMED_BASE.items()}
    add = (over_par - sum(means[p] for p in pars)) / 18
    return tuple((p, means[p] + add) for p in pars)


__all__ = ["Cut", "Event", "Golfer", "GolfDraws", "NoModel", "simulate_event", "simulate_arrays",
           "standard_course", "hole_thresholds", "ASSUMED_BASE", "MODEL_VERSION"]
