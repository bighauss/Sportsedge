"""Player O/U stats must be valid box-score values before a prop is graded (#57 P0 grading).

Before this fix settle() accepted any finite number: receptions=-1 graded an under as a WIN,
attempts=3.5 graded, yards=50.5 graded. Malformed box values now raise (fail closed)."""
import os, sys, unittest
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from sportsedge.grading.settlement import SettlementInputError, settle

EV = {"sport": "NFL", "status": "final", "event_id": "nfl:2026:W14:X@Y",
      "home_score": 20, "away_score": 17}


def sel(**kw):
    return dict({"sport": "NFL", "event_id": EV["event_id"], "price": -110,
                 "player_id": "P1"}, **kw)


def box(**stats):
    return {"P1": dict({"participated": True}, **stats)}


class CountStatsMustBeNonNegativeIntegers(unittest.TestCase):
    def test_negative_receptions_rejected(self):
        with self.assertRaises(SettlementInputError):
            settle(sel(market="receptions", side="under", line=3.5), EV, box(receptions=-1))

    def test_fractional_attempts_rejected(self):
        with self.assertRaises(SettlementInputError):
            settle(sel(market="pass_att", side="over", line=3.0), EV, box(attempts=3.5))

    def test_negative_cbb_points_in_combo_rejected(self):
        ev = dict(EV, sport="CBB", event_id="cbb:1")
        s = sel(sport="CBB", event_id="cbb:1", market="pra", side="under", line=20.5)
        with self.assertRaises(SettlementInputError):
            settle(s, ev, box(points=12, rebounds=-2, assists=3))

    def test_boolean_count_rejected(self):
        with self.assertRaises(SettlementInputError):
            settle(sel(market="receptions", side="over", line=0.5), EV, box(receptions=True))


class YardsMustBeIntegers(unittest.TestCase):
    def test_fractional_yards_rejected(self):
        with self.assertRaises(SettlementInputError):
            settle(sel(market="rec_yds", side="over", line=50.0), EV, box(receiving_yards=50.5))

    def test_negative_yards_still_grade(self):
        g = settle(sel(market="rush_yds", side="under", line=0.5), EV, box(rushing_yards=-3))
        self.assertEqual(g.result, "W")
        self.assertEqual(g.graded_value, -3)


class ValidValuesUnchanged(unittest.TestCase):
    def test_numeric_strings_and_zero_still_grade(self):
        self.assertEqual(settle(sel(market="receptions", side="over", line=4.5), EV,
                                box(receptions="5")).result, "W")
        self.assertEqual(settle(sel(market="receptions", side="over", line=0.5), EV,
                                box(receptions=0)).result, "L")
        self.assertEqual(settle(sel(market="pass_att", side="over", line=30), EV,
                                box(attempts=30.0)).result, "P")

    def test_missing_or_unparseable_stat_stays_ungraded(self):
        for v in (None, "", "NA"):
            g = settle(sel(market="receptions", side="over", line=4.5), EV, box(receptions=v))
            self.assertEqual(g.result, "UNGRADED")
            self.assertEqual(g.reason, "PLAYER_STAT_MISSING")


if __name__ == "__main__":
    unittest.main()
