"""Regression tests for the 2026-12-03 standalone CBB model repairs (PAPER / 0u).

Run: python -m unittest models.cbb.test_cbb_push_and_prop_independence -v
(or from models/cbb: python -m unittest test_cbb_push_and_prop_independence -v)
"""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sportsedge_cbb_model as M  # noqa: E402

PROJ = dict(home_pts=75.0, away_pts=72.0, margin=3.0, total=147.0, poss=M.LEAGUE["tempo"], notes=[])


class PushPricing(unittest.TestCase):
    def test_half_point_line_matches_legacy_and_has_no_push(self):
        w, p = M.model_outcomes(PROJ, "spread", "home", -2.5)
        self.assertEqual(p, 0.0)
        self.assertAlmostEqual(w, M.model_prob(PROJ, "spread", "home", -2.5), places=12)

    def test_integer_spread_reserves_push_mass(self):
        w, p = M.model_outcomes(PROJ, "spread", "home", -3)
        self.assertGreater(p, 0.02)
        self.assertLess(p, 0.06)
        w_away, p_away = M.model_outcomes(PROJ, "spread", "away", 3)
        self.assertAlmostEqual(p, p_away, places=12)
        self.assertAlmostEqual(w + w_away + p, 1.0, places=12)

    def test_integer_total_over_under_sum_with_push(self):
        wo, p = M.model_outcomes(PROJ, "total", "over", 147)
        wu, pu = M.model_outcomes(PROJ, "total", "under", 147)
        self.assertAlmostEqual(p, pu, places=12)
        self.assertAlmostEqual(wo + wu + p, 1.0, places=12)
        self.assertGreater(p, 0.0)

    def test_moneyline_has_no_push(self):
        w, p = M.model_outcomes(PROJ, "ml", "home", 0.0)
        self.assertEqual(p, 0.0)
        self.assertAlmostEqual(w, M.model_prob(PROJ, "ml", "home", 0.0), places=12)

    def test_price_row_without_push_is_unchanged(self):
        r = M.price_row(0.55, -110, -110)
        dec = M.am_to_dec(-110)
        self.assertAlmostEqual(r["raw_ev"], 0.55 * dec - 1, places=12)
        pb = M.W_MODEL_MKT * 0.55 + (1 - M.W_MODEL_MKT) * 0.5
        self.assertAlmostEqual(r["blend_ev"], pb * dec - 1, places=12)
        self.assertEqual(r["push_p"], 0.0)

    def test_price_row_push_is_conditional_for_probability_unconditional_for_ev(self):
        pw, pp = 0.45, 0.04
        r = M.price_row(pw, -110, -110, pp)
        dec = M.am_to_dec(-110)
        self.assertAlmostEqual(r["model_p"], pw / (1 - pp), places=12)
        self.assertAlmostEqual(r["raw_ev"], pw * dec - (1 - pp), places=12)
        # Same number from first principles: win*(dec-1) - loss.
        loss = 1 - pw - pp
        self.assertAlmostEqual(r["raw_ev"], pw * (dec - 1) - loss, places=12)
        pb = M.W_MODEL_MKT * r["model_p"] + (1 - M.W_MODEL_MKT) * r["market_p"]
        self.assertAlmostEqual(r["blend_ev"], (1 - pp) * (pb * dec - 1), places=12)

    def test_price_row_rejects_impossible_probabilities(self):
        with self.assertRaises(ValueError):
            M.price_row(0.7, -110, -110, 0.4)
        with self.assertRaises(ValueError):
            M.price_row(0.5, -110, -110, 1.0)


class PropIndependence(unittest.TestCase):
    def test_prop_model_probability_does_not_depend_on_price(self):
        """Moving only the posted prices must not move the model's own win probability."""
        a = M.price_row(0.52, -110, -110)
        b = M.price_row(0.52, -150, 125)
        self.assertAlmostEqual(a["model_p"], b["model_p"], places=12)
        self.assertNotAlmostEqual(a["market_p"], b["market_p"], places=3)

    def test_run_card_prop_mean_ignores_market_prices(self):
        import csv, tempfile

        def write(path, header, rows):
            with open(path, "w", newline="") as fh:
                w = csv.writer(fh); w.writerow(header); w.writerows(rows)

        def card(over_price, under_price):
            with tempfile.TemporaryDirectory() as d:
                write(os.path.join(d, "teams.csv"),
                      ["team", "games", "adjoe", "adjde", "adj_t"],
                      [["Home U", 20, 108, 100, 68], ["Away U", 20, 104, 102, 66]])
                write(os.path.join(d, "players.csv"),
                      ["player", "team", "mpg", "usg", "pts40", "reb40", "ast40", "tpm40"],
                      [["Star Guy", "Home U", 32, 28, 24, 6, 5, 3]])
                write(os.path.join(d, "games.csv"), ["game_id", "home", "away", "neutral"], [["g1", "Home U", "Away U", 0]])
                write(os.path.join(d, "injuries.csv"), ["team", "player", "status"], [])
                write(os.path.join(d, "odds.csv"), ["game_id", "market", "side", "line", "price_american", "opp_price_american"], [])
                write(os.path.join(d, "props.csv"),
                      ["game_id", "player", "stat", "line", "over_price", "under_price"],
                      [["g1", "Star Guy", "pts", 18.5, over_price, under_price]])
                res = M.run_card({k: os.path.join(d, k + ".csv") for k in ("teams", "players", "games", "injuries", "odds", "props")},
                                 out_dir=os.path.join(d, "out"))
                return [r for r in res["rows"] if r["type"] == "prop"]

        base = card(-110, -110)
        moved = card(-160, 135)
        # Whatever side survives, the projected mean (market-free) is identical across both cards.
        self.assertTrue(base or moved)
        means = {round(r["proj"], 9) for r in base + moved}
        self.assertEqual(len(means), 1)


if __name__ == "__main__":
    unittest.main()
