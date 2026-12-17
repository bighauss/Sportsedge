"""TD scorer markets count fumble-recovery and defensive TDs (nflverse columns), never passing TDs.

Real case shape: a WR recovers a teammate's fumble in the end zone; nflverse records it as
fumble_recovery_tds=1 with rushing_tds=receiving_tds=0. 15 skill-player weeks in 2019-2026
nflverse data look like this; counting only rushing/receiving/return TDs graded them wrong.
"""
from sportsedge.grading.settlement import nflverse_players, settle

EV = {"sport": "NFL", "event_id": "g1", "status": "final", "home_score": 27, "away_score": 24}


def _row(**kw):
    r = {"season": 2026, "week": 15, "player_id": "p1", "recent_team": "ATL",
         "passing_tds": "0", "rushing_tds": "0", "receiving_tds": "0", "special_teams_tds": "0",
         "fumble_recovery_tds": "0", "def_tds": "0"}
    r.update(kw)
    return r


def _g(market, side, **kw):
    box = nflverse_players([_row(**kw)], 2026, 15)
    return settle({"sport": "NFL", "event_id": "g1", "price": 150, "player_id": "p1",
                   "market": market, "side": side}, EV, box)


def test_fumble_recovery_td_wins_anytime_yes_and_loses_no():
    assert _g("anytime_td", "yes", fumble_recovery_tds="1").result == "W"
    assert _g("anytime_td", "no", fumble_recovery_tds="1").result == "L"


def test_defensive_td_counts():
    assert _g("anytime_td", "yes", def_tds="1").result == "W"


def test_passing_tds_still_never_count():
    assert _g("anytime_td", "yes", passing_tds="3").result == "L"


def test_receiving_plus_fumble_recovery_is_two():
    g = _g("td_2plus", "yes", receiving_tds="1", fumble_recovery_tds="1")
    assert (g.result, g.graded_value) == ("W", 2)


def test_overlap_that_decides_2plus_is_ungraded():
    # one fumble-return TD may be credited as both fumble_recovery_tds and def_tds
    g = _g("td_2plus", "yes", fumble_recovery_tds="1", def_tds="1")
    assert (g.result, g.reason) == ("UNGRADED", "TD_COUNT_AMBIGUOUS")
    assert _g("anytime_td", "yes", fumble_recovery_tds="1", def_tds="1").result == "W"


def test_overlap_that_cannot_decide_still_grades():
    assert _g("td_2plus", "yes", rushing_tds="2", fumble_recovery_tds="1", def_tds="1").result == "W"
    assert _g("td_3plus", "yes", fumble_recovery_tds="1", def_tds="1").result == "L"


def test_missing_new_category_is_ungraded_not_zero():
    for k in ("fumble_recovery_tds", "def_tds"):
        g = _g("anytime_td", "no", **{k: "NA"})
        assert (g.result, g.reason) == ("UNGRADED", "TD_FIELDS_INCOMPLETE"), k
