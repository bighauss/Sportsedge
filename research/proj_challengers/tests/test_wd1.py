import unittest
from research.proj_challengers.why_dk_wd1 import wd1


class WD1Tests(unittest.TestCase):
    def test_murphy_identity_perfect_bins(self):
        ps = [0.2] * 50 + [0.8] * 50
        ys = [1] * 10 + [0] * 40 + [1] * 40 + [0] * 10
        m = wd1.murphy(ps, ys, bins=2)
        brier = sum((p - y) ** 2 for p, y in zip(ps, ys)) / 100
        self.assertAlmostEqual(m["rel"], 0.0)
        self.assertAlmostEqual(m["rel"] - m["res"] + m["unc"], brier)

    def test_platt_recovers_identity_on_calibrated(self):
        import random
        rng = random.Random(1)
        xs, ys = [], []
        for _ in range(4000):
            p = rng.uniform(0.1, 0.9); xs.append(wd1.logit(p)); ys.append(1 if rng.random() < p else 0)
        a, b = wd1.fit_platt(xs, ys)
        self.assertLess(abs(a), 0.15); self.assertLess(abs(b - 1), 0.15)

    def test_walk_recal_uses_only_prior_days(self):
        rows = [dict(day=d, mk="m", y=1, p_model=0.5) for d in range(3) for _ in range(300)]
        wd1.walk_recal(rows)
        self.assertTrue(all(r["platt"] == (0.0, 1.0) for r in rows if r["day"] == 0))
        self.assertTrue(all(r["p_recal"] > 0.9 for r in rows if r["day"] == 2))

    def test_dispersion_ratio(self):
        pmf = [0.25, 0.5, 0.25]  # mean 1 var 0.5
        self.assertAlmostEqual(wd1.dispersion_ratio([(pmf, 0), (pmf, 2)]), 2.0)


if __name__ == "__main__":
    unittest.main()
