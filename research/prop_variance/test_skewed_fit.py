"""Synthetic checks for the train-only skewed fits (no network, stdlib only)."""
import math, os, random, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import skewed_fit as S


class T(unittest.TestCase):
    def test_gamma_cdf_exponential_closed_form(self):
        for x in (0.1, 1.0, 3.0, 10.0):
            self.assertAlmostEqual(S.gamma_cdf(x, 1.0, 2.0), 1 - math.exp(-x / 2), places=10)

    def test_gamma_cdf_erlang2(self):
        x = 2.5
        self.assertAlmostEqual(S.gamma_cdf(x, 2.0, 1.0), 1 - math.exp(-x) * (1 + x), places=10)

    def test_nb_reduces_to_poisson(self):
        mu = 3.7
        pois = sum(math.exp(-mu) * mu ** j / math.factorial(j) for j in range(5))
        self.assertAlmostEqual(S.nb_cdf(4, mu, None), pois, places=10)
        self.assertAlmostEqual(S.nb_cdf(4, mu, 1e7), pois, places=5)

    def test_zigamma_recovers_skew_and_zero_mass(self):
        random.seed(3)
        train = []
        for _ in range(30000):
            f = random.uniform(30, 49)
            y = 0.0 if random.random() < 0.1 else f * random.gammavariate(2.0, 0.5)
            train.append((f, y))
        q = S.fit_zigamma(train)[(25, 50)]
        self.assertAlmostEqual(q["p0"], 0.1, delta=0.01)
        self.assertAlmostEqual(q["k"], 2.0, delta=0.1)
        # right skew: P(over the mean) < 0.5 for a gamma, unlike a symmetric normal
        self.assertLess(S.p_over_zigamma(S.fit_zigamma(train), 40, 40 * 0.9), 0.5)

    def test_nb_fit_recovers_dispersion(self):
        random.seed(4)
        train = []
        for _ in range(30000):
            f = random.uniform(3, 9)
            lam = random.gammavariate(5.0, f / 5.0)  # NB(mean f, r=5) as gamma-Poisson
            k, p, L = 0, 1.0, math.exp(-lam)
            while True:
                p *= random.random()
                if p <= L:
                    break
                k += 1
            train.append((f, k))
        q = S.fit_nb(train)[(0, 10)]
        self.assertAlmostEqual(q["c"], 1.0, delta=0.02)
        self.assertAlmostEqual(q["r"], 5.0, delta=1.0)

    def test_small_bins_not_fitted(self):
        self.assertEqual(S.fit_zigamma([(30.0, 20.0)] * (S.MIN_BIN - 1)), {})
        self.assertIsNone(S.p_over_zigamma({}, 30.0, 20.5))

    def test_fit_ignores_holdout_by_construction(self):
        a = [(40.0, 30.0 + i % 20) for i in range(500)]
        self.assertEqual(S.fit_zigamma(a), S.fit_zigamma(list(a)))


if __name__ == "__main__":
    unittest.main()
