"""Synthetic tests only."""
import csv, os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tt_consistency as C

HDR = ["player", "team", "game", "market", "line", "over_price", "under_price", "capture_time_ct"]


def cap(rows):
    f = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, newline="")
    w = csv.writer(f); w.writerow(HDR)
    for r in rows:
        w.writerow(r)
    f.close()
    return f.name


class TT(unittest.TestCase):
    def test_consistent_and_swapped(self):
        g = "Away U @ Home U"
        ok = cap([["", "", g, "Spread", "-10.5", "-110", "-110", ""], ["", "", g, "Total", "150.5", "-110", "-110", ""],
                  ["", "Home U", g, "Team Total", "80.5", "-110", "-110", ""],
                  ["", "Away U", g, "Team Total", "69.5", "-110", "-110", ""]])
        self.assertEqual(C.classify(ok), {"CONSISTENT": 2, "GAMES_WITH_SWAP": 0})
        sw = cap([["", "", g, "Spread", "-10.5", "-110", "-110", ""], ["", "", g, "Total", "150.5", "-110", "-110", ""],
                  ["", "Away U", g, "Team Total", "80.5", "-110", "-110", ""],
                  ["", "Home U", g, "Team Total", "69.5", "-110", "-110", ""]])
        self.assertEqual(C.classify(sw), {"TT_FITS_OTHER_SIDE": 2, "GAMES_WITH_SWAP": 1})


    def test_spread_sign_flip_between_captures(self):
        g = "Away U @ Home U"
        m = cap([["", "", g, "Spread", "-6.5", "-110", "-110", ""]])
        c = cap([["", "", g, "Spread", "+5.5", "-110", "-110", ""]])
        self.assertEqual(C.spread_sign_flips(m, c), {"FLIPPED": 1})
        self.assertEqual(C.spread_sign_flips(m, m), {"SAME_SIGN": 1})


if __name__ == "__main__":
    unittest.main()
