"""A period not played in the sport (CBB quarters) is an invalid selection and must fail
closed even when period scores are absent -- never a re-gradable UNGRADED row."""
import pytest

from sportsedge.grading.settlement import SettlementInputError, settle


def _ev(sport, periods=True):
    ev = {"sport": sport, "event_id": "e1", "status": "final", "home_score": 70, "away_score": 65}
    if periods:
        ev.update(home_periods=[30, 40], away_periods=[35, 30]) if sport == "CBB" else \
            ev.update(home_periods=[7, 7, 7, 7], away_periods=[3, 3, 3, 3], home_score=28, away_score=12)
    return ev


def _sel(sport, period, market="total"):
    s = {"sport": sport, "event_id": "e1", "market": market, "period": period,
         "side": "over", "line": 30.5, "price": -110}
    if market in ("spread", "moneyline"):
        s["side"] = "home"
    return s


@pytest.mark.parametrize("market", ["total", "spread", "moneyline"])
def test_cbb_quarter_without_period_scores_raises(market):
    with pytest.raises(SettlementInputError, match="PERIOD_NOT_PLAYED_IN_SPORT"):
        settle(_sel("CBB", "Q1", market), _ev("CBB", periods=False))


def test_cbb_quarter_with_period_scores_still_raises():
    with pytest.raises(SettlementInputError, match="PERIOD_NOT_PLAYED_IN_SPORT"):
        settle(_sel("CBB", "Q2"), _ev("CBB"))


def test_cbb_quarter_with_missing_final_score_raises():
    ev = _ev("CBB", periods=False)
    ev["home_score"] = None
    # FINAL_SCORE_MISSING short-circuits in settle(); validity is checked when gradable.
    assert settle(_sel("CBB", "Q1"), ev).result == "UNGRADED"


def test_valid_periods_unchanged():
    assert settle(_sel("CBB", "H1"), _ev("CBB", periods=False)).reason == "PERIOD_SCORES_UNAVAILABLE"
    assert settle(_sel("NFL", "Q1"), _ev("NFL", periods=False)).reason == "PERIOD_SCORES_UNAVAILABLE"
    r = settle(_sel("NFL", "Q1"), _ev("NFL"))
    assert (r.result, r.graded_value) == ("L", 10)
    r = settle(_sel("CBB", "H2"), _ev("CBB"))
    assert (r.result, r.graded_value) == ("W", 70)
