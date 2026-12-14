import pytest

from models.cfb import cfb_ratings_audit as A
from models.cfb.test_cfb_sportsdataverse import G, convert


def sample():
    one=convert(G+b"401,2025,2025-09-10T22:00Z,true,221,52,STATUS_FINAL,28,14,true,false\n")
    two=convert(G+b"402,2025,2025-09-11T22:00Z,false,52,221,STATUS_FINAL,28,14,true,false\n")
    return one,two


def test_combine_is_order_independent_but_refuses_duplicate_game_identity():
    a,b=sample()
    assert A.combine([a,b])==A.combine([b,a])
    with pytest.raises(ValueError,match="DUPLICATE_CANONICAL_GAME"):
        A.combine([a,a])


def test_audit_schedule_uses_opponent_strength_and_preserves_games():
    snapshot={"snapshot_sha256":"x","rows":[{"season":2025,"event_id":"1","home_id":"a","away_id":"b"},
                   {"season":2025,"event_id":"2","home_id":"a","away_id":"c"}]}
    fit={"status":"FIT_RESEARCH_ONLY","snapshot_sha256":"x","fitted_games":2,
         "ratings":{"a":{"off":4,"dfn":2,"gp":2},"b":{"off":3,"dfn":1,"gp":1},
                    "c":{"off":-4,"dfn":-2,"gp":1}}}
    r=A.audit(snapshot,fit,min_team_games=2)
    assert r["game_counts_by_season"]=={2025:2}
    assert r["teams"]["a"]["opponent_mean_net"]==-1
    assert r["components"]==[3]
    assert r["low_coverage_teams"]==2
    assert not r["validation_performed"]
    with pytest.raises(ValueError,match="FIT_SNAPSHOT_MISMATCH"):
        A.audit(snapshot,{**fit,"fitted_games":3})


def test_unscoped_payload_cannot_go_in_combined_archive():
    a,b=sample()
    with pytest.raises(ValueError,match="PAYLOAD_CENSUS_MISMATCH"):
        A.combine([a,{**b,"payloads":{}}])


def test_old_observations_are_diagnosed_without_rewriting_fit_weights():
    rows=[{"season":2025,"event_id":"1","home_id":"a","away_id":"b",
           "kickoff_utc":"2025-09-12T23:00:00Z"}]
    fit={"status":"FIT_RESEARCH_ONLY","snapshot_sha256":"x","fitted_games":1,
         "as_of_utc":"2026-12-14T17:00:00Z",
         "ratings":{t:{"off":0.1,"dfn":0.2,"gp":1} for t in ("a","b")}}
    r=A.audit({"snapshot_sha256":"x","rows":rows},fit)
    assert r["fit_recency"]["all_games_weight_below_point_one"]
    assert r["fit_recency"]["max_game_weight"]<0.001
    assert fit["ratings"]["a"]["off"]==0.1
