"""CFB alternate-line guards and signs that could be broken unnoticed (mutation check, Dec 26 2026). Made-up prices."""
import os
import sys
import unittest
from statistics import NormalDist

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cfb_alt_lines as ALT  # noqa: E402
import cfb_run_it as R  # noqa: E402

N = NormalDist()
LINE = {"spread": -7, "spreadHomeOdds": -130, "spreadAwayOdds": 110, "overUnder": 50.5, "overOdds": -110, "underOdds": -110}
PROJ = {"home": "Michigan", "away": "UCLA", "game": {"id": 7}, "margin": 9.0, "total": 52.0}


def nv(a, b):
    imp = lambda o: 100 / (o + 100) if o > 0 else -o / (100 - o)
    return imp(a) / (imp(a) + imp(b))


class OffMain(unittest.TestCase):
    def test_gap_by_hand_for_a_juiced_main_line(self):
        sd = 16.0
        for line, thr in ((-3.5, None), (-3, 3)):             # home -3.5 wins above 3.5; home -3 wins from 4, pushes on 3
            center = 7 + sd * N.inv_cdf(nv(-130, 110))
            up = 1 - N.cdf((3.5 - center) / sd)
            if thr:
                push = N.cdf((3.5 - center) / sd) - N.cdf((2.5 - center) / sd)
                up /= 1 - push
            got = ALT.off_main("spread", line, -160, 135, (-7, -130, 110), sd)
            self.assertAlmostEqual(got, abs(nv(-160, 135) - up), places=12)
        center = 50.5 + sd * N.inv_cdf(nv(-120, 100))
        want = abs(nv(-200, 170) - (1 - N.cdf((44.5 - center) / sd)))
        self.assertAlmostEqual(ALT.off_main("total", 44.5, -200, 170, (50.5, -120, 100), sd), want, places=12)

    def test_the_bound_is_fifteen_points(self):
        self.assertEqual(ALT.MAX_OFF_MAIN, 0.15)


class Rows(unittest.TestCase):
    def price(self, **kw):
        return ALT.price_alts(PROJ, {**LINE, **kw}, R.quote_sanity)

    def test_away_row_has_the_opposite_line_and_projection(self):
        rows, refused = self.price(altSpreads=[[-3.5, -160, 135]])
        self.assertEqual(refused, [])
        home, away = rows
        self.assertEqual((home["pick"], home["line"], home["odds"], home["proj"]), ("Michigan -3.5", -3.5, -160, 9.0))
        self.assertEqual((away["pick"], away["line"], away["odds"], away["proj"]), ("UCLA +3.5", 3.5, 135, -9.0))
        self.assertAlmostEqual(home["p_model"] + away["p_model"], 1.0)

    def test_a_game_without_ladders_gives_no_rows_and_no_reasons(self):
        self.assertEqual(self.price(), ([], []))
        self.assertEqual(self.price(altSpreads=[], altTotals=None, overUnder=None), ([], []))

    def test_a_ladder_that_is_not_a_list_is_one_named_reason(self):
        for bad in ({"-3.5": [-160, 135]}, "x", 5):
            rows, refused = self.price(altSpreads=bad)
            self.assertEqual((rows, refused), ([], ["Alt Spread: ALT_BAD_QUOTE: ladder is not a list"]))

    def test_no_main_line_prices_nothing_for_that_ladder_only(self):
        rows, refused = self.price(spreadHomeOdds=None, altSpreads=[[-3.5, -160, 135]], altTotals=[[44.5, -190, 160]])
        self.assertEqual({r["market"] for r in rows}, {"Alt Total"})
        self.assertEqual(refused, ["Alt Spread: ALT_NO_MAIN_LINE: no admitted main line to orient the ladder"])


if __name__ == "__main__":
    unittest.main()
