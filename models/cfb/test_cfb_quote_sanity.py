"""Main-quote admission for the CFB runner (parity with CBB main_quote_sanity). PAPER / 0u.

An intake price that is not valid American odds (|price| < 100, 0, text), or a pair whose
no-vig sum is impossible, must be withheld with a named reason, never priced and never crash
the run. Never looks at the model.
"""
import copy, datetime as dt, os, sys, unittest
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import cfb_run_it as R  # noqa: E402
from test_cfb_run_it import INTAKE, fixture  # noqa: E402


def go(**michigan):
    intake = copy.deepcopy(INTAKE)
    intake["lines"][0].update(michigan)          # UCLA @ Michigan
    cap = fixture()
    return R.run(intake, cap, dt.datetime.fromisoformat("2026-11-21T15:00:00+00:00"), lambda *_: cap["_weather"])


def mich(card, market):
    return [r for r in card if r["game"] == "UCLA @ Michigan" and r["market"] == market]


class CfbQuoteSanity(unittest.TestCase):
    def test_baseline_fixture_prices_spread_and_total(self):
        card, _, wh, _ = go()
        self.assertFalse([w for _, w in wh if w.startswith(("INVALID_PRICE", "NOVIG_SUM"))])

    def test_non_american_price_withheld_not_priced(self):
        card, _, wh, _ = go(spreadHomeOdds=-50)
        self.assertFalse(mich(card, "Spread"))
        self.assertIn(("UCLA @ Michigan", "Spread: INVALID_PRICE: quote price not valid American odds"), wh)

    def test_zero_price_does_not_crash_run(self):
        card, _, wh, _ = go(overOdds=0)
        self.assertFalse(mich(card, "Total"))
        self.assertIn(("UCLA @ Michigan", "Total: INVALID_PRICE: quote price not valid American odds"), wh)

    def test_impossible_pair_withheld(self):
        card, _, wh, _ = go(overOdds=300, underOdds=300)     # no-vig sum 0.5
        self.assertFalse(mich(card, "Total"))
        self.assertTrue(any(w.startswith("Total: NOVIG_SUM_OUT_OF_RANGE") for g, w in wh if g == "UCLA @ Michigan"))

    def test_other_markets_of_game_still_priced(self):
        card, _, wh, _ = go(overOdds=0)
        base, _, _, _ = go()
        self.assertEqual(len(mich(card, "Spread")), len(mich(base, "Spread")))

    def test_check_pure(self):
        self.assertIsNone(R.quote_sanity(-110, -110))
        self.assertIsNone(R.quote_sanity("+150", "-180"))
        for a, b in ((-50, -110), (0, -110), ("x", -110), (None, -110), (100.5, -110)):
            self.assertTrue(R.quote_sanity(a, b).startswith("INVALID_PRICE"), (a, b))
        self.assertTrue(R.quote_sanity(300, 300).startswith("NOVIG_SUM_OUT_OF_RANGE"))
        self.assertTrue(R.quote_sanity(-10000, -110).startswith("IMPLAUSIBLE_PRICE_MAGNITUDE"))


class CfbDuplicateIntakeGame(unittest.TestCase):
    """A game listed twice in the intake (same or conflicting quotes) is withheld whole, never priced twice."""

    def run_with(self, change):
        intake = copy.deepcopy(INTAKE)
        dup = copy.deepcopy(intake["lines"][0]); dup.update(change); intake["lines"].append(dup)
        cap = fixture()
        return R.run(intake, cap, dt.datetime.fromisoformat("2026-11-21T15:00:00+00:00"), lambda *_: cap["_weather"])

    def test_conflicting_duplicate_withheld(self):
        card, projs, wh, _ = self.run_with({"spread": 4.5})
        self.assertFalse(mich(card, "Total") + mich(card, "Spread"))
        self.assertEqual([w for g, w in wh if w.startswith("DUPLICATE_INTAKE_GAME")],
                         ["DUPLICATE_INTAKE_GAME: 2 intake lines for one game"] * 2)
        self.assertNotIn("Michigan", [p["home"] for p in projs])

    def test_identical_duplicate_also_withheld(self):
        card, _, wh, _ = self.run_with({})
        self.assertFalse([r for r in card if r["game"] == "UCLA @ Michigan"])

    def test_other_games_unaffected(self):
        _, _, wh, _ = self.run_with({"spread": 4.5})
        # LSU @ Tennessee is priced since the Dec 19 2026 owner ruling; only its own TT gaps remain.
        self.assertIn(("LSU @ Tenness ee", "Tennessee team total: no line in intake"), wh)
        self.assertFalse([w for w in wh if w[0] == "LSU @ Tenness ee" and "DUPLICATE" in w[1]])


if __name__ == "__main__":
    unittest.main()
