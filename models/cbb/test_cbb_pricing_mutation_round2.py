"""Hand-worked values and edges for cbb_pricing that deliberate breaks passed unseen. PAPER / 0u. Made-up prices."""
import datetime as dt, os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cbb_pricing as PR  # noqa: E402

UTC = dt.timezone.utc


class Values(unittest.TestCase):
    def test_moneyline_moves_from_the_market_by_the_margin_gap_in_points(self):
        # z(.60) = .253347; .253347 * 12.5 = 3.16684 points; / 7.8 = .406005; logistic(.406005) = .600130
        out = PR.market_anchored_ml({"home": .6, "away": .4}, {"home": .5, "away": .5}, ("home", "away"), {"sd_margin": 12.5})
        self.assertAlmostEqual(out["home"], .600130, 5)
        self.assertAlmostEqual(out["home"] + out["away"], 1.0, 12)
        # a 5% dog the model calls 10%: gap (-1.281552 + 1.644854) * 12.5 = 4.54128; logit .05 = -2.944439; + .582215
        out = PR.market_anchored_ml({"home": .1, "away": .9}, {"home": .05, "away": .95}, ("home", "away"), {"sd_margin": 12.5})
        self.assertAlmostEqual(out["home"], .086096, 4)

    def test_moneyline_survives_a_certain_side(self):
        out = PR.market_anchored_ml({"home": 1.0, "away": 0.0}, {"home": .9, "away": .1}, ("home", "away"), {"sd_margin": 12.5})
        self.assertTrue(.9 < out["home"] < 1)

    def test_blowout_is_a_spread_beyond_the_limit_only(self):
        cfg = {"blowout_spread_abs": 15.0}
        self.assertEqual([PR.is_blowout(m, x, cfg) for m, x in (("spread", -15.5), ("spread", 15.0), ("total", 150.5), ("spread", None))],
                         [True, False, False, False])


class Edges(unittest.TestCase):
    def test_rung_price_size_and_bounds_hold_on_both_sides(self):
        r = lambda line, a, b, kind="alt_spread": PR._rung(dict(line=line, price_a=a, price_b=b), kind)
        self.assertIsNone(r("-60", "-110", "-110")[1])
        for bad in ("-60.5", "60.5", "nan", "inf"):
            self.assertIn("LINE_OUT_OF_RANGE", r(bad, "-110", "-110")[1])
        self.assertIsNone(r("5", "-5000", "+2500")[1])
        for a, b in (("-5001", "+2500"), ("+2500", "-5001")):
            self.assertIn("IMPLAUSIBLE", r("5", a, b)[1])
        self.assertIn("NOVIG_SUM", r("5", "+102", "+102")[1])        # .9901: paying more than even both ways
        self.assertIsNone(r("5", "+100", "+100")[1])

    def test_capture_clock_edges(self):
        tip, f = "2026-12-05T20:00:00Z", dt.datetime(2026, 12, 5, 19, 0, tzinfo=UTC)
        why = lambda cap, freeze=f: (PR.capture_reason(cap, tip, freeze, 24.0) or "ok").split(":")[0]
        self.assertEqual(why("2026-12-05T20:00:00Z", dt.datetime(2026, 12, 5, 21, 0, tzinfo=UTC)), "CAPTURED_AFTER_TIP")
        self.assertEqual(why("2026-12-05T19:00:00Z"), "ok")
        self.assertEqual(why("2026-12-05T19:00:01Z"), "CAPTURED_AFTER_FREEZE")
        self.assertEqual(why("2026-12-04T19:00:00Z"), "ok")
        self.assertEqual(why("2026-12-04T18:59:59Z"), "STALE_QUOTE")


if __name__ == "__main__":
    unittest.main()
