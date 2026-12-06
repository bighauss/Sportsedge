"""P1 (#57): the markets.py console must not show unvalidated book_ev stars."""
import io, os, sys, unittest
from contextlib import redirect_stdout
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import markets

ROW = {"rank": 1, "stars": 5, "market": "pass_yds", "subject": "QB A", "side": "over",
       "line": 250.5, "price": -110, "ev_raw": 0.08, "ev_blended": 0.07}


class BookConsoleUnrated(unittest.TestCase):
    def test_line_hides_stars(self):
        line = markets.format_book_row(dict(ROW))
        self.assertIn("UNRATED", line)
        self.assertNotIn(" 5 pass_yds", line)
        self.assertTrue(line.startswith("1 UNRATED pass_yds"))

    def test_ev_and_price_kept(self):
        line = markets.format_book_row(dict(ROW))
        for s in ("-110", "EV raw 0.08", "blend 0.07", "250.5"):
            self.assertIn(s, line)

    def test_row_not_mutated(self):
        r = dict(ROW)
        markets.format_book_row(r)
        self.assertEqual(r["stars"], 5)


if __name__ == "__main__":
    unittest.main()
