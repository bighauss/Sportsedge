import unittest

from research.proj_challengers.mlb_pitcher_k import k1


class K1(unittest.TestCase):
    def test_shrink_and_prior(self):
        self.assertAlmostEqual(k1.shrink(0, 0, 0.22, 150), 0.22)
        self.assertAlmostEqual(k1.pitcher_prior(0, 0, 0.22), 0.22)
        self.assertGreater(k1.pitcher_prior(300, 1000, 0.22), 0.22)
        with self.assertRaises(ValueError):
            k1.shrink(1, -1, 0.2, 10)

    def test_log5_identity_and_direction(self):
        self.assertAlmostEqual(k1.log5(0.25, 0.22, 0.22), 0.25)
        self.assertGreater(k1.log5(0.25, 0.26, 0.22), 0.25)
        with self.assertRaises(ValueError):
            k1.log5(0.0, 0.2, 0.2)

    def test_expected_bf_uses_last_10_and_prior(self):
        self.assertAlmostEqual(k1.expected_bf([], 23.0), 23.0)
        self.assertAlmostEqual(k1.expected_bf([10] * 5 + [30] * 10, 20.0), (300 + 60) / 13)

    def test_pmf_sums_and_mean(self):
        pmf = k1.k_pmf(24.0, 0.25)
        self.assertAlmostEqual(sum(pmf), 1.0, 9)
        self.assertAlmostEqual(k1.mean_of(pmf), 6.0, 1)
        self.assertAlmostEqual(k1.p_over(pmf, -0.5), 1.0, 9)
        self.assertLess(k1.p_over(pmf, 7.5), k1.p_over(pmf, 4.5))
        with self.assertRaises(ValueError):
            k1.k_pmf(24.0, 1.0)

    def test_poisson(self):
        pmf = k1.poisson_pmf(5.0)
        self.assertAlmostEqual(sum(pmf), 1.0, 9)
        self.assertAlmostEqual(k1.mean_of(pmf), 5.0, 3)


if __name__ == "__main__":
    unittest.main()
