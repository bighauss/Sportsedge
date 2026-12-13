"""Negative over/under lines are data errors and must fail closed (#57 P0 grading).

A total/team-total/player O/U count can never be below zero, so "Over -0.5" would
always grade W. Such a row is a column swap or sign error (e.g. a spread line in the
total column) and must raise, never settle."""
import pytest
from sportsedge.grading.settlement import settle, SettlementInputError

EV = {"sport": "NFL", "event_id": "e1", "status": "final", "home_score": 24, "away_score": 22}
BOX = {"p1": {"participated": True, "team": "PIT", "receptions": 0}}


def sel(**kw):
    d = {"sport": "NFL", "event_id": "e1", "price": -110}
    d.update(kw)
    return d


@pytest.mark.parametrize("s", [
    sel(market="total", side="over", line=-3.5),
    sel(market="total", side="under", line=-0.5),
    sel(market="team_total", team="away", side="over", line=-7),
    sel(market="receptions", player_id="p1", side="over", line=-0.5),
])
def test_negative_ou_line_raises(s):
    with pytest.raises(SettlementInputError, match="NEGATIVE_OU_LINE"):
        settle(s, EV, BOX)


@pytest.mark.parametrize("s,res", [
    (sel(market="receptions", player_id="p1", side="over", line=0.5), "L"),
    (sel(market="receptions", player_id="p1", side="under", line=0), "P"),
    (sel(market="spread", side="away", line=-3.5), "L"),   # negative spreads stay legal
    (sel(market="total", side="over", line=45.5), "W"),
])
def test_zero_and_positive_ou_and_negative_spread_unchanged(s, res):
    assert settle(s, EV, BOX).result == res
