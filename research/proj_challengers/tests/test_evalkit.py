import unittest
from datetime import date

from research.proj_challengers.common import evalkit as ek


class EvalKit(unittest.TestCase):
    def test_spent_holdout_guard(self):
        with self.assertRaises(ek.SpentHoldoutError):
            ek.guard_spent("CBB", [date(2026, 11, 9), date(2026, 11, 10)])
        with self.assertRaises(ek.SpentHoldoutError):
            ek.guard_spent("CBB", [date(2026, 12, 1)])
        self.assertEqual(ek.guard_spent("CBB", [date(2026, 11, 9), date(2026, 12, 2)]), 0)
        self.assertEqual(ek.guard_spent("MLB", [date(2026, 11, 15)]), 0)

    def test_american(self):
        self.assertAlmostEqual(ek.american_to_decimal(-110), 1.909090909, 6)
        self.assertAlmostEqual(ek.american_to_decimal(150), 2.5)
        for bad in (None, True, 0, 50, -99, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                ek.american_to_decimal(bad)

    def test_novig_sums_to_one(self):
        a, b = ek.novig_pair(-110, -110)
        self.assertAlmostEqual(a, 0.5); self.assertAlmostEqual(a + b, 1.0)
        a, b = ek.novig_pair(-200, 170)
        self.assertGreater(a, 0.6); self.assertAlmostEqual(a + b, 1.0)

    def test_grade_and_profit_push(self):
        self.assertEqual(ek.grade_cover(0), "P"); self.assertEqual(ek.profit("P", -110), 0.0)
        self.assertEqual(ek.profit("L", 300), -1.0)
        self.assertAlmostEqual(ek.profit("W", -110), 100 / 110)

    def test_metrics(self):
        self.assertAlmostEqual(ek.brier([0.5, 0.5], [1, 0]), 0.25)
        self.assertAlmostEqual(ek.logloss([0.5], [1]), 0.693147, 5)
        self.assertLess(ek.logloss([1.0], [0]), 20)  # clipped, finite
        cal = ek.calibration([0.1, 0.2, 0.8, 0.9] * 10, [0, 0, 1, 1] * 10, bins=4)
        self.assertGreater(cal["slope"], 1.0)

    def test_bootstrap_day_blocks_deterministic(self):
        by = {date(2025, 1, d): [d % 3 - 1] for d in range(1, 21)}
        r1 = ek.day_block_bootstrap(by, lambda L: sum(L) / len(L), reps=200)
        r2 = ek.day_block_bootstrap(by, lambda L: sum(L) / len(L), reps=200)
        self.assertEqual(r1, r2); self.assertLessEqual(r1[1], r1[0]); self.assertLessEqual(r1[0], r1[2])
        with self.assertRaises(ValueError):
            ek.day_block_bootstrap({}, len)


if __name__ == "__main__":
    unittest.main()
