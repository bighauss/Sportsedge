import unittest

from research.proj_challengers.cbb_xbook import xbook as xb


class XBook(unittest.TestCase):
    def test_consensus_needs_three_books(self):
        self.assertIsNone(xb.consensus([-5.5, -6.0]))
        self.assertEqual(xb.consensus([-5.5, -6.0, -6.5]), -6.0)
        self.assertEqual(xb.consensus([-5.5, None, float("nan"), -6.0, -7.0]), -6.0)

    def test_signal_spread_direction(self):
        # others make home a bigger favourite than DK -> back home at DK
        self.assertEqual(xb.signal("spread", -5.5, -7.0, 1.0), "home")
        self.assertEqual(xb.signal("spread", -5.5, -4.0, 1.0), "away")
        self.assertIsNone(xb.signal("spread", -5.5, -6.0, 1.0))
        self.assertEqual(xb.signal("spread", -5.5, -6.5, 1.0), "home")  # exactly T qualifies

    def test_signal_total_direction(self):
        self.assertEqual(xb.signal("total", 140.5, 142.0, 1.0), "over")
        self.assertEqual(xb.signal("total", 140.5, 139.0, 1.0), "under")
        self.assertIsNone(xb.signal("total", None, 139.0, 1.0))
        with self.assertRaises(ValueError):
            xb.signal("ml", 1, 3, 1.0)

    def test_signed_result_and_push(self):
        self.assertEqual(xb.signed_result("spread", "home", -5.0, 75, 70), 0)   # push
        self.assertGreater(xb.signed_result("spread", "home", -5.5, 76, 70), 0)
        self.assertGreater(xb.signed_result("spread", "away", -5.5, 75, 70), 0)
        self.assertEqual(xb.signed_result("total", "over", 140.0, 70, 70), 0)
        self.assertGreater(xb.signed_result("total", "under", 140.5, 70, 70), 0)

    def test_p_side_consistent(self):
        p_h = xb.p_side("spread", "fg", "home", -5.5, -7.0)
        p_a = xb.p_side("spread", "fg", "away", -5.5, -7.0)
        self.assertGreater(p_h, 0.5); self.assertAlmostEqual(p_h + p_a, 1.0)
        self.assertAlmostEqual(xb.p_side("total", "fg", "over", 140.0, 140.0), 0.5)

    def test_first_period_parsing(self):
        self.assertEqual(xb.first_period("[{'displayValue': '48', 'period': 1.0, 'value': 48.0}\n {'value': 52.0}]"), 48.0)
        self.assertEqual(xb.first_period([{"value": 37.0}, {"value": 31.0}]), 37.0)
        for bad in (None, "[]", [], [{}], [{"value": None}]):
            self.assertIsNone(xb.first_period(bad))


if __name__ == "__main__":
    unittest.main()
