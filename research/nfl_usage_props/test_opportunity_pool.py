"""Synthetic invariants for the research-only shared opportunity layer."""
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from opportunity_pool import PoolError, allocate  # noqa: E402

A, B, Q, X = ("00-0000001", "00-0000002", "00-0000003", "00-0000004")
ROLES = {A: "RB", B: "RB", Q: "QB"}
VOLUMES = {"car": 26.0, "att": 30.0, "tgt": 30.0}


def stat(pid, week, *, car=0, att=0, tgt=0, club="AAA", cap_car=20, cap_att=30):
    return {"pid": pid, "season": 2026, "week": week, "game_id": f"2026_{week:02d}_{club}",
            "team": club, "car": car, "att": att, "tgt": tgt, "t_car": cap_car, "t_att": cap_att}


PAST = [
    stat(A, 1, car=20, tgt=5), stat(Q, 1, att=30),
    stat(B, 2, car=20, tgt=5), stat(Q, 2, att=30),
]


def run(data=PAST, **kw):
    args = dict(team="AAA", target=(2026, 3), roster_roles=ROLES, inactive_ids=(),
                totals=VOLUMES, decay=1.0)
    return allocate(data, **(args | kw))


def test_disjoint_weeks_share_one_team_denominator():
    result = run()
    assert result["players"][A]["car"] == result["players"][B]["car"] == 13
    assert result["players"][Q]["att"] == 30
    assert result["residual"]["tgt"] == 25
    for k, v in VOLUMES.items():
        assert math.isclose(sum(x[k] for x in result["players"].values()) + result["residual"][k], v)


def test_causality_temporal_team_and_residual():
    seen = PAST + [stat(X, 2, club="BBB", car=20), stat(A, 3, car=2000), stat(B, 4, car=2000)]
    assert run(seen) == run()
    excluded = run(roster_roles={A: "RB", Q: "QB"})
    assert excluded["residual"]["car"] == 13
    assert excluded["players"][A]["car"] == 13


def test_confirmed_inactive_pool_moves_only_to_supported_active_peers():
    held = run(inactive_ids=(A,))
    assert held["players"][A] == {"car": 0.0, "att": 0.0, "tgt": 0.0}
    assert held["players"][B]["car"] == 26
    assert held["players"][B]["tgt"] == 5
    assert held["residual"]["tgt"] == 25
    assert held["players"][Q]["att"] == 30


@pytest.mark.parametrize("kw, code", [
    ({"inactive_ids": (Q,)}, "QB_HOLD"),
    ({"inactive_ids": (A, B)}, "NO_ELIGIBLE_ROLE_PEER"),
    ({"inactive_ids": (X,)}, "ROSTER_ID_UNVERIFIED"),
    ({"totals": {"car": 26, "att": 30, "tgt": 31}}, "TARGETS_EXCEED_ATTEMPTS"),
])
def test_invalid_or_unsupported_redistribution_holds(kw, code):
    with pytest.raises(PoolError, match=code):
        run(**kw)


def test_duplicate_and_inconsistent_denominator_hold_instead_of_reweighting():
    with pytest.raises(PoolError, match="DUPLICATE_PLAYER_GAME"):
        run(PAST + [PAST[0]])
    with pytest.raises(PoolError, match="TEAM_TOTAL_MISMATCH"):
        run(PAST + [stat(X, 2, cap_car=21)])
    with pytest.raises(PoolError, match="TEAM_TOTAL_EXCEEDED"):
        run(PAST + [stat(X, 2, car=1)])
