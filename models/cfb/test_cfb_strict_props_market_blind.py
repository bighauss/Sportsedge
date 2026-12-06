"""P0 independent projections (#57): the strict CFB entry point must not blend the DK price
into the prop forecast mean. Before: run_card_strict called the pinned M.price_props, whose
mean = 0.70*model + 0.30*market-implied mean, so p_model moved with the odds."""
import os, sys, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sportsedge_cfb_model as M
import cfb_neutral_strict as S

PROJ = {"game": {"id": 1}, "home": "H", "away": "A"}
CTX = {"usage": [{"player": "P", "market": "rush_yds", "team": "H", "share": 0.5, "eff": 5.0}]}


def rows(over, under, fn):
    real = M.project_prop
    M.project_prop = lambda u, proj, ctx: (80.0, "stub")
    try:
        return fn(PROJ, CTX, [{"gameId": 1, "player": "P", "market": "rush_yds", "line": 70.5,
                               "overOdds": over, "underOdds": under}])
    finally:
        M.project_prop = real


class StrictPropsMarketBlind(unittest.TestCase):
    def test_mean_and_p_model_independent_of_price(self):
        a = rows(-250, +200, S.price_props_market_blind)
        b = rows(+250, -300, S.price_props_market_blind)
        self.assertEqual(len(a), 2)
        for x, y in zip(a, b):
            self.assertAlmostEqual(x["proj"], 80.0, places=9)
            self.assertAlmostEqual(x["proj"], y["proj"], places=9)
            self.assertAlmostEqual(x["p_model"], y["p_model"], places=9)
            self.assertNotAlmostEqual(x["p_market"], y["p_market"])

    def test_pinned_function_is_price_dependent(self):
        # documents the defect this routes around (pinned file unchanged)
        a = rows(-250, +200, M.price_props); b = rows(+250, -300, M.price_props)
        self.assertNotAlmostEqual(a[0]["p_model"], b[0]["p_model"])

    def test_same_row_shape_as_pinned(self):
        a = rows(-110, -110, S.price_props_market_blind); b = rows(-110, -110, M.price_props)
        self.assertEqual([sorted(r) for r in a], [sorted(r) for r in b])
        self.assertEqual([r["pick"] for r in a], [r["pick"] for r in b])

    def test_run_card_strict_does_not_call_pinned_price_props(self):
        src = open(os.path.join(HERE, "cfb_neutral_strict.py")).read()
        self.assertNotIn("M.price_props(", src)
        self.assertIn("price_props_market_blind(pj, ctx, props)", src)


if __name__ == "__main__":
    unittest.main()
