"""P1 (#57): the NFL RUN IT console card must not show unvalidated stars or Kelly unit sizes."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_it_card as R

ROW = dict(play="X Over 50.5 rec_yds", kind="Prop", price=-110, p_model=0.56, p_market_nv=0.5,
           raw_ev=0.069, blended_ev=0.0145, stars=4, conf="Medium", size_u=1.25, group="X")

class NoUnvalidatedTiers(unittest.TestCase):
    def test_line_hides_stars_and_units(self):
        line = R.format_play_line(dict(ROW))
        self.assertNotIn("4*", line)
        self.assertNotIn("1.25u", line)
        self.assertIn("tier=unvalidated", line)
        self.assertIn("PAPER 0u", line)

    def test_internal_fields_preserved(self):
        x = dict(ROW); R.format_play_line(x)
        self.assertEqual((x["stars"], x["size_u"]), (4, 1.25))

class NoSizedTotal(unittest.TestCase):
    def test_summary_hides_unit_total(self):
        line = R.format_summary_line({"A": 21.0, "B": 24.0, "total": 45.0}, 7)
        self.assertIn("plays 7", line)
        self.assertIn("PAPER 0u", line)
        self.assertNotRegex(line, r"sized total \d")

if __name__ == "__main__":
    unittest.main()
