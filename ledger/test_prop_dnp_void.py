import os
import unittest

from ledger import prop_boxscore_regrade as R

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(HERE, "fixtures", "nflverse_stats_player_2026_w10_props_20261115.csv")
FIXTURE_SHA = "339ac2f372dccb0e29ce4f2e2693c1b223d49cad9f5a8ff1a77a62c92a9c5626"
SRC = "https://example.invalid/official-inactives"  # synthetic test source

GHOST = {"label": "Ghost 40+ rec yds", "player_id": "00-9999999", "player": "Synthetic Player",
         "game_id": "2026_10_LA_ARI", "stat": "rec_yds", "side": "over", "line": 39.5, "american": -110}


def entry(**kw):
    e = {"game_id": "2026_10_LA_ARI", "player_id": "00-9999999", "status": "INACTIVE",
         "source": SRC, "captured_at": "2026-11-15T17:30:00-06:00"}
    e.update(kw)
    return e


class DnpVoidTests(unittest.TestCase):
    def setUp(self):
        self.index = R.load_rows(FIXTURE, FIXTURE_SHA)

    def test_listed_inactive_without_row_is_void(self):
        g = R.grade(GHOST, self.index, R.load_inactives([entry()]))
        self.assertEqual(g["outcome"], "VOID")
        self.assertEqual(g["research_pnl_units"], 0.0)
        self.assertEqual(g["void_source"], SRC)

    def test_unlisted_missing_row_stays_ungraded(self):
        g = R.grade(GHOST, self.index, R.load_inactives([]))
        self.assertEqual(g["outcome"], "UNGRADED_NO_STAT_ROW")

    def test_inactive_for_other_game_does_not_void(self):
        inact = R.load_inactives([entry(game_id="2026_10_SEA_LV")])
        self.assertEqual(R.grade(GHOST, self.index, inact)["outcome"], "UNGRADED_NO_STAT_ROW")

    def test_listed_inactive_with_stat_row_fails_closed(self):
        beck = R.PROPS_20261115[0]
        inact = R.load_inactives([entry(player_id=beck["player_id"], game_id=beck["game_id"])])
        with self.assertRaises(R.RegradeError):
            R.grade(beck, self.index, inact)

    def test_inactive_list_validation(self):
        for bad in (entry(source=""), entry(source="nfl.com"), entry(status="QUESTIONABLE"),
                    entry(captured_at="2026-11-15T17:30:00"), entry(captured_at="soon")):
            with self.assertRaises(R.RegradeError):
                R.load_inactives([bad])
        with self.assertRaises(R.RegradeError):
            R.load_inactives([entry(), entry()])

    def test_existing_grades_unchanged_with_empty_list(self):
        a = [R.grade(p, self.index) for p in R.PROPS_20261115]
        b = [R.grade(p, self.index, {}) for p in R.PROPS_20261115]
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()
