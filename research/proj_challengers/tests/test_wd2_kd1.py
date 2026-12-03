import math, unittest
import numpy as np
from research.proj_challengers.wd2 import kd1
from research.proj_challengers.mlb_pitcher_k import k1


class KD1Tests(unittest.TestCase):
    def test_binomial_mixture_matches_k1(self):
        a = kd1.k_pmf(24.0, 0.23)
        b = np.array(k1.k_pmf(24.0, 0.23))
        self.assertLess(float(np.abs(a - b[:len(a)]).max()), 1e-9)

    def test_overdispersion_widens(self):
        self.assertGreater(kd1.var_of(kd1.k_pmf(24, 0.23, 4.5, 25)), kd1.var_of(kd1.k_pmf(24, 0.23, 4.5, math.inf)))

    def test_pmf_sums_to_one(self):
        for phi in kd1.PHI_GRID:
            self.assertAlmostEqual(float(kd1.k_pmf(20, 0.2, 6.0, phi).sum()), 1.0, places=9)

    def test_fit_recovers_scale(self):
        import random
        rng = random.Random(3)
        starts = []
        for _ in range(400):
            ebf = rng.uniform(18, 27); r = rng.uniform(0.15, 0.3)
            p = kd1.k_pmf(ebf, r * 1.05)
            k = int(np.searchsorted(np.cumsum(p), rng.random()))
            starts.append(dict(ebf=ebf, k=k, r=r))
        c, sd, phi, _ = kd1.fit_stagewise(starts, lambda s: s["r"])
        self.assertTrue(0.98 <= c <= 1.12)


if __name__ == "__main__":
    unittest.main()
