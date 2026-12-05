"""P0 independent projections (#57): strict CFB entry point must not blend DK into prop means."""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import sportsedge_cfb_model as M
import cfb_neutral_strict as S
from test_cfb_neutral_strict import _ctx, _game

U = {"player": "QB One", "market": "pass_yds", "team": "Home U", "share": 1.0, "eff": 7.5}


def _setup():
    ctx = _ctx(); ctx["usage"] = [dict(U)]
    pj = S.run_game_strict(_game(neutralSite=False), ctx)
    return ctx, pj


def _prop(over, under, line=250.5):
    return {"gameId": 1, "player": "QB One", "market": "pass_yds", "line": line,
            "overOdds": over, "underOdds": under}


class MarketBlindProps(unittest.TestCase):
    def test_probability_invariant_to_market_price(self):
        ctx, pj = _setup()
        a = S.price_props_market_blind(pj, ctx, [_prop(-110, -110)])
        b = S.price_props_market_blind(pj, ctx, [_prop(-400, +300)])
        self.assertEqual(len(a), 2)
        self.assertEqual([r["p_model"] for r in a], [r["p_model"] for r in b])
        self.assertEqual([r["proj"] for r in a], [r["proj"] for r in b])

    def test_mean_is_model_projection(self):
        ctx, pj = _setup()
        mm, _ = M.project_prop(dict(U), pj, ctx)
        r = S.price_props_market_blind(pj, ctx, [_prop(-400, +300)])
        self.assertAlmostEqual(r[0]["proj"], mm)
        sd = max(1.0, M.PROP_SD_FRAC.get("pass_yds", 0.45) * mm)
        self.assertAlmostEqual(r[0]["p_model"], M.pgt(mm, 250.5, sd))
        self.assertAlmostEqual(r[0]["p_model"] + r[1]["p_model"], 1.0)

    def test_frozen_pricer_is_market_dependent(self):
        """Characterizes the defect being routed around (frozen file unchanged)."""
        ctx, pj = _setup()
        a = M.price_props(pj, ctx, [_prop(-110, -110)])
        b = M.price_props(pj, ctx, [_prop(-400, +300)])
        self.assertNotAlmostEqual(a[0]["p_model"], b[0]["p_model"])

    def test_card_entry_point_uses_market_blind_pricer(self):
        src = (HERE / "cfb_neutral_strict.py").read_text()
        self.assertNotIn("M.price_props(", src)
        self.assertIn("price_props_market_blind(pj, ctx, props)", src)

    def test_market_probability_kept_for_comparison(self):
        ctx, pj = _setup()
        r = S.price_props_market_blind(pj, ctx, [_prop(-110, -110)])
        self.assertAlmostEqual(r[0]["p_market"], 0.5)
        self.assertIn("diagnostic only", r[0]["why"])


if __name__ == "__main__":
    unittest.main()
