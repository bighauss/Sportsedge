"""Publisher-format snapshots; fixtures never claim historical availability."""
from hashlib import sha256
import json

import pytest

from models.cfb import cfb_sportsdataverse as S, cfb_pit_training as T

OBS="2026-12-14T17:10:00Z"
G=(b"game_id,season,game_date,neutral_site,home_id,away_id,status,home_score,away_score,"
   b"home_winner,away_winner\n")
F=b"league,season,team_id,team_id_source,subdivision_id,sources_agree\n"
TEAMS=F+b"cfb,2025,221,espn,cfb:fbs,true\ncfb,2025,52,espn,cfb:fbs,true\ncfb,2025,38,espn,cfb:fcs,true\n"


def digest(b):
    return sha256(b).hexdigest()


def review(g,t):
    return json.dumps({"schema":1,"season":2025,"games_sha256":digest(g),"groups_sha256":digest(t),
                       "games_observed_utc":OBS,"groups_observed_utc":OBS,"source_review":"REVIEWED_ORIGINAL"}).encode()


def convert(g,t=TEAMS):
    r=review(g,t)
    return S.normalize(r,digest(r),g,t)


def test_exact_crosswalk_and_no_historical_availability_assumption():
    b=convert(G+b"401,2025,2025-09-10T22:00Z,true,221,52,STATUS_FINAL,28,14,true,false\n")
    assert b["coverage"]["accepted_rows"]==1
    m,a=b["manifest"],b["payloads"]
    s=T.snapshot(m,digest(m),a,as_of="2025-09-11T23:00:00Z")
    assert s["coverage"]["admitted"]==0
    r=T.snapshot(m,digest(m),a,as_of="2026-12-14T17:10:00.000001Z")["rows"][0]
    assert (r["event_id"],r["home_id"],r["away_id"],r["neutral"])==("espn:401","espn:221","espn:52",True)


def test_conflicts_hold_every_affected_input():
    b=convert(G+b"401,2025,2025-09-10T22:00Z,true,221,52,STATUS_FINAL,28,14,true,false\n"
              b"401,2025,2025-09-10T22:00Z,true,221,52,STATUS_FINAL,29,14,true,false\n"
              b"402,2025,2025-09-11T22:00Z,false,221,38,STATUS_FINAL,28,14,true,false\n"
              b"403,2025,2025-09-12T22:00Z,false,221,52,STATUS_FINAL,28,14,false,true\n")
    assert b["coverage"]["reasons"]=={"DUPLICATE_GAME":2,"OUTSIDE_REVIEWED_FBS_PAIR":1,"FINAL_WINNER_CONFLICT":1}


def test_integrity_mismatch_and_no_unverified_subdivision():
    games=G+b"401,2025,2025-09-10T22:00Z,true,221,52,STATUS_FINAL,28,14,true,false\n"
    r=review(games,TEAMS)
    with pytest.raises(ValueError,match="SOURCE_BYTES_MISMATCH"):
        S.normalize(r,digest(r),games+b"\n",TEAMS)
    b=convert(games,TEAMS.replace(b"52,espn,cfb:fbs,true",b"52,espn,cfb:fbs,"))
    assert b["coverage"]["accepted_rows"]==0
