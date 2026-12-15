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


def timed(home, away=AWAY.rstrip() + b",4:11\n"):
    return HEAD.rstrip() + b",time_elapsed\n" + home + away


@pytest.mark.parametrize("home", [
    b"401,2025,4011,221,TD,true,1,1,15:00,,8,2:27\n",
    b"401,2025,4011,221,TD,true,1,1,,12:33,8,2:27\n",
])
def test_recovers_one_blank_clock_from_same_period_elapsed(home):
    report = run(timed(home))
    assert report["coverage"]["accepted_games"] == 1
    assert report["games"][0]["home"]["recovered_clocks"] == 1
    assert not report["games"][0]["away"].get("recovered_clocks")


@pytest.mark.parametrize("clocks", [
    b"1,1,,,8,2:27",
    b"1,1,bad,12:33,8,2:27",
    b"1,1,1:00,,8,2:27",
    b"1,1,,14:33,8,2:27",
    b"1,2,1:00,,8,2:27",
    b"1,1,15:00,,8,2:99",
    b"1,1,15:00,,8,0:00",
])
def test_does_not_guess_unrecoverable_clocks(clocks):
    report = run(timed(b"401,2025,4011,221,TD,true," + clocks + b"\n"))
    assert report["coverage"]["held"] == {"INVALID_DRIVE_CLOCK": 1}


def test_nonoffensive_score_candidates_never_turn_into_possession_points():
    intake = HEAD + HOME + AWAY + (
        b"401,2025,4013,221,INT TD,true,2,2,10:00,9:45,1\n"
        b"401,2025,4014,52,PUNT RETURN TD,false,2,2,9:45,9:31,1\n"
        b"401,2025,4015,221,SF,true,2,2,9:31,9:20,1\n"
        b"401,2025,4016,52,FUMBLE TD,true,2,2,9:20,9:05,1\n"
    )
    report = run(intake)
    labels = report["non_offensive_score_evidence"]
    assert report["coverage"]["accepted_games"] == 0
    assert report["coverage"]["held"] == {"UNCLASSIFIED_DRIVE_RESULT": 1}
    assert report["games"] == []
    assert labels["provenance"] == "ESPN_SAME_SOURCE_LABEL_ONLY"
    assert labels["counts"] == {
        "DEFENSIVE_TD_CANDIDATE": 1, "SPECIAL_TEAMS_TD_CANDIDATE": 1,
        "SAFETY_DIRECTION_UNVERIFIED": 1, "AMBIGUOUS_NON_OFFENSIVE_SCORE": 1,
    }
    assert [r["drive_id"] for r in labels["candidates"]] == ["4013", "4014", "4015", "4016"]
    assert all(r["scoring_team_id"] is None for r in labels["candidates"])


def test_unbound_duplicate_and_future_score_labels_are_not_candidates():
    known = b"401,2025,4013,221,SF,true,2,2,10:00,9:45,1\n"
    wrong_team = known.replace(b",4013,221,", b",4014,999,")
    unbound = known.replace(b"401,2025,4013,", b"900,2025,9003,")
    bad_flag = known.replace(b",4013,221,SF,true,", b",4015,221,SF,maybe,")
    report = run(HEAD + HOME + AWAY + known + known + wrong_team + unbound + bad_flag)
    assert report["non_offensive_score_evidence"]["candidates"] == []
    assert report["non_offensive_score_evidence"]["binding_holds"] == {
        "DUPLICATE_DRIVE_ID": 2, "DRIVE_TEAM_OR_SEASON_MISMATCH": 1, "INVALID_SCORE_FLAG": 1}
    assert run(HEAD + HOME + AWAY + known, cutoff=OBS)["non_offensive_score_evidence"]["candidates"] == []
