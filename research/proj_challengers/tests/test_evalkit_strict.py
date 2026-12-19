"""Regression tests: GROK-PROJ-D9 (degenerate few-block bootstrap) and D10 (profit treats unknown result as push)."""
import unittest

from research.proj_challengers.common import evalkit as ek


class Strict(unittest.TestCase):
    def test_bootstrap_refuses_too_few_blocks(self):
        by = {1: [0.0, 1.0], 2: [5.0]}
        with self.assertRaises(ValueError):
            ek.day_block_bootstrap(by, lambda L: sum(L) / len(L))

    def test_bootstrap_explicit_min_blocks_cannot_weaken_floor(self):
        by = {1: [0.0], 2: [1.0]}
        with self.assertRaises(ValueError):
            ek.day_block_bootstrap(by, lambda L: sum(L) / len(L), min_blocks=2)

    def test_bootstrap_report_provenance(self):
        metadata = {}
        ek.day_block_bootstrap({i: [i] for i in range(5)}, lambda L: sum(L) / len(L),
                               seed=7, reps=50, report=metadata)
        self.assertEqual((metadata["seed"], metadata["blocks"], metadata["block_unit"]), (7, 5, "day"))

    def test_bootstrap_enough_blocks_unchanged(self):
        by = {d: [float(d)] for d in range(10)}
        pt, lo, hi = ek.day_block_bootstrap(by, lambda L: sum(L) / len(L))
        self.assertAlmostEqual(pt, 4.5)
        self.assertLess(lo, pt)
        self.assertGreater(hi, pt)

    def test_profit_rejects_unknown_result(self):
        self.assertEqual(ek.profit("P", -110), 0.0)
        self.assertAlmostEqual(ek.profit("W", 150), 1.5)
        self.assertEqual(ek.profit("L", 150), -1.0)
        for bad in ("w", None, "VOID", ""):
            with self.assertRaises(ValueError):
                ek.profit(bad, -110)


if __name__ == "__main__":
    unittest.main()
