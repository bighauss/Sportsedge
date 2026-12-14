import pytest

from models.cfb.cfb_drive_evidence import audit
from models.cfb.test_cfb_sportsdataverse import G, convert, digest

OBS = "2026-12-14T17:20:00Z"
T = "2026-12-14T17:20:01Z"
HEAD = b"game_id,season,drive_id,team_id,result,is_score,start_period,end_period,start_clock,end_clock,offensive_plays\n"
HOME = b"401,2025,4011,221,TD,true,1,1,15:00,12:33,8\n"
AWAY = b"401,2025,4012,52,FG,true,1,1,12:33,8:22,7\n"


def run(raw=HEAD + HOME + AWAY, cutoff=T, score=7, expected=None):
    b = convert(G + f"401,2025,2025-09-10T22:00Z,true,221,52,STATUS_FINAL,{score},3,true,false\n".encode())
    m = b["manifest"]
    return audit(m, digest(m), b["payloads"], raw, expected or digest(raw),
                 drives_observed_utc=OBS, as_of=cutoff, season=2025)


def test_admitted_after_observation_only():
    assert run(cutoff=OBS)["coverage"]["accepted_games"] == 0
    r = run()
    assert r["coverage"]["accepted_games"] == 1
    assert r["games"][0]["home"]["scoring_drives"] == 1
    assert r["games"][0]["home"]["offensive_plays"] == 8
    assert r["source_authenticated"] is False


def test_no_guesstimated_points_or_duplicate_drives():
    cases = [
        (HEAD + HOME + AWAY + AWAY, 7, "DUPLICATE_DRIVE_ID"),
        (HEAD + HOME + AWAY, 10, "FINAL_OUTSIDE_DRIVE_SCORE_BOUNDS"),
        (HEAD + HOME.replace(b",TD,", b",INT TD,") + AWAY, 7, "UNCLASSIFIED_DRIVE_RESULT"),
        (HEAD + HOME + AWAY.replace(b",52,", b",99,"), 7, "DRIVE_TEAM_OR_SEASON_MISMATCH"),
        (HEAD + HOME + AWAY.replace(b",true,1,1,", b",true,5,5,"), 7, "OVERTIME_DRIVE"),
    ]
    for raw, score, reason in cases:
        assert run(raw, score=score)["coverage"]["held"] == {reason: 1}
    with pytest.raises(ValueError, match="SOURCE_BYTES_MISMATCH"):
        run(expected="0"*64)


def test_terminal_clock_missing_is_censored_not_a_possession():
    tail = b"401,2025,4013,221,END OF GAME,false,4,,, ,0\n"
    a = run(HEAD + HOME + AWAY + tail)
    assert a["coverage"]["accepted_games"] == 1
    assert a["games"][0]["home"]["drives"] == 1
    assert a["games"][0]["home"]["censored"] == 1
