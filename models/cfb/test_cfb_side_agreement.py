"""A capture that lists one market from the other team's side is caught against DK's own other markets. PAPER / 0u.
Made-up prices. The Dec 5 2026 evening capture had this in 3 of 14 games (spread sign against its moneyline)."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cfb_run_it as R  # noqa: E402

GOOD = {"homeTeam": "H", "awayTeam": "A", "spread": -6.5, "spreadHomeOdds": -110, "spreadAwayOdds": -110,
        "homeMoneyline": -240, "awayMoneyline": 198, "h1Spread": -3.5, "h1HomeOdds": -110, "h1AwayOdds": -110,
        "overUnder": 50.5, "overOdds": -110, "underOdds": -110, "homeTT": 28.5, "homeTTOver": -110, "homeTTUnder": -110,
        "awayTT": 21.5, "awayTTOver": -110, "awayTTUnder": -110}


def refused(**k):
    out, why = R.admit_quotes(dict(GOOD, **k), "A @ H")
    gone = {m for m, a, b in R.QUOTE_PAIRS if out.get(a) is None and dict(GOOD, **k).get(a) is not None}
    assert {w.split(":")[0].replace("H TT", "{H} TT").replace("A TT", "{A} TT") for _, w in why} == gone     # every blank has its reason
    return gone


class Sides(unittest.TestCase):
    def test_agreeing_markets_are_admitted(self):
        self.assertEqual(refused(), set())
        self.assertEqual(refused(spread=6.5, h1Spread=3.5, homeMoneyline=198, awayMoneyline=-240, homeTT=21.5, awayTT=28.5), set())
        self.assertEqual(refused(spread=-1.5, h1Spread=.5, homeMoneyline=-104, awayMoneyline=-116, homeTT=25.5, awayTT=24.5), set())   # a near pick'em may disagree
        self.assertEqual(refused(spread=0, h1Spread=0, homeMoneyline=-110, awayMoneyline=-110, homeTT=25.5, awayTT=24.5), set())

    def test_spread_from_the_other_side(self):
        self.assertEqual(refused(spread=6.5), {"Spread", "ML", "1H Spread"})       # which one is wrong is unknown
        self.assertEqual(refused(spread=2.5, h1Spread=-1.5, homeMoneyline=-135, awayMoneyline=115, homeTT=25.5, awayTT=24.5), {"Spread", "ML", "1H Spread"})

    def test_dropped_digit(self):
        self.assertEqual(refused(spread=-65), {"Spread", "ML", "1H Spread"})

    def test_first_half_spread_from_the_other_side(self):
        self.assertEqual(refused(h1Spread=3.5), {"1H Spread"})
        self.assertEqual(refused(h1Spread=3.5, homeMoneyline=None, awayMoneyline=None), {"1H Spread"})

    def test_team_totals_swapped(self):
        self.assertEqual(refused(homeTT=21.5, awayTT=28.5), {"{H} TT", "{A} TT"})

    def test_a_refused_spread_takes_its_ladder_with_it(self):
        out, _ = R.admit_quotes(dict(GOOD, spread=6.5, altSpreads=[[9.5, -150, 125]]), "A @ H")
        proj = {"home": "H", "away": "A", "game": {"id": 1}, "margin": 3.0, "total": 50.0}
        rows, why = R.ALT.price_alts(proj, out, R.quote_sanity)
        self.assertEqual(rows, [])
        self.assertIn("ALT_NO_MAIN_LINE", why[0])


if __name__ == "__main__":
    unittest.main()
