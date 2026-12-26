"""Controlled perturbation tests for the CBB engine (cbbd_native_score_model + cbb_pricing). PAPER / 0u.
Each test changes one input of a synthetic context and checks the exact expected change in output.
Synthetic fixtures only: no provider data, no prices from any book."""
import math, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))  # cbbd_paper_card imports the sportsedge package; do not depend on the working directory
sys.path.insert(0, str(ROOT / "models/cbb"))
import cbbd_native_score_model as N, cbb_pricing as PR
def ctx(**kw):
    c = {"settings": dict(N.DEFAULTS), "ratings": {"H": {"off": 110.0, "def": 100.0}, "A": {"off": 105.0, "def": 102.0}},
         "league_mean_ortg": 105.0, "team_pace": {"H": (70.0, 10), "A": (66.0, 10)}, "league_pace": 68.0,
         "hca": {"value": 3.0}, "sd": {"margin": 12.5, "total": 17.0, "basis": "T", "n": 99}}
    c.update(kw); return c
P = lambda c, neutral=False: N.project(c, "H", "A", neutral=neutral)
class CBBPerturbation(unittest.TestCase):
    def test_home_offense_plus_one(self):
        a = P(ctx()); c = ctx(); c["ratings"]["H"]["off"] += 1; b = P(c)
        self.assertAlmostEqual(b["margin"] - a["margin"], a["possessions"] / 100, places=9)
        self.assertAlmostEqual(b["total"] - a["total"], a["possessions"] / 100, places=9)
    def test_away_defense_plus_one_helps_home(self):
        a = P(ctx()); c = ctx(); c["ratings"]["A"]["def"] += 1; b = P(c)
        self.assertAlmostEqual(b["home_points"] - a["home_points"], a["possessions"] / 100, places=9)
        self.assertAlmostEqual(b["away_points"], a["away_points"], places=9)
    def test_pace_product_formula(self):
        c = ctx(); c["team_pace"]["H"] = (71.0, 10); b = P(c)
        self.assertAlmostEqual(b["possessions"], 71.0 * 66.0 / 68.0, places=9)
        self.assertGreater(b["total"], P(ctx())["total"])
    def test_neutral_zeroes_hca_and_hca_moves_margin_only(self):
        self.assertEqual(P(ctx(), neutral=True)["hca_applied"], 0.0)
        a = P(ctx()); c = ctx(); c["hca"] = {"value": 5.0}; b = P(c)
        self.assertAlmostEqual(b["margin"] - a["margin"], 2.0, places=9); self.assertAlmostEqual(b["total"], a["total"], places=9)
    def test_league_mean_ortg_shifts_both_teams_down(self):
        a = P(ctx()); b = P(ctx(league_mean_ortg=106.0))
        self.assertAlmostEqual(b["margin"], a["margin"], places=9)
        self.assertAlmostEqual(a["total"] - b["total"], 2 * a["possessions"] / 100, places=9)
    def test_wider_sd_pulls_spread_toward_half(self):
        p = dict(P(ctx()), sd_margin=10.0); q = dict(p, sd_margin=14.0)
        a, b = N.market_probs(p, "spread", -1.5)[0], N.market_probs(q, "spread", -1.5)[0]
        self.assertLess(abs(b - 0.5), abs(a - 0.5))
    def test_ml_anchor_equals_market_when_model_agrees(self):
        cfg = PR.make_config(); mk = {"home": 0.62, "away": 0.38}
        out = PR.market_anchored_ml(dict(mk), mk, ("home", "away"), cfg)
        self.assertAlmostEqual(out["home"], 0.62, places=9)
        hi = PR.market_anchored_ml({"home": 0.70, "away": 0.30}, mk, ("home", "away"), cfg)
        self.assertGreater(hi["home"], 0.62); self.assertLess(hi["home"], 0.70)  # anchored: moves toward model, not to it
    def test_team_total_sd_factor_default_assumes_independence(self):
        self.assertAlmostEqual(PR.DEFAULT_CONFIG["team_total_sd_factor"], 1 / math.sqrt(2), places=12)  # D14
    def test_blend_weight_zero_returns_market(self):
        self.assertAlmostEqual(PR.blend(0.7, 0.55, 0.0), 0.55, places=12)
        self.assertAlmostEqual(PR.blend(0.7, 0.55, 1.0), 0.7, places=12)
if __name__ == "__main__": unittest.main()
