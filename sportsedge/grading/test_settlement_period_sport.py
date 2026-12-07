"""A football-only period on a CBB selection is malformed whether or not period
scores are present; it must never fall through to UNGRADED (re-gradable)."""
import unittest

from sportsedge.grading.settlement import SettlementInputError, settle


def _ev(periods):
    ev = {"sport": "CBB", "event_id": "e1", "status": "final",
          "home_score": 70, "away_score": 65}
    if periods:
        ev.update(home_periods=[35, 35], away_periods=[30, 35])
    return ev


def _sel(period):
    return {"sport": "CBB", "event_id": "e1", "market": "total", "period": period,
            "side": "over", "line": 60.5, "price": -110}


class PeriodSportValidation(unittest.TestCase):
    def test_cbb_quarter_refused_without_period_scores(self):
        with self.assertRaisesRegex(SettlementInputError, "PERIOD_NOT_PLAYED_IN_SPORT"):
            settle(_sel("Q1"), _ev(periods=False))

    def test_cbb_quarter_refused_with_period_scores(self):
        with self.assertRaisesRegex(SettlementInputError, "PERIOD_NOT_PLAYED_IN_SPORT"):
            settle(_sel("Q3"), _ev(periods=True))

    def test_cbb_half_without_scores_still_ungraded(self):
        r = settle(_sel("H1"), _ev(periods=False))
        self.assertEqual((r.result, r.reason), ("UNGRADED", "PERIOD_SCORES_UNAVAILABLE"))

    def test_cbb_fg_without_period_scores_grades(self):
        r = settle(_sel("FG"), _ev(periods=False))
        self.assertEqual(r.result, "W")


if __name__ == "__main__":
    unittest.main()
