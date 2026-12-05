"""Player O/U stats must be whole numbers; counts may not be negative (yardage may).
Each rejection case graded W on main ccb3c4d0 before this repair."""
import math, os, sys, unittest
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from sportsedge.grading.settlement import SettlementInputError, settle

EV = {"sport": "NFL", "status": "final", "event_id": "e", "home_score": 27, "away_score": 24}


def go(market, side, line, **stats):
    s = {"sport": "NFL", "event_id": "e", "price": -110, "period": "FG",
         "market": market, "side": side, "line": line, "player_id": "P1"}
    return settle(s, EV, {"P1": dict(participated=True, **stats)})


class PlayerStatValidation(unittest.TestCase):
    def test_bad_values_rejected(self):
        for market, col, v, side, line in [
                ("receptions", "receptions", -3, "under", 4.5),
                ("receptions", "receptions", 4.6, "over", 4.5),
                ("rec_yds", "receiving_yards", 55.5, "over", 55),
                ("pts", "points", True, "under", 1.5),
                ("rush_att", "carries", "7.5", "over", 6.5),
                ("pass_tds", "passing_tds", -1, "under", 0.5)]:
            with self.subTest(market=market, v=v):
                with self.assertRaisesRegex(SettlementInputError, "BAD_PLAYER_STAT:" + col):
                    go(market, side, line, **{col: v})

    def test_negative_yardage_still_grades(self):
        self.assertEqual(go("rush_yds", "under", 0.5, rushing_yards=-4).result, "W")
        self.assertEqual(go("rush_rec_yds", "over", 20.5, rushing_yards=-2,
                            receiving_yards=25).result, "W")

    def test_valid_counts_and_missing(self):
        self.assertEqual(go("receptions", "over", 4.5, receptions=5).result, "W")
        self.assertEqual(go("pts", "over", 11.5, points="12").result, "W")
        self.assertEqual(go("receptions", "over", 4.5, receptions=None).reason, "PLAYER_STAT_MISSING")
        self.assertEqual(go("receptions", "over", 4.5).reason, "PLAYER_STAT_MISSING")


if __name__ == "__main__":
    unittest.main()
