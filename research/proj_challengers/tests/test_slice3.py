"""Unit tests for NP2 and MA1 pure functions (PAPER)."""
import math
import unittest

from research.proj_challengers.mlb_market_anchor import ma1
from research.proj_challengers.nfl_props_np2 import np2


class NP2(unittest.TestCase):
    def test_eligibility_is_pregame_usage_only(self):
        p = {"n_games": 5, "targets": 3.2, "carries": 1.0, "attempts": 0.0}
        self.assertTrue(np2.eligible("WR", p, "receiving_yards"))
        self.assertTrue(np2.eligible("WR", p, "receptions"))
        self.assertFalse(np2.eligible("WR", p, "rushing_yards"))
        self.assertFalse(np2.eligible("WR", dict(p, n_games=2), "receiving_yards"))
        self.assertFalse(np2.eligible("RB", {"n_games": 9, "attempts": 30.0}, "passing_yards"))
        self.assertTrue(np2.eligible("QB", {"n_games": 9, "attempts": 30.0}, "passing_yards"))
        self.assertFalse(np2.eligible("QB", {"n_games": 9, "attempts": 12.0}, "passing_yards"))

    def test_pseudo_line_and_gap(self):
        self.assertEqual(np2.pseudo_line(4.0), 4.5)
        self.assertEqual(np2.pseudo_line(57.9), 57.5)
        with self.assertRaises(ValueError):
            np2.pseudo_line(float("nan"))
        self.assertAlmostEqual(np2.mean_p_gap([0.5, 0.7], [1, 0]), 0.1)
        with self.assertRaises(ValueError):
            np2.mean_p_gap([], [])


class MA1(unittest.TestCase):
    def test_logit_sigmoid_roundtrip(self):
        for p in (0.01, 0.3, 0.5, 0.9):
            self.assertAlmostEqual(ma1.sigmoid(ma1.logit(p)), p)
        self.assertGreater(ma1.sigmoid(-800), 0.0 - 1e-300)
        with self.assertRaises(ValueError):
            ma1.logit(1.0)

    def test_anchor_beta_zero_is_dk(self):
        z = ma1.signal(0.7, 0.5)
        self.assertAlmostEqual(ma1.anchored(0.5, z, 0.0), 0.5)
        self.assertAlmostEqual(ma1.anchored(0.5, z, 1.0), 0.7)
        self.assertAlmostEqual(ma1.signal(1.0, 0.5), ma1.logit(0.99))  # clipped

    def test_fit_beta(self):
        self.assertEqual(ma1.fit_beta([(0.0, 1.0, 1)] * 10), 0.0)  # < 50 rows
        # outcomes follow the model signal exactly -> positive beta; anti-signal -> negative
        pos = [(0.0, z, 1 if z > 0 else 0) for z in (-1.0, 1.0) * 100]
        neg = [(0.0, z, 0 if z > 0 else 1) for z in (-1.0, 1.0) * 100]
        self.assertGreater(ma1.fit_beta(pos), 0.5)
        self.assertLess(ma1.fit_beta(neg), -0.5)
        self.assertLessEqual(abs(ma1.fit_beta(pos)), ma1.BETA_CAP)
        noise = [(0.0, z, y) for z in (-1.0, 1.0) for y in (0, 1)] * 50
        self.assertAlmostEqual(ma1.fit_beta(noise), 0.0, places=6)


if __name__ == "__main__":
    unittest.main()
