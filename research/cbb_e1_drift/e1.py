"""CBB-E1 challenger: rolling league efficiency drift (audit defect D8). PAPER / 0u.

Preregistration: docs/research/CBB_STATISTICAL_CHALLENGERS_PREREG_20261224.md, section 2
(sha256 42d3d83ce745ed2b5319e877ac347ba5bc64c2b34a149ba7e6129dce031453c2).

E1 = P1's 14-day recent-pace rescale (research/cbb_pace_p1/p1.py, imported unchanged) paired
with a 21-day rolling league offensive-efficiency rescale:

    PPP_proj = (OFF_h + DEF_a - PPP_season) * PPP_recent_21d / PPP_season

Fewer than 30 prior finals in the 21-day window -> NO_MODEL:RECENT_EFF_THIN. The window length
and the minimum are fixed by the preregistration and are not tuned. Interpretation choices where
the preregistration is silent are listed in GAPS_AND_STATUS_20261226.md (I1-I3). E1 never makes
a card pick; the frozen model, pricer and card are untouched.
"""
import importlib.util
import math
import os
from datetime import timedelta

_HERE = os.path.dirname(os.path.abspath(__file__))


def _load(name, path):
    """Load a sibling research module by path, without putting its directory on sys.path
    (P1's `screen.py` would otherwise shadow this directory's)."""
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# P1's recent-pace window, rescale and timestamp parser, unchanged.
P1 = _load("cbb_p1_challenger", os.path.join(_HERE, "..", "cbb_pace_p1", "p1.py"))

LABEL = "CHALLENGER_CBB_E1_PRIVATE_PAPER_0U"
RECENT_EFF_DAYS = 21
MIN_RECENT_EFF_GAMES = 30
PREREG = "docs/research/CBB_STATISTICAL_CHALLENGERS_PREREG_20261224.md"
PREREG_SHA256 = "42d3d83ce745ed2b5319e877ac347ba5bc64c2b34a149ba7e6129dce031453c2"


def _ppp(games):
    """Pooled league points per possession (I2): sum of both teams' points / sum of both teams'
    possessions. `possessions` is the per-team game possession count."""
    pts = poss = 0.0
    for g in games:
        h, a, p = float(g["home_points"]), float(g["away_points"]), float(g["possessions"])
        if not all(math.isfinite(v) for v in (h, a, p)) or h < 0 or a < 0 or p <= 0:
            raise ValueError("E1_PPP_INVALID")
        pts += h + a
        poss += 2.0 * p
    return pts / poss


def _prior(prior_games, freeze):
    """Finals that tipped off AND were captured strictly before the freeze."""
    return [g for g in prior_games
            if P1._z(g["tipoff_utc"]) < freeze and P1._z(g["final_captured_utc"]) < freeze]


def season_league_ppp(prior_games, freeze_utc):
    """Season-to-date league PPP over all prior finals before the freeze, or None if none."""
    rows = _prior(prior_games, P1._z(freeze_utc))
    return _ppp(rows) if rows else None


def recent_league_ppp(prior_games, freeze_utc, days=RECENT_EFF_DAYS, min_games=MIN_RECENT_EFF_GAMES):
    """League PPP of prior finals that tipped off in the `days` before the freeze, or None."""
    freeze = P1._z(freeze_utc)
    lo = freeze - timedelta(days=days)
    rows = [g for g in _prior(prior_games, freeze) if lo <= P1._z(g["tipoff_utc"])]
    return _ppp(rows) if len(rows) >= min_games else None


def rescale(proj, league_pace, recent_pace, ppp_season, ppp_recent):
    """Frozen projection -> E1 projection.

    Pace: P1's rescale, unchanged. Efficiency: each team's non-HCA points are multiplied by
    PPP_recent / PPP_season. HCA is kept as the frozen model (and P1) apply it (I1).
    """
    vals = (ppp_season, ppp_recent, league_pace, recent_pace)
    if not all(isinstance(v, (int, float)) and math.isfinite(v) and v > 0 for v in vals):
        raise ValueError("E1_EFF_INVALID")
    p1 = P1.rescale(proj, league_pace, recent_pace)
    e = ppp_recent / ppp_season
    h = p1["hca_applied"]
    hp = (p1["home_points"] - h / 2) * e + h / 2
    ap = (p1["away_points"] + h / 2) * e - h / 2
    return {"home_points": hp, "away_points": ap, "margin": hp - ap, "total": hp + ap,
            "possessions": p1["possessions"], "hca_applied": h,
            "pace_scale": p1["pace_scale"], "eff_scale": e}


def project(proj, prior_games, freeze_utc, league_pace):
    """E1 projection for one game, or raises ValueError with a NO_MODEL status code."""
    rp = P1.recent_league_pace(prior_games, freeze_utc)
    if rp is None:
        raise ValueError("NO_MODEL:RECENT_PACE_THIN")
    rr = recent_league_ppp(prior_games, freeze_utc)
    if rr is None:
        raise ValueError("NO_MODEL:RECENT_EFF_THIN")
    return rescale(proj, league_pace, rp, season_league_ppp(prior_games, freeze_utc), rr)
