"""Synthetic tests only."""
import csv, os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(__file__))
import dk_census as D

HDR = ["player", "team", "game", "market", "line", "over_price", "under_price", "capture_time_ct"]


def write(d, name, rs):
    p = os.path.join(d, name)
    with open(p, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(HDR)
        for r in rs:
            w.writerow(r)
    return p


class Devig(unittest.TestCase):
    def test_methods_agree_on_symmetric_and_sum_to_one(self):
        p = D.implied(-110)
        for m in D.METHODS:
            self.assertAlmostEqual(D.devig(p, p, m), 0.5, places=9)
        p1, p2 = D.implied(-250), D.implied(+200)
        for m in D.METHODS:
            q1, q2 = D.devig(p1, p2, m), D.devig(p2, p1, m)
            self.assertAlmostEqual(q1 + q2, 1, places=6, msg=m)

    def test_power_and_shin_shade_favourite_less_than_additive_on_longshots(self):
        p1, p2 = D.implied(-1000), D.implied(+600)
        mult, add = D.devig(p1, p2, "multiplicative"), D.devig(p1, p2, "additive")
        self.assertGreater(add, mult)        # additive takes the margin evenly, so the favourite keeps more
        self.assertNotAlmostEqual(D.devig(p1, p2, "power"), mult, places=4)

    def test_price_validation(self):
        self.assertEqual(D.price("+150"), 150)
        for bad in ("0", "50", "", "abc", "-99", "inf"):
            self.assertIsNone(D.price(bad), bad)


class Files(unittest.TestCase):
    def test_sensitivity_counts_unpriced(self):
        with tempfile.TemporaryDirectory() as d:
            p = write(d, "a.csv", [["", "", "A @ B", "Total", "140.5", "-110", "-110", "x"],
                                   ["", "", "A @ B", "Total", "141.5", "", "-110", "x"],
                                   ["", "", "A @ B", "Total", "142.5", "+100", "+100", "x"]])
            r = D.devig_sensitivity([p])["Total"]
            self.assertEqual(r["overround"]["n"], 1)
            self.assertEqual(r["unpriced_or_no_margin"], 2)

    def test_ladder_monotonic_and_interp(self):
        rs = [["", "", "G", "Total", "140.5", "-110", "-110", "x"],
              ["", "", "G", "Alt Total", "138.5", "-150", "+125", "x"],
              ["", "", "G", "Alt Total", "142.5", "+125", "-150", "x"],
              ["", "", "G", "Alt Total", "144.5", "+160", "-200", "x"]]
        with tempfile.TemporaryDirectory() as d:
            r = D.ladders([write(d, "a.csv", rs)])
            self.assertEqual((r["ladders"], r["monotonicity_violations"]), (1, 0))
            self.assertAlmostEqual(r["main_minus_ladder_interp_signed_median_pp"], 0.0, places=1)
            bad = rs[:3] + [["", "", "G", "Alt Total", "144.5", "-200", "+160", "x"]]
            self.assertEqual(D.ladders([write(d, "b.csv", bad)])["monotonicity_violations"], 1)

    def test_early_close_tt_comovement(self):
        e = [["", "", "G", "Total", "140.5", "-110", "-110", "x"],
             ["", "H", "G", "Team Total", "72.5", "-110", "-110", "x"],
             ["", "A", "G", "Team Total", "68.5", "-110", "-110", "x"]]
        c = [["", "", "G", "Total", "143.5", "-110", "-110", "x"],
             ["", "H", "G", "Team Total", "72.5", "-120", "+100", "x"],
             ["", "A", "G", "Team Total", "68.5", "-110", "-110", "x"]]
        with tempfile.TemporaryDirectory() as d:
            r = D.early_close(write(d, "e.csv", e), write(d, "c.csv", c))
        self.assertEqual(r["Total"]["line_moved"], 1)
        self.assertEqual(r["team_totals_vs_game_total"]["tt_sum_unchanged"], 1)
        self.assertEqual(r["Team Total"]["same_line_abs_nv_prob_move_pp"]["n"], 2)


if __name__ == "__main__":
    unittest.main()
