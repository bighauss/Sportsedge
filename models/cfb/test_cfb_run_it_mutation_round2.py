"""Edges of the CFB runner's guards that deliberate breaks passed unseen. PAPER / 0u. Made-up prices."""
import datetime as dt, os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cfb_run_it as R  # noqa: E402

UTC = dt.timezone.utc
NOW = dt.datetime(2026, 12, 26, 18, 0, tzinfo=UTC)


class Quotes(unittest.TestCase):
    def test_price_size_is_checked_on_both_sides(self):
        self.assertIsNone(R.quote_sanity(-5000, 2500))
        for a, b in ((-5001, 2500), (2500, -5001)):
            self.assertIn("IMPLAUSIBLE", R.quote_sanity(a, b))

    def test_overround_bounds(self):
        self.assertIsNone(R.quote_sanity(100, 100))
        self.assertIn("NOVIG_SUM", R.quote_sanity(102, 102))        # .9901: both sides pay more than even
        self.assertIsNone(R.quote_sanity(-166, -166))               # 1.2481
        self.assertIn("NOVIG_SUM", R.quote_sanity(-170, -170))      # 1.2593

    def test_line_numbers(self):
        self.assertEqual((R._line_number(.5, False), R._line_number("-3.5", True), R._line_number(0, True)), (.5, -3.5, 0))
        for v, signed in ((float("inf"), True), (float("nan"), True), (0, False), (-1.5, False), (3.25, True), (True, True)):
            with self.assertRaises((ValueError, OverflowError)):
                R._line_number(v, signed)


class Kickoff(unittest.TestCase):
    def test_text_clock_is_matched_on_the_day_before_and_after(self):
        ko = dt.datetime(2026, 11, 22, 5, 55, tzinfo=UTC)             # 11:55 PM CT on the 21st
        self.assertEqual(R.kickoff_ct_gap("12:05 AM", ko), 600)       # the day after
        ko = dt.datetime(2026, 11, 22, 6, 5, tzinfo=UTC)              # 12:05 AM CT on the 22nd
        self.assertEqual(R.kickoff_ct_gap("11:55 PM", ko), 600)       # the day before


class Clocks(unittest.TestCase):
    def eligible(self, reviewed):
        got = R.eligibility({"injuries": [], "injuries_reviewed_utc": reviewed, "injury_teams_reviewed": ["A", "B"]}, NOW, ["A", "B"])
        return [r.split(":")[0] for r in got["reasons"] if r.startswith("INJURY_REVIEW")]

    def test_injury_review_age(self):
        self.assertEqual(self.eligible("2026-12-26T18:00:00Z"), [])
        self.assertEqual(self.eligible("2026-12-26T18:00:01Z"), ["INJURY_REVIEW_FUTURE"])
        self.assertEqual(self.eligible("2026-12-26T12:00:00Z"), [])
        self.assertEqual(self.eligible("2026-12-26T11:59:59Z"), ["INJURY_REVIEW_STALE"])

    def test_latest_observation_uses_every_source(self):
        t = lambda h: dt.datetime(2026, 12, 26, h, tzinfo=UTC)
        self.assertIsNone(R._observed_max(None, {}, None))
        self.assertEqual(R._observed_max([{"observed_utc": "2026-12-26T10:00:00Z"}, "junk"], {"captured": "2026-12-26T11:00:00Z"}, None), t(11))
        self.assertEqual(R._observed_max([], {}, t(12)), t(12))
        self.assertEqual(R._observed_max([], {}, "2026-12-26T13:00:00Z"), t(13))
        self.assertIsNone(R._observed_max([], {}, dt.datetime(2026, 12, 26, 12)))      # no zone: not an instant


if __name__ == "__main__":
    unittest.main()
