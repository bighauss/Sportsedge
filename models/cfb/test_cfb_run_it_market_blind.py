"""P0 independent projections: the CFB runner's prop mean and p_model must not use the DK price.

Before this change the runner blended 30% of a market-implied mean (backed out of overOdds)
into the projected mean, so the 'model' probability moved with the sportsbook price."""
import copy, os, sys, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cfb_run_it as R
import sportsedge_cfb_model as M
from test_cfb_run_it import INTAKE, fixture

def prop_rows(over_odds):
    import datetime as dt
    intake = copy.deepcopy(INTAKE)
    for p in intake["props"]: p["overOdds"] = over_odds
    cap = fixture()
    _, _, _, context = R.run(intake, cap, dt.datetime.fromisoformat("2026-11-21T15:00:00+00:00"),
                             lambda *_: cap["_weather"])
    return [row for row in context["prop_coverage"] if "model_p_at_line" in row]


def setUpModule():
    # Prop-mechanics tests opt in; the owner rule (Dec 12 2026) refuses CFB props by default.
    R.PRICE_CFB_PROPS = True


def tearDownModule():
    R.PRICE_CFB_PROPS = False


class MarketBlindProps(unittest.TestCase):
    def test_mean_and_p_model_independent_of_price(self):
        a, b = prop_rows(-250), prop_rows(+250)
        self.assertEqual(len(a), 1)
        self.assertEqual(len(b), 1)
        self.assertAlmostEqual(a[0]["model_mean"], b[0]["model_mean"], places=9)
        self.assertAlmostEqual(a[0]["model_p_at_line"], b[0]["model_p_at_line"], places=9)
        self.assertNotAlmostEqual(a[0]["market_implied_p_with_vig"], b[0]["market_implied_p_with_vig"])

    def test_coverage_never_generates_blended_prop_ev(self):
        for row in prop_rows(100):
            self.assertFalse(row["selection_eligible"])
            self.assertNotIn("p_blend", row)
            self.assertNotIn("ev_blend", row)


class FrozenSelection(unittest.TestCase):
    def test_finalize_filters_and_ranks_by_ev_blend(self):
        mk = lambda sig, evr, evb: {"signal": sig, "ev_raw": evr, "ev_blend": evb, "market": "Prop x",
                                    "pick": sig, "game": "g"}
        rows = [mk("a", 0.50, -0.01), mk("b", 0.01, 0.05), mk("c", 0.02, 0.03)]
        orig = M.contradicts
        M.contradicts = lambda r: False
        try:
            keep = M.finalize(rows)
        finally:
            M.contradicts = orig
        # 'a' has the best market-blind EV but is dropped because ev_blend <= 0
        self.assertEqual([r["signal"] for r in keep], ["b", "c"])
        self.assertEqual(keep[0]["stars"], M.stars(0.05))

if __name__ == "__main__":
    unittest.main()
