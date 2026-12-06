import pytest

from sportsedge.grading.espn_name_map import espn_roster, normalize_name, resolve_player
from sportsedge.grading.settlement import SettlementInputError


def _ath(pid, name):
    return {"athlete": {"id": pid, "displayName": name}, "stats": []}


def _summary(home, away):
    return {"boxscore": {"players": [
        {"team": {"id": "1"}, "statistics": [{"name": "s", "keys": [], "athletes": home}]},
        {"team": {"id": "2"}, "statistics": [{"name": "s", "keys": [], "athletes": away}]},
    ]}}


def test_normalize_suffix_accent_punct():
    assert normalize_name("Michael Pittman Jr.") == "michael pittman"
    assert normalize_name("José  Ãlvarez III") == "jose alvarez"
    assert normalize_name("D'Andre Swift") == "dandre swift"
    assert normalize_name("A.J. Brown") == "aj brown"


def test_resolve_exact_same_team():
    r = espn_roster(_summary([_ath("10", "A.J. Brown")], [_ath("20", "Graham Ike")]))
    assert resolve_player("AJ Brown", "1", r) == ("RESOLVED", "10")
    assert resolve_player("Graham Ike", "2", r) == ("RESOLVED", "20")


def test_no_cross_team_or_fuzzy_fallback():
    r = espn_roster(_summary([_ath("10", "Graham Ike")], [_ath("20", "Tyler Bilodeau")]))
    assert resolve_player("Graham Ike", "2", r) == ("UNRESOLVED", None)
    assert resolve_player("Graham Ikee", "1", r) == ("UNRESOLVED", None)
    assert resolve_player("Ike", "1", r) == ("UNRESOLVED", None)


def test_same_name_same_team_is_ambiguous():
    r = espn_roster(_summary([_ath("10", "Chris Smith"), _ath("11", "Chris Smith Jr.")], []))
    assert resolve_player("Chris Smith", "1", r) == ("AMBIGUOUS", None)


def test_player_in_multiple_categories_dedups():
    s = _summary([_ath("10", "Kyle Pitts")], [])
    s["boxscore"]["players"][0]["statistics"].append({"name": "r", "keys": [], "athletes": [_ath("10", "Kyle Pitts")]})
    assert espn_roster(s) == [("10", "1", "kyle pitts")]


@pytest.mark.parametrize("bad", [None, {}, {"boxscore": {"players": []}}])
def test_missing_box_raises(bad):
    with pytest.raises(SettlementInputError):
        espn_roster(bad)


def test_conflicts_raise():
    with pytest.raises(SettlementInputError):
        espn_roster(_summary([_ath("10", "A B")], [_ath("10", "A B")]))
    with pytest.raises(SettlementInputError):
        espn_roster(_summary([_ath("", "A B")], []))
    with pytest.raises(SettlementInputError):
        resolve_player("A B", "", [])
    with pytest.raises(SettlementInputError):
        normalize_name("  .. ")
