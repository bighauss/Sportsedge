"""Malformed selections fail closed before outcome lookup (never VOID / retryable UNGRADED).
Synthetic fixtures only; PAPER / 0u / NON_COUNTED."""
import pytest
from sportsedge.grading.settlement import settle, SettlementInputError

EV = {"sport": "NFL", "event_id": "e1", "status": "final", "home_score": 24, "away_score": 17}
DNP = {"p1": {"participated": False, "team": "KC"}}


def sel(**kw):
    base = {"sport": "NFL", "event_id": "e1", "price": -110, "player_id": "p1"}
    base.update(kw)
    return base


@pytest.mark.parametrize("bad", [
    dict(market="rush_yds", side="home", line=50.5),
    dict(market="rush_yds", side="over"),
    dict(market="anytime_td", side="over"),
])
def test_bad_player_selection_with_dnp_raises_not_void(bad):
    with pytest.raises(SettlementInputError):
        settle(sel(**bad), EV, DNP)


def test_bad_player_selection_without_box_raises():
    with pytest.raises(SettlementInputError):
        settle(sel(market="rush_yds", side="under"), EV, None)


@pytest.mark.parametrize("bad", [
    dict(market="total", side="home", line=44.5, period="Q1"),
    dict(market="spread", side="over", line=-3.5, period="H1"),
    dict(market="spread", side="home", period="Q2"),
    dict(market="team_total", side="over", line=10.5, period="Q1"),
    dict(market="moneyline", side="home", ways=3, period="H1"),
    dict(market="parlay", side="home", period="Q1"),
])
def test_bad_game_selection_without_period_scores_raises(bad):
    with pytest.raises(SettlementInputError):
        settle(sel(**bad), EV)


def test_valid_selections_unchanged():
    assert settle(sel(market="rush_yds", side="over", line=50.5), EV, DNP).result == "VOID"
    assert settle(sel(market="anytime_td", side="yes"), EV, DNP).result == "VOID"
    r = settle(sel(market="total", side="over", line=10.5, period="Q1"), EV)
    assert (r.result, r.reason) == ("UNGRADED", "PERIOD_SCORES_UNAVAILABLE")
    assert settle(sel(market="spread", side="home", line=-3.5), EV).result == "W"
    assert settle(sel(market="moneyline", side="away"), EV).result == "L"
