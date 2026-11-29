"""Synthetic checks for the CFB train-only skewed fits (no network, stdlib only)."""
import math, os, random, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fit_cfb_prop_skewed as S


class T(unittest.TestCase):
    def test_gamma_cdf_closed_forms(self):
        for x in (0.1, 1.0, 3.0, 10.0):
            self.assertAlmostEqual(S.gamma_cdf(x, 1.0, 2.0), 1 - math.exp(-x / 2), places=10)
        self.assertAlmostEqual(S.gamma_cdf(2.5, 2.0, 1.0), 1 - math.exp(-2.5) * 3.5, places=10)

    def test_nb_reduces_to_poisson(self):
        mu = 3.7
        pois = sum(math.exp(-mu) * mu ** j / math.factorial(j) for j in range(5))
        self.assertAlmostEqual(S.nb_cdf(4, mu, None), pois, places=10)
        self.assertAlmostEqual(S.nb_cdf(4, mu, 1e7), pois, places=5)

    def test_zigamma_recovers_zero_mass_and_right_skew(self):
        random.seed(11)
        train = []
        for _ in range(30000):
            f = random.uniform(30, 49)
            y = -2.0 if random.random() < 0.15 else f * random.gammavariate(1.5, 0.6)
            train.append((f, y))
        prm = S.fit_zigamma(train)
        q = prm[(25, 50)]
        self.assertAlmostEqual(q["p0"], 0.15, delta=0.01)   # negative yards fold into zero mass
        self.assertAlmostEqual(q["k"], 1.5, delta=0.1)
        p = S.p_over_zigamma(prm, 40.0, 40.5)
        normal = 1 - S.NormalDist(40, 0.5 * 40).cdf(40.5)
        self.assertLess(p, normal)  # skewed model prices the over at projection below the normal

    def test_nb_recovers_dispersion(self):
        random.seed(12)
        train = []
        for _ in range(30000):
            f = random.uniform(3, 9)
            lam = random.gammavariate(4.0, f / 4.0)
            k, p, L = 0, 1.0, math.exp(-lam)
            while True:
                p *= random.random()
                if p <= L:
                    break
                k += 1
            train.append((f, k))
        q = S.fit_nb(train)[(0, 10)]
        self.assertAlmostEqual(q["c"], 1.0, delta=0.02)
        self.assertAlmostEqual(q["r"], 4.0, delta=0.8)

    def test_small_bins_refused(self):
        self.assertEqual(S.fit_zigamma([(30.0, 20.0)] * (S.MIN_BIN - 1)), {})
        self.assertIsNone(S.p_over_zigamma({}, 30.0, 20.5))
        self.assertIsNone(S.p_over_nb({}, 4.0, 3.5))

    def test_compare_uses_identical_rows_for_all_models(self):
        random.seed(13)
        train = [(f, f * random.gammavariate(2, 0.5)) for f in (random.uniform(30, 49) for _ in range(3000))]
        test = [(f, f * random.gammavariate(2, 0.5)) for f in (random.uniform(30, 49) for _ in range(800))]
        test += [(300.0, 280.0)] * 5  # unfitted bin: must be excluded from every model
        r = S.compare(train, test, "rec_yds")
        n = {r[m]["n"] for m in ("pinned_fixed_frac_normal", "train_empirical_ratio", "zi_gamma")}
        self.assertEqual(len(n), 1)
        self.assertEqual(r["holdout_common_n"], 800)

    def test_holdout_does_not_change_fit(self):
        random.seed(14)
        train = [(f, f * random.gammavariate(2, 0.5)) for f in (random.uniform(30, 49) for _ in range(3000))]
        t1 = [(40.0, 10.0)] * 500; t2 = [(40.0, 90.0)] * 500
        self.assertEqual(S.compare(train, t1, "rec_yds")["params"], S.compare(train, t2, "rec_yds")["params"])

    def test_no_nfl_module_imported(self):
        self.assertNotIn("fit_nfl_prop_variance", sys.modules)
        self.assertNotIn("skewed_fit", sys.modules)

    def test_overlapping_split_rejected(self):
        with self.assertRaises(SystemExit):
            S.main(["/nonexistent", "--train", "2014-2022", "--holdout", "2022-2025"])


if __name__ == "__main__":
    unittest.main()
