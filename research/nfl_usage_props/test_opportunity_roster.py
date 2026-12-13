import pytest
from research.nfl_usage_props import opportunity_roster as R

HEADER = b"season,week,team,game_type,status,position,gsis_id,full_name\n"
W14 = (
    b"2026,14,BUF,REG,ACT,WR,00-0000001,A. Player Jr.\n"
    b"2026,14,GB,REG,ACT,WR,00-0000002,A Player\n"
    b"2026,14,GB,REG,ACT,QB,00-0000003,B Player\n"
    b"2026,13,BUF,REG,ACT,WR,00-0000004,C Player\n"
    b"2026,14,GB,REG,DEV,WR,00-0000005,D Player\n"
)


def roster(raw=W14):
    return R.parse_week(HEADER + raw, season=2026, week=14, teams=("BUF", "GB"))


def test_exact_week_active_list_not_gameday_clearance():
    r, c = roster()
    assert set(r["BUF"]) == {"00-0000001"}
    assert set(r["GB"]) == {"00-0000002", "00-0000003"}
    assert c["GB"]["not_active_roster"] == 1
    with pytest.raises(R.PoolError, match="NO_VERIFIED_OFFICIAL_INACTIVES"):
        R.bind_inactives(r, None)
    with pytest.raises(R.PoolError, match="OFFICIAL_INACTIVE_TEAM_COVERAGE"):
        R.bind_inactives(r, [("A Player", "BUF", "WR")])
    o = R.bind_inactives(r, [("A Player", "BUF", "WR"), ("Other Player", "GB", "DL")])
    assert o["BUF"]["inactive_ids"] == ("00-0000001",)
    assert o["GB"]["inactive_ids"] == ()


def test_official_role_mismatch_and_qb_hold_are_not_cleared():
    r, _ = roster()
    for item in [("A Player", "GB", "TE"), ("Unknown", "GB", "WR")]:
        with pytest.raises(R.PoolError, match="OFFICIAL_SKILL_PLAYER_ID_UNRESOLVED"):
            R.bind_inactives(r, [item, ("Other Player", "BUF", "DL")])
    with pytest.raises(R.PoolError, match="QB_HOLD"):
        R.bind_inactives(r, [("B Player", "GB", "QB"), ("Other Player", "BUF", "DL")])


def test_same_gsis_on_opposing_teams_and_name_collision_fail_closed():
    extra = b"2026,14,BUF,REG,ACT,RB,00-0000002,Other\n"
    with pytest.raises(R.PoolError, match="ROSTER_DUPLICATE_ACTIVE_ID"):
        roster(W14 + extra)
    r, _ = roster(W14 + b"2026,14,BUF,REG,ACT,WR,00-0000006,A Player\n")
    with pytest.raises(R.PoolError, match="OFFICIAL_SKILL_PLAYER_ID_UNRESOLVED"):
        R.bind_inactives(r, [("A Player", "BUF", "WR"), ("Other Player", "GB", "DL")])


def test_kickoff_and_missing_current_week_require_hold(tmp_path):
    url = R.W.catalog([2026])
    raw = (b"game_id,season,week,game_type,gameday,gametime,away_team,home_team\n"
           b"2026_14_BUF_GB,2026,14,REG,2026-12-13,20:20,BUF,GB\n")
    R.W.capture("schedules", raw, "2026-12-13T17:00:00Z", url["schedules"], tmp_path)
    with pytest.raises(R.PoolError, match="ROSTER_FIXTURE_STARTED"):
        R.for_fixture(tmp_path, game_id="2026_14_BUF_GB", freeze_utc="2026-12-14T01:20:00Z")
    R.W.capture("rosters_weekly_2026", HEADER + W14.replace(b",14,", b",13,"),
                "2026-12-13T17:05:00Z", url["rosters_weekly_2026"], tmp_path)
    with pytest.raises(R.PoolError, match="ROSTER_WEEK_TEAM_MISSING"):
        R.for_fixture(tmp_path, game_id="2026_14_BUF_GB", freeze_utc="2026-12-14T01:19:59Z")
