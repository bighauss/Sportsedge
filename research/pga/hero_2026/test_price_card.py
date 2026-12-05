"""Synthetic pricing contract tests (no real odds)."""
import unittest
from research.pga.hero_2026.price_card import price, dec

PRED = {"card": [
    {"name": "A", "win": {"p": 0.30, "sens_min": 0.25, "fair_american": 233, "mc_se": 0.001},
     "top5": {"p": 0.70, "sens_min": 0.60, "fair_american": -233, "mc_se": 0.001},
     "top10": {"p": 0.9, "sens_min": 0.85, "fair_american": -900, "mc_se": 0.001}},
    {"name": "Tiger Woods", "win": {"p": 0.05, "sens_min": 0.01, "fair_american": 1900, "mc_se": 0.001},
     "top5": {"p": 0.2, "sens_min": 0.1, "fair_american": 400, "mc_se": 0.001},
     "top10": {"p": 0.4, "sens_min": 0.2, "fair_american": 150, "mc_se": 0.001}}],
    "matchups_72h": {"x": {"i": "A", "j": "Tiger Woods", "i_win": 0.6, "tie": 0.1, "j_win": 0.3},
                     "y": {"i": "A", "j": "B", "i_win": 0.5, "tie": 0.1, "j_win": 0.4}}}


class Pricing(unittest.TestCase):
    def test_dec(self):
        self.assertAlmostEqual(dec("+150"), 2.5)
        self.assertAlmostEqual(dec(-200), 1.5)
        with self.assertRaises(ValueError):
            dec("+50")

    def test_outright_ev_and_break_even(self):
        r = price(PRED, [{"player": "A", "market": "outright", "odds_american": "+310"}])[0]
        self.assertAlmostEqual(r["ev"], 0.23)
        self.assertAlmostEqual(r["break_even"], 1 / 4.1, places=5)
        self.assertEqual(r["status"], "RESEARCH_CANDIDATE_PAPER_0U")

    def test_not_robust_rejected(self):
        r = price(PRED, [{"player": "A", "market": "outright", "odds_american": "+260"}])[0]
        self.assertIn("EDGE_NOT_ROBUST_TO_SENSITIVITY", r["reasons"])

    def test_woods_always_rejected(self):
        r = price(PRED, [{"player": "Tiger Woods", "market": "top10", "odds_american": "+400"}])[0]
        self.assertEqual(r["status"], "REJECTED")
        self.assertIn("WOODS_NO_SKILL_DATA_ASSUMPTION_ONLY", r["reasons"])

    def test_extreme_edge_flagged(self):
        r = price(PRED, [{"player": "A", "market": "top5", "odds_american": "+200"}])[0]
        self.assertIn("EXTREME_EDGE_INVESTIGATE", r["reasons"])

    def test_matchup_orientation_and_unverified_tie(self):
        r = price(PRED, [{"player": "B", "opponent": "A", "market": "matchup", "odds_american": "+150"}])[0]
        self.assertAlmostEqual(r["model_p_win"], 0.4)
        self.assertAlmostEqual(r["ev_if_push"], 0.4 * 2.5 + 0.1 - 1)
        self.assertAlmostEqual(r["ev_if_dead_heat"], 0.4 * 2.5 + 0.1 * 1.25 - 1)
        self.assertIn("MATCHUP_TIE_SETTLEMENT_UNVERIFIED", r["reasons"])

    def test_matchup_tie_offered(self):
        r = price(PRED, [{"player": "A", "opponent": "B", "market": "matchup", "odds_american": "+110", "tie_offered": "Y"}])[0]
        self.assertAlmostEqual(r["ev"], 0.5 * 2.1 - 1)

    def test_unknown_market_and_player(self):
        r = price(PRED, [{"player": "A", "market": "frl", "odds_american": "+500"},
                         {"player": "Z", "market": "top5", "odds_american": "+500"}])
        self.assertEqual(r[0]["reasons"], ["UNSUPPORTED_MARKET"])
        self.assertEqual(r[1]["reasons"], ["PLAYER_NOT_IN_MODEL"])


if __name__ == "__main__":
    unittest.main()
