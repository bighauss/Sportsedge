import math, os, sys, unittest
sys.path.insert(0, os.path.dirname(__file__))
import scan as S


def row(market, line, a=-110, b=-110, period="FG", home="H"):
    return dict(home=home, away="A", period=period, market=market, line=str(line),
                price_a=str(a), price_b=str(b), tip_utc="t")


BASE = [row("SPREAD", -7), row("TOTAL", 147)]     # implies home 77, away 70


class Scan(unittest.TestCase):
    def test_consistent_board_has_no_gap_and_no_positive_side(self):
        r = S.scan(BASE + [row("TT_HOME", 77), row("TT_AWAY", 70)], .47, .55)["FG team totals from FG lines"]
        self.assertEqual((r["quotes"], r["max_abs_gap_pts"], r["sides_ev_above"]["0.0"]), (2, 0.0, 0))

    def test_planted_mispricing_is_found_on_one_side_only(self):
        # The scan must be able to say yes, or its zeros mean nothing.
        r = S.scan(BASE + [row("TT_HOME", 73)], .47, .55)["FG team totals from FG lines"]
        self.assertEqual((r["mean_gap_pts"], r["sides_ev_above"]["0.05"]), (-4.0, 1))

    def test_home_away_orientation(self):
        r = S.scan(BASE + [row("TT_HOME", 70), row("TT_AWAY", 77)], .47, .55)["FG team totals from FG lines"]
        self.assertEqual((r["mean_gap_pts"], r["max_abs_gap_pts"]), (0.0, 7.0))

    def test_first_half_share(self):
        r = S.scan([row("SPREAD", -10), row("TOTAL", 150), row("SPREAD", -5, period="1H"),
                    row("TOTAL", 75, period="1H")], .5, .5)
        self.assertEqual(r["1H total from FG total"]["max_abs_gap_pts"], 0.0)
        self.assertEqual(r["1H spread from FG spread"]["max_abs_gap_pts"], 0.0)

    def test_missing_main_line_is_not_scored_and_duplicates_fail(self):
        self.assertEqual(S.scan([row("TOTAL", 147), row("TT_HOME", 60)], .5, .5), {})
        with self.assertRaisesRegex(ValueError, "DUPLICATE_BOARD_ROW"):
            S.scan(BASE + [row("TOTAL", 150)], .5, .5)

    def test_wrong_price_order_or_sport_refused(self):
        with self.assertRaisesRegex(ValueError, "PRICE_A_MUST_BE_THE_OVER"):
            S.scan(BASE + [dict(row("TT_HOME", 77), order="under_over")], .5, .5)
        with self.assertRaisesRegex(ValueError, "NOT_A_CBB_ROW"):
            S.scan([dict(r, sport="NFL") for r in BASE], .5, .5)

    def test_recentring_removes_a_constant_shift(self):
        g = [dict(r, home=h) for h in "AB" for r in BASE + [row("TT_HOME", 73)]]
        r = S.scan(g, .47, .55)["FG team totals from FG lines"]
        self.assertEqual((r["sides_ev_above"]["0.05"], r["sides_ev_above_recentred"]["0.0"]), (2, 0))


if __name__ == "__main__":
    unittest.main()
