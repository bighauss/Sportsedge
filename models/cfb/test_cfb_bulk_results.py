"""Bulk provider-schema and training chronology regressions."""
import json
from datetime import datetime,timedelta
from hashlib import sha256

import pytest

from models.cfb import cfb_bulk_results as B, cfb_pit_training as T

OBS="2026-12-14T17:00:00Z"


def raw(x):
    return json.dumps(x,sort_keys=True).encode()


def hash_(x):
    return sha256(x).hexdigest()


def row(i,**extra):
    return dict({"id":40000+i,"season":2026,"homeId":21,"awayId":52,
                 "homeTeam":"Alpha","awayTeam":"Beta","homeClassification":"fbs","awayClassification":"fbs",
                 "startDate":(datetime(2026,8,5,17)+timedelta(days=i)).isoformat()+"Z","startTimeTBD":False,"completed":True,
                 "neutralSite":False,"homePoints":31,"awayPoints":24}, **extra)


def feed(rows):
    games,teams = raw(rows),raw([{"id":21,"school":"Alpha"},{"id":52,"school":"Beta"}])
    spec=raw({"schema":1,"season":2026,"provider":"collegefootballdata.com",
              "games_sha256":hash_(games),"teams_sha256":hash_(teams),
              "games_observed_utc":OBS,"teams_observed_utc":OBS,"source_review":"REVIEWED_ORIGINAL"})
    return spec,games,teams


def ingest(rows):
    spec,games,teams=feed(rows)
    return B.normalize(spec,hash_(spec),games,teams)


def test_bulk_fits_only_after_retained_observation_and_uses_stable_ids():
    b=ingest([row(i) for i in range(60)])
    assert b["coverage"]=={"input_rows":60,"accepted_rows":60,"held_rows":0,"reasons":{}}
    m,p=b["manifest"],b["payloads"]
    assert T.snapshot(m,hash_(m),p,as_of=OBS)["coverage"]["admitted"]==0
    result=T.fit_ratings(m,hash_(m),p,as_of="2026-12-14T17:00:00.000001Z")
    assert result["fitted_games"]==60 and set(result["ratings"])=={"cfbd-team:21","cfbd-team:52"}
    doc=json.loads(m)
    assert doc["games"][0]["event_id"]=="cfbd:2026:40000"
    assert doc["evidence"][0]["upstream_sha256"]==b["games_sha256"]


def test_duplicate_and_bad_provider_rows_never_enter_fit():
    b=ingest([row(2),row(2,homePoints=42),row(3,awayTeam="Gamma"),
              row(4,neutralSite=None),row(5,startTimeTBD=True),row(6,awayClassification="fcs"),
              row(7,startDate=OBS),row(8,completed=False),row(9),row(10,season=2025)])
    assert b["coverage"]["accepted_rows"]==1
    assert b["coverage"]["reasons"]=={
        "DUPLICATE_GAME_ID":2,"TEAM_ID_OR_NAME_MISMATCH":1,"VENUE_FLAG_UNVERIFIED":1,
        "KICKOFF_UNVERIFIED":1,"OUTSIDE_FBS_VS_FBS":1,"NOT_POSTGAME_OBSERVATION":1,
        "NOT_FINAL":1,"WRONG_SEASON":1}


def test_review_manifest_and_originals_must_match():
    spec,games,teams=feed([row(1)])
    with pytest.raises(ValueError,match="SOURCE_BYTES_MISMATCH"):
        B.normalize(spec,hash_(spec),games+b" ",teams)
    m=json.loads(spec);m["source_review"]="UNREVIEWED";s=raw(m)
    with pytest.raises(ValueError,match="SOURCE_REVIEW_REQUIRED"):
        B.normalize(s,hash_(s),games,teams)
