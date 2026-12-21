import os
import shutil
import tempfile
import unittest

from ledger import prop_boxscore_regrade as R

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(HERE, "fixtures", "nflverse_stats_player_2026_w10_props_20261115.csv")
FIXTURE_SHA = "339ac2f372dccb0e29ce4f2e2693c1b223d49cad9f5a8ff1a77a62c92a9c5626"


class RegradeTests(unittest.TestCase):
    def setUp(self):
        self.index = R.load_rows(FIXTURE, FIXTURE_SHA)

    def test_real_boxscore_grades(self):
        got = {g["label"]: (g["outcome"], g["actual"])
               for g in (R.grade(p, self.index) for p in R.PROPS_20261115)}
        self.assertEqual(got, {
            "Beck 180+ pass yds": ("LOSS", 108.0),
            "Mendoza 190+ pass yds": ("LOSS", 143.0),
            "Allgeier 36+ rush yds": ("LOSS", 14.0),
            "McBride 60+ rec yds": ("LOSS", 37.0),
        })

    def test_tampered_source_rejected(self):
        d = tempfile.mkdtemp()
        try:
            p = os.path.join(d, "x.csv")
            shutil.copy(FIXTURE, p)
            with open(p, "a") as fh:
                fh.write("\n")
            with self.assertRaisesRegex(R.RegradeError, "SOURCE_SHA256_MISMATCH"):
                R.load_rows(p, FIXTURE_SHA)
        finally:
            shutil.rmtree(d)

    def test_missing_row_is_ungraded_not_loss(self):
        prop = dict(R.PROPS_20261115[0], game_id="2026_11_ARI_KC")
        g = R.grade(prop, self.index)
        self.assertEqual(g["outcome"], "UNGRADED_NO_STAT_ROW")
        self.assertEqual(g["research_pnl_units"], 0.0)

    def test_push_and_sides(self):
        self.assertEqual(R.settle_value(60.0, "over", 60.0), "PUSH")
        self.assertEqual(R.settle_value(61.0, "under", 60.5), "LOSS")
        self.assertEqual(R.settle_value(60.0, "under", 60.5), "WIN")
        self.assertEqual(R.research_pnl("PUSH", -110), 0.0)
        self.assertEqual(R.research_pnl("WIN", 101), 1.01)

    def test_nan_stat_is_ungraded_on_both_sides(self):
        prop = dict(R.PROPS_20261115[0])
        index = {(prop["player_id"], prop["game_id"]): {"passing_yards": "NaN"}}
        for side in ("over", "under"):
            got = R.grade(dict(prop, side=side), index)
            self.assertEqual(got["outcome"], "UNGRADED_MISSING_STAT")
            self.assertEqual(got["research_pnl_units"], 0.0)
        self.assertEqual(R.settle_value(40.0, "over", float("nan")), "UNGRADED_MISSING_LINE")
        self.assertEqual(R.settle_value(float("inf"), "under", 60.5), "UNGRADED_MISSING_STAT")
        self.assertEqual(R.settle_value(True, "over", 0.5), "UNGRADED_MISSING_STAT")

    def test_unsupported_stat_fails_closed(self):
        with self.assertRaises(R.RegradeError):
            R.grade(dict(R.PROPS_20261115[0], stat="anytime_td"), self.index)


if __name__ == "__main__":
    unittest.main()
