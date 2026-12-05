"""Synthetic unit tests for the CFB key-number backtest. Not evidence of skill."""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cfb_key_numbers as K  # noqa: E402


class Pmf(unittest.TestCase):
    def test_normalised_no_tie_and_symmetric(self):
        d = K.pmf(0.0, 14.0)
        self.assertAlmostEqual(sum(d.values()), 1.0)
        self.assertNotIn(0, d)
        self.assertAlmostEqual(d[3], d[-3])
        self.assertAlmostEqual(K.win_prob(d), 0.5)

    def test_key_boost_moves_mass_to_3_and_7_only(self):
        a, b = K.pmf(2.0, 14.0), K.pmf(2.0, 14.0, 1.0, 0.5)
        self.assertAlmostEqual(sum(b.values()), 1.0)
        self.assertAlmostEqual(b[3] / b[4], 2 * a[3] / a[4])
        self.assertAlmostEqual(b[-7] / b[-8], 1.5 * a[-7] / a[-8])
        self.assertAlmostEqual(b[4] / b[10], a[4] / a[10])

    def test_cover_prob_excludes_push(self):
        d = {3: 0.5, -3: 0.25, 10: 0.25}
        self.assertAlmostEqual(K.cover_prob(d, -3.0), 0.25 / 0.5)   # home -3: win only on 10, push on 3
        self.assertAlmostEqual(K.cover_prob(d, -3.5), 0.25)
        self.assertAlmostEqual(K.cover_prob(d, 3.5), 1.0)

    def test_closed_form_mle_matches_brute_force(self):
        f = dict(elo_beta=[0, 0, 0], sd_elo=14.0, sd_mkt=14.0)
        train = [dict(elo_diff=0.0, neutral=True, margin=m, spread=0.0) for m in (3, 3, 7, 10, -3, -14, 1)]
        w = K.fit_w(train, "elo", f)
        best = max(((sum(math.log(K.pmf(0.0, 14.0, a, b)[r["margin"]]) for r in train), a, b)
                    for a in K.W_GRID for b in K.W_GRID))
        self.assertEqual((w["w3"], w["w7"]), (best[1], best[2]))

    def test_ols_recovers_line(self):
        x = [(float(i), float(i % 2)) for i in range(20)]
        y = [1 + 2 * a + 3 * b for a, b in x]
        self.assertTrue(all(math.isclose(u, v, abs_tol=1e-9) for u, v in zip(K.ols(x, y), (1, 2, 3))))

    def test_bootstrap_refuses_few_clusters(self):
        with self.assertRaisesRegex(ValueError, "FEWER_THAN_5_CLUSTERS"):
            K.cluster_bootstrap({"a": [1.0], "b": [1.0]})


if __name__ == "__main__":
    unittest.main()
