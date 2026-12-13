"""nflverse_players team filter must match team codes exactly (LA is not LAC)."""
import pytest

from sportsedge.grading.settlement import SettlementInputError, nflverse_players

ROWS = [
    {"season": 2024, "week": 1, "player_id": "00-RAMS", "recent_team": "LA", "receptions": 5},
    {"season": 2024, "week": 1, "player_id": "00-CHGR", "recent_team": "LAC", "receptions": 3},
]


def test_string_team_is_exact_not_substring():
    box = nflverse_players(ROWS, 2024, 1, team="LAC")
    assert set(box) == {"00-CHGR"}


def test_collection_of_teams_still_supported():
    assert set(nflverse_players(ROWS, 2024, 1, team={"LA", "LAC"})) == {"00-RAMS", "00-CHGR"}
    assert set(nflverse_players(ROWS, 2024, 1, team=["LA"])) == {"00-RAMS"}


def test_empty_team_string_rejected():
    with pytest.raises(SettlementInputError):
        nflverse_players(ROWS, 2024, 1, team="")
