"""Quarter/odd lines must fail closed, never grade as a single W/L (#57 P0 grading)."""
import pytest
from sportsedge.grading.settlement import settle, SettlementInputError

EV = {"sport": "NFL", "event_id": "e1", "status": "final", "home_score": 24, "away_score": 22}
BOX = {"p1": {"participated": True, "team": "PIT", "receptions": 5}}


def sel(**kw):
    d = {"sport": "NFL", "event_id": "e1", "price": -110}
    d.update(kw)
    return d


@pytest.mark.parametrize("s", [
    sel(market="spread", side="home", line=-2.25),
    sel(market="spread", side="away", line=1.75),
    sel(market="total", side="over", line=45.3),
    sel(market="team_total", team="home", side="under", line=23.75),
    sel(market="receptions", player_id="p1", side="over", line=4.25),
])
def test_quarter_or_odd_line_raises(s):
    with pytest.raises(SettlementInputError, match="LINE_NOT_HALF_POINT_STEP"):
        settle(s, EV, BOX)


@pytest.mark.parametrize("s,res", [
    (sel(market="spread", side="home", line=-2), "P"),
    (sel(market="spread", side="home", line=-2.5), "L"),
    (sel(market="total", side="over", line=46), "P"),
    (sel(market="total", side="over", line=45.5), "W"),
    (sel(market="receptions", player_id="p1", side="over", line=4.5), "W"),
])
def test_whole_and_half_lines_unchanged(s, res):
    assert settle(s, EV, BOX).result == res
