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

if __name__ == "__main__":
    unittest.main()
