"""Opt-in PAPER/0u starter QB workload allocation; no live clearance or prices."""
from collections.abc import Mapping
import numpy as np
from .opportunity_pool import GSIS, PoolError

FIELDS = ("attempts", "completions", "pass_tds")


def allocate(draws, *, game_id, team, starter_binding, roster_roles, inactive_ids,
             attempt_share, seed):
    """Split simulated team pass events into the bound QB and unpriced residual.

    The caller authenticates the fixture-specific starter and game-day roster
    and derives attempt_share from receipt-bound pregame history. This function
    neither authenticates those receipts nor infers a starter from availability.
    A scalar share models exchangeable pass events, not QB efficiency or injury
    changes; those require separate validated upstream models.
    """
    if not isinstance(starter_binding, Mapping):
        raise PoolError("QB_HOLD")
    pid = starter_binding.get("gsis_id")
    if (not isinstance(game_id, str) or not game_id or not isinstance(team, str)
            or not team or starter_binding.get("game_id") != game_id
            or starter_binding.get("team") != team
            or not isinstance(pid, str) or not GSIS.fullmatch(pid)
            or not isinstance(roster_roles, Mapping) or roster_roles.get(pid) != "QB"
            or inactive_ids is None):
        raise PoolError("QB_HOLD")
    inactive = set(inactive_ids)
    if pid in inactive or not inactive <= roster_roles.keys():
        raise PoolError("QB_HOLD")
    if not isinstance(attempt_share, (float, int)) or isinstance(attempt_share, bool) or not 0 < attempt_share <= 1:
        raise PoolError("QB_WORKLOAD_SHARE_UNVERIFIED")
    if not isinstance(draws, Mapping) or not set(FIELDS) <= draws.keys():
        raise PoolError("QB_TEAM_PASS_LEDGER_INVALID")
    totals = {k: np.asarray(draws[k]) for k in FIELDS}
    if any(a.ndim != 1 or not a.size or a.dtype.kind not in "iu"
           or np.any(a < 0) or np.any(a > np.iinfo(np.int64).max)
           for a in totals.values()) or len({a.shape for a in totals.values()}) != 1:
        raise PoolError("QB_TEAM_PASS_LEDGER_INVALID")
    a, c, t = (totals[k].astype(np.int64) for k in FIELDS)
    if np.any(t > c) or np.any(c > a):
        raise PoolError("QB_TEAM_PASS_LEDGER_INVALID")
    rng = np.random.default_rng(seed)
    qt = rng.binomial(t, attempt_share)
    qc = qt + rng.binomial(c - t, attempt_share)
    qa = qc + rng.binomial(a - c, attempt_share)
    starter = dict(zip(FIELDS, (qa, qc, qt)))
    residual = {k: totals[k].astype(np.int64) - starter[k] for k in FIELDS}
    return {"gsis_id": pid, "starter": starter, "unpriced_residual": residual,
            "state": "RESEARCH_ONLY_QB_WORKLOAD"}
