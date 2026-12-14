from copy import deepcopy

from models.cfb import cfb_evidence_registry as R

PRE="2026-11-14T16:00:00Z"
FREEZE="2026-11-14T17:00:00Z"
KO="2026-11-14T18:00:00Z"
POST="2026-11-14T22:00:00Z"


def game(eid="g1"):
    return {"season":2026,"event_id":eid,"kickoff_utc":KO,"freeze_utc":FREEZE}


def record(kind, eid="g1", **extra):
    ts = POST if kind in ("results","player_drives") else PRE
    return {"season":2026,"event_id":eid,"kind":kind,"authenticity":"REVIEWED_ORIGINAL",
            "source":"source-a","sha256":"a"*64,"published_utc":ts,"observed_utc":ts,
            "identity_verified":True,**extra}


def census(records, games=None, *, complete=False):
    return R.census(games or [game()],records, complete_seasons={2026} if complete else set())


def test_odds_not_a_dependency_for_results_training_or_score_accuracy():
    out=census([record("results"),record("metrics"),record("forecast",model_sha256=R.FROZEN_SHA),
                record("player_drives")],complete=True)["seasons"][2026]
    assert out["purposes"]["results_training"]["eligible"]==1
    assert out["purposes"]["feature_validation"]["eligible"]==1
    assert out["purposes"]["score_accuracy"]["eligible"]==1
    assert out["purposes"]["simulation_development"]["eligible"]==1
    assert out["purposes"]["market_accuracy"]["eligible"]==0
    assert out["datasets"]["dk_quotes"]["missing"]==1


def test_rendered_duplicate_late_records_and_incomplete_boards_have_separate_holds():
    data=[record("results"),record("forecast",model_sha256=R.FROZEN_SHA),
          record("dk_quotes",source="DraftKings",exact_pairs_verified=True,complete=False)]
    out=census(data)["seasons"][2026]
    assert out["purposes"]["market_accuracy"]["eligible"]==1
    assert out["purposes"]["full_board_benchmark"]["eligible"]==0
    assert out["seasonwide_coverage_known"] is False
    changed=deepcopy(data)
    changed[-1]["authenticity"]="RENDERED_ONLY"
    changed += [record("metrics"),record("metrics"),
                record("weather",observed_utc="2026-11-14T17:00:00.000001Z")]
    new=census(changed)["seasons"][2026]
    assert new["datasets"]["dk_quotes"]["held_reasons"]=={"RENDERED_ONLY":1}
    assert new["datasets"]["weather"]["held_reasons"]=={"POST_FREEZE":1}
    assert new["datasets"]["metrics"]["held_reasons"]=={"AMBIGUOUS_EVIDENCE":1}


def test_full_board_requires_frozen_version_and_whole_quoteboard():
    d=[record("results"),record("forecast",model_sha256="b"*64),
       record("dk_quotes",source="DK",exact_pairs_verified=True,complete=True)]
    a=census(d)["seasons"][2026]
    assert a["purposes"]["score_accuracy"]["eligible"]==1
    assert a["purposes"]["full_board_benchmark"]["eligible"]==0
    d[1]["model_sha256"]=R.FROZEN_SHA
    b=census(d)["seasons"][2026]
    assert b["purposes"]["full_board_benchmark"]["eligible"]==1


def test_unbound_rows_do_not_expand_denominator():
    d=census([record("results",eid="orphan")],games=[game("g1"),game("g2")])
    assert d["unbound_records"]==1
    assert d["seasons"][2026]["known_games"]==2
    assert d["seasons"][2026]["datasets"]["results"]["missing"]==2


def test_verified_postgame_observation_is_a_conservative_training_bound_only():
    r=record("results",published_utc=None,clock_basis="POSTGAME_OBSERVATION_UPPER_BOUND")
    m=record("metrics",published_utc=None,clock_basis="POSTGAME_OBSERVATION_UPPER_BOUND")
    d=census([r,m])["seasons"][2026]
    assert d["datasets"]["results"]["eligible"]==1
    assert d["datasets"]["metrics"]["held_reasons"]=={"TIMESTAMP_NOT_VERIFIED":1}
    assert census([{**r,"observed_utc":PRE}])["seasons"][2026]["datasets"]["results"][
        "held_reasons"]=={"NOT_POSTGAME":1}
