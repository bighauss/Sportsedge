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
    seen, real = [], M.bet
    def spy(rows, *a, **k):
        real(rows, *a, **k)
        if rows and rows[-1]["market"].startswith("Prop"): seen.append(rows[-1])
    M.bet = spy
    try:
        cap = fixture()
        R.run(intake, cap, dt.datetime.fromisoformat("2026-11-21T15:00:00+00:00"), lambda *_: cap["_weather"])
    finally:
        M.bet = real
    return seen

def setUpModule():
    # Prop-mechanics tests opt in; the owner rule (Dec 12 2026) refuses CFB props by default.
    R.PRICE_CFB_PROPS = True


def tearDownModule():
    R.PRICE_CFB_PROPS = False


class MarketBlindProps(unittest.TestCase):
    def test_mean_and_p_model_independent_of_price(self):
        a, b = prop_rows(-250), prop_rows(+250)
        self.assertEqual(len(a), 1); self.assertEqual(len(b), 1)
        self.assertAlmostEqual(a[0]["proj"], b[0]["proj"], places=9)
        self.assertAlmostEqual(a[0]["p_model"], b[0]["p_model"], places=9)
        self.assertNotAlmostEqual(a[0]["p_market"], b[0]["p_market"])   # market still recorded for comparison

    def test_mean_equals_pure_model_projection(self):
        r = prop_rows(100)[0]
        self.assertIn("market-blind", r["why"])
        model_mean = float(r["why"].split("model ")[1].split(" ")[0])
        self.assertAlmostEqual(r["proj"], model_mean, places=1)

class SelectionStillMarketBlended(unittest.TestCase):
    """Scope guard (#588 review): only the forecast mean / p_model is market-blind. Selection is NOT:
    the frozen M.finalize still filters, ranks and stars by ev_blend, and p_blend mixes in the
    no-vig market. These tests pin that fact so no doc or card can call p_blend 'comparison-only'."""
    def test_p_blend_moves_with_price(self):
        a, b = prop_rows(-250)[0], prop_rows(+250)[0]
        self.assertAlmostEqual(a["p_model"], b["p_model"], places=9)
        self.assertNotAlmostEqual(a["p_blend"], b["p_blend"])
        for r in (a, b):
            exp = M.P_BLEND_MODEL * r["p_model"] + (1 - M.P_BLEND_MODEL) * r["p_market"]
            self.assertAlmostEqual(r["p_blend"], exp, places=12)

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
