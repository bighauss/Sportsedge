"""#57 P0: the market-blind CFB challenger prices props with CFB-only skewed distributions.

Synthetic deterministic fixtures only; these are regression checks, not model validation.
"""
import hashlib, json, math, sys, unittest
from pathlib import Path
from statistics import NormalDist
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import cfb_prop_independent as P
import cfb_prop_skew as SK
from test_cfb_prop_independence import USAGE, _ctx, _prop, _proj

REC = {"player": "WR One", "team": "Home U", "pos": "WR", "market": "rec_yds",
       "share": 0.25, "eff": 8.0, "games": 10}
# Hash of the table copied from cfb_prop_skewed_2014_2021_vs_2022_2025.json (e1b7c220).
EXPECTED_PARAMS_SHA = "c31ba72c2984269c5418f3e2a11fcf9f241da5fffcd50ef55d6b67cc1e3873a7"


def _dist(usage):
    ctx = _ctx((usage,))
    return P.freeze_distributions(_proj(ctx), ctx)[(usage["team"], usage["player"], usage["market"])]


class SkewedFamilyInChallenger(unittest.TestCase):
    def test_yards_use_cfb_zi_gamma_not_symmetric_normal(self):
        d = _dist(REC)
        self.assertEqual(d["state"], "PROJECTED")
        self.assertEqual(d["family"], "cfb_zi_gamma_v1")
        self.assertEqual(d["params_sha256"], SK.PARAMS_SHA256)

    def test_over_at_projection_is_below_half_for_right_skewed_yards(self):
        d = _dist(REC)
        line = math.floor(d["mean"]) + 0.5
        p_over, p_push, _ = P.dist_threshold_probs(d, line)
        normal_over = 1 - NormalDist(d["mean"], 0.5 * d["mean"]).cdf(line)
        self.assertEqual(p_push, 0.0)
        self.assertLess(p_over, normal_over - 0.03)  # holdout bias was +5.5 pts at 1.00f

    def test_receptions_negbin_whole_line_push_and_sum_to_one(self):
        u = dict(REC, market="receptions", eff=0.5)
        d = _dist(u)
        self.assertEqual(d["family"], "cfb_negbin_v1")
        o, p, n = P.dist_threshold_probs(d, 4)
        self.assertGreater(p, 0.05)
        self.assertAlmostEqual(o + p + n, 1.0, places=9)
        o2, p2, n2 = P.dist_threshold_probs(d, 4.5)
        self.assertEqual(p2, 0.0)
        self.assertAlmostEqual(o2, o, places=9)

    def test_yards_whole_line_push_band(self):
        d = _dist(REC)
        o, p, n = P.dist_threshold_probs(d, 40)
        self.assertGreater(p, 0.0)
        self.assertAlmostEqual(o + p + n, 1.0, places=9)

    def test_out_of_range_forecast_priced_from_nearest_bin_and_flagged(self):
        k, _, flag = SK.select_bin("pass_yds", 60.0)
        self.assertEqual((k, flag), ("100-200", "EXTRAPOLATED_BIN"))
        self.assertEqual(SK.select_bin("rec_yds", 60.0)[2], None)
        self.assertEqual(SK.select_bin("receptions", 12.0)[2], "EXTRAPOLATED_BIN")

    def test_pricing_rows_carry_family_and_are_market_blind(self):
        ctx, proj = _ctx(), _proj()
        a = P.price_props_independent(proj, ctx, [_prop(over=-110, under=-110)])["rows"][0]
        b = P.price_props_independent(proj, ctx, [_prop(over=-160, under=135)])["rows"][0]
        self.assertEqual(a["family"], "cfb_zi_gamma_v1")
        self.assertEqual(a["p_over"], b["p_over"])
        self.assertEqual(a["dist_sha256"], b["dist_sha256"])

    def test_params_are_cfb_only_and_pinned(self):
        self.assertEqual(SK.SOURCE["sport"], "CFB")
        self.assertFalse(SK.SOURCE["nfl_parameters_used"])
        self.assertEqual(SK.SOURCE["train_seasons"], [2014, 2021])
        raw = json.dumps(SK.PARAMS, sort_keys=True, separators=(",", ":")).encode()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), EXPECTED_PARAMS_SHA)

    def test_mean_preserving_and_no_location_jump_at_bin_edge(self):
        # The fitted ratio location (EWMA bias correction) is not transferred: E[Y] = mean.
        for m, f in (("rec_yds", 49.9), ("rec_yds", 50.0), ("rush_yds", 60.0), ("pass_yds", 220.0)):
            d = dict(SK.describe(m, f), mean=f)
            ey = sum((1 - SK._ycdf(d, y)) for y in range(0, int(12 * f)))  # E[Y] ~ sum P(Y > y)
            self.assertAlmostEqual(ey, f, delta=0.02 * f + 1.0)
        a = SK.threshold_probs(dict(SK.describe("rec_yds", 49.9), mean=49.9), 49.5)[0]
        b = SK.threshold_probs(dict(SK.describe("rec_yds", 50.0), mean=50.0), 50.5)[0]
        self.assertLess(abs(a - b), 0.03)

    def test_gamma_cdf_matches_reference(self):
        # Gamma(k=2, theta=1): CDF(x) = 1 - e^-x (1 + x)
        for x in (0.3, 1.0, 2.5, 6.0):
            self.assertAlmostEqual(SK.gamma_cdf(x, 2.0, 1.0), 1 - math.exp(-x) * (1 + x), places=10)


if __name__ == "__main__":
    unittest.main()
