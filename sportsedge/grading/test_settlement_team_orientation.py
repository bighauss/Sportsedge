"""Home/away orientation identity (#57 P0 grading).

A card whose home/away orientation is reversed vs the results feed (seen Dec 5:
Villanova @ Saint Joseph's) must never grade side=home against the wrong team.
Synthetic fixtures only.
"""
import pytest

from sportsedge.grading.settlement import SettlementInputError, settle


def _ev(**kw):
    ev = {"sport": "CBB", "event_id": "e1", "status": "final",
          "home_team": "Saint Joseph's", "away_team": "Villanova",
          "home_score": 70, "away_score": 60}
    ev.update(kw)
    return ev


def _sel(**kw):
    s = {"sport": "CBB", "event_id": "e1", "market": "moneyline", "side": "home",
         "price": -150, "home_team": "Saint Joseph's", "away_team": "Villanova"}
    s.update(kw)
    return s


def test_matching_orientation_grades():
    assert settle(_sel(), _ev()).result == "W"


def test_case_and_whitespace_insensitive():
    assert settle(_sel(home_team=" saint joseph's "), _ev()).result == "W"


def test_reversed_orientation_refused():
    with pytest.raises(SettlementInputError, match="HOME_AWAY_ORIENTATION_REVERSED"):
        settle(_sel(home_team="Villanova", away_team="Saint Joseph's"), _ev())


def test_reversed_refused_even_when_not_final():
    with pytest.raises(SettlementInputError, match="HOME_AWAY_ORIENTATION_REVERSED"):
        settle(_sel(home_team="Villanova", away_team="Saint Joseph's"),
               _ev(status="in_progress"))


def test_other_team_refused():
    with pytest.raises(SettlementInputError, match="TEAM_IDENTITY_MISMATCH"):
        settle(_sel(away_team="Temple"), _ev())


def test_event_without_teams_refused_when_selection_states_them():
    ev = _ev()
    del ev["home_team"], ev["away_team"]
    with pytest.raises(SettlementInputError, match="EVENT_TEAMS_REQUIRED"):
        settle(_sel(), ev)


def test_half_stated_selection_refused():
    s = _sel()
    del s["away_team"]
    with pytest.raises(SettlementInputError, match="SELECTION_TEAMS_INCOMPLETE"):
        settle(s, _ev())


def test_selection_without_teams_unchanged():
    s = _sel()
    del s["home_team"], s["away_team"]
    assert settle(s, _ev()).result == "W"
