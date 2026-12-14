"""Synthetic chronology and opponent-rating integration tests (no prices)."""
import hashlib
import json

import pytest

from models.cfb import cfb_pit_training as T

ASOF="2026-11-15T17:00:00Z"
OLD="2026-11-13T17:00:00Z"
PUB="2026-11-13T21:00:00Z"


def raw(x):
    return json.dumps(x,sort_keys=True).encode()


def digest(x):
    return hashlib.sha256(x).hexdigest()


def inputs(specs):
    games,records,artifacts=[],[],{}
    for event,home,away,hp,ap,seen in specs:
        g={"season":2026,"event_id":event,"home_id":home,"away_id":away,"kickoff_utc":OLD,"neutral":False}
        games.append(g)
        d=raw({**g,"home_points":hp,"away_points":ap,"status":"FINAL"})
        tag=digest(d)
        artifacts[tag]=d
        records.append({"season":2026,"event_id":event,"kind":"results","source":"reviewed archive",
                        "authenticity":"REVIEWED_ORIGINAL","identity_verified":True,"sha256":tag,
                        "published_utc":PUB,"observed_utc":seen})
    return {"schema":1,"games":games,"evidence":records},artifacts


def build(doc,art,**kwargs):
    p=raw(doc)
    return T.snapshot(p,digest(p),art,as_of=ASOF,**kwargs)


def test_strict_utc_training_window_and_holdout_exclusion():
    doc,art=inputs([("ok","a","b",25,16,PUB),
                    ("equal","a","b",140,0,ASOF),
                    ("future","a","b",0,140,"2026-11-15T17:00:00.000001Z"),
                    ("excluded","a","b",99,0,PUB)])
    s=build(doc,art,exclude={(2026,"excluded")})
    assert [x["event_id"] for x in s["rows"]]==["ok"]
    assert s["coverage"]["held"]=={"RESULT_NOT_AVAILABLE_BEFORE_FIT":2,"HELD_OUT_EVENT":1}


def test_repin_cannot_bind_wrong_home_or_unreviewed_score():
    d,a=inputs([("x","a","b",25,16,PUB)])
    h=d["evidence"][0]["sha256"]
    a[h]=raw({**json.loads(a[h]),"home_id":"b","away_id":"a"})
    assert build(d,a)["coverage"]["held"]=={"RESULT_BYTES_MISSING_OR_CHANGED":1}
    new=digest(a[h]); a[new]=a.pop(h); d["evidence"][0]["sha256"]=new
    assert build(d,a)["coverage"]["held"]=={"RESULT_EVENT_OR_TEAM_BINDING_MISMATCH":1}
    d["evidence"][0]["authenticity"]="RENDERED_ONLY"
    assert build(d,a)["coverage"]["held"]=={"RENDERED_ONLY":1}


def test_existing_opponent_adjusted_engine_consumes_only_admitted_results():
    specs=[("a","team1","team2",31,10,PUB),("b","team2","team3",27,13,PUB),
           ("c","team3","team1",10,27,PUB)]
    d,a=inputs(specs)
    m=raw(d)
    x=T.fit_ratings(m,digest(m),a,as_of=ASOF,min_games=3)
    assert x["status"]=="FIT_RESEARCH_ONLY" and x["fitted_games"]==3
    assert set(x["ratings"])=={"team1","team2","team3"}
    assert x["ratings"]["team1"]["off"] > x["ratings"]["team3"]["off"]
    d,a=inputs(specs + [("late","team1","team3",0,140,ASOF)])
    m=raw(d)
    y=T.fit_ratings(m,digest(m),a,as_of=ASOF,min_games=3)
    assert x["ratings"]==y["ratings"]
    assert T.fit_ratings(m,digest(m),a,as_of=ASOF)["status"]=="HELD_INSUFFICIENT_GAMES"


def test_observation_only_result_is_unavailable_until_observed():
    d,a=inputs([("x","a","b",25,16,PUB)])
    d["evidence"][0].update(published_utc=None,clock_basis="POSTGAME_OBSERVATION_UPPER_BOUND")
    assert len(build(d,a)["rows"])==1
    d["evidence"][0]["observed_utc"]=ASOF
    assert build(d,a)["coverage"]["held"]=={"RESULT_NOT_AVAILABLE_BEFORE_FIT":1}


def test_schema_and_manifest_pin_fail_closed():
    with pytest.raises(ValueError,match="TRAINING_MANIFEST_PIN_MISMATCH"):
        T.snapshot(b"{}", "a"*64, {}, as_of=ASOF)
