import pytest

from research.nfl_usage_props import inactive_allocation as A


S = A.Share
BASE = (S("00-0031234", "WR", "INACTIVE", (4, 0, 2, 0)),
        S("00-0031235", "WR", "ACTIVE", (2, 0, 1, 0)),
        S("00-0031236", "TE", "ACTIVE", (6, 0, 3, 0)))
POOL = (20, 0, 10, 0)
START = "2026-12-21T01:15:00Z"
CUTOFF = "2026-12-21T01:05:00Z"
OBS = "2026-12-21T00:00:00Z"
IDS = {s.player_id for s in BASE}


def run(rows=BASE, pool=POOL, ids=IDS, observed=OBS):
    return A.allocate(rows, pool, expected_ids=ids, observed_utc=observed,
                      cutoff_utc=CUTOFF, kickoff_utc=START)


def test_inactive_work_only_moves_to_confirmed_current_roles():
    r = run()
    assert r.allocations == {"00-0031234": (0, 0, 0, 0),
                             "00-0031235": (3, 0, 1.5, 0),
                             "00-0031236": (9, 0, 4.5, 0)}
    assert r.baseline_residual == (8, 0, 4, 0)
    assert r.unallocated_removed == (0, 0, 0, 0)


def test_no_positive_recipient_does_not_invent_workload():
    r = run(BASE[:1], ids={BASE[0].player_id})
    assert r.allocations[BASE[0].player_id] == (0, 0, 0, 0)
    assert r.baseline_residual == (16, 0, 8, 0)
    assert r.unallocated_removed == (4, 0, 2, 0)


def test_no_inactives_is_identity():
    rows = BASE[1:]
    r = run(rows, ids={s.player_id for s in rows})
    assert r.allocations == {s.player_id: s.counts for s in rows}


@pytest.mark.parametrize(("rows", "pool", "ids", "observed", "why"), [
    (BASE+BASE[:1], POOL, IDS, OBS, "DUPLICATE_PLAYER"),
    (BASE[1:], POOL, IDS, OBS, "ROSTER_CENSUS_MISMATCH"),
    (BASE, (11, 0, 10, 0), IDS, OBS, "OVERALLOCATED_BASELINE"),
    (BASE, POOL, IDS, CUTOFF, "INVALID_PREGAME_ORDERING"),
    (BASE, POOL, IDS, START, "INVALID_PREGAME_ORDERING"),
    ((S(BASE[0].player_id, "QB", "INACTIVE", BASE[0].counts),)+BASE[1:],
     POOL, IDS, OBS, "INACTIVE_QB"),
    ((S(BASE[0].player_id, "WR", "UNKNOWN", BASE[0].counts),)+BASE[1:],
     POOL, IDS, OBS, "STATUS_UNVERIFIED"),
    ((S(BASE[0].player_id, "K", "ACTIVE", BASE[0].counts),)+BASE[1:],
     POOL, IDS, OBS, "ROLE_MISMATCH"),
    ((S(BASE[0].player_id, "WR", "INACTIVE", (2, 0, 2, 0)),
      S(BASE[1].player_id, "TE", "ACTIVE", (1, 0, 1, 0)),
      S(BASE[2].player_id, "WR", "ACTIVE", (10, 0, 0, 0))),
      POOL, IDS, OBS, "RED_ZONE_EXCEEDS_CHANNEL"),
])
def test_rejects_partial_or_invalid_evidence(rows, pool, ids, observed, why):
    with pytest.raises(ValueError, match=why):
        run(rows, pool, ids, observed)
