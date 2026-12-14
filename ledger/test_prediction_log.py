"""Regression tests for ledger/prediction_log.py (GROK-PROJ-D2 price validation, GROK-PROJ-D3 pregame clock)."""
import io, math, os, sys, unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import prediction_log as pl


class NoVigPriceValidation(unittest.TestCase):
    def test_valid(self):
        self.assertAlmostEqual(pl.novig_two_way(-110, -110), 0.5)
        self.assertAlmostEqual(pl.novig_two_way("+150", "-170"), 0.38848920863, 9)
        self.assertAlmostEqual(pl.novig_two_way(-100, 100), 0.5)

    def test_invalid_prices_refused(self):
        for bad in (0, 50, -99, 99.5, float("nan"), float("inf"), True, None, "", "abc", "+-150"):
            with self.assertRaises(ValueError, msg=repr(bad)):
                pl.novig_two_way(bad, -110)
            with self.assertRaises(ValueError, msg=repr(bad)):
                pl.novig_two_way(-110, bad)

    def test_profit_refuses_invalid_price(self):
        self.assertAlmostEqual(pl._profit("-110", "W"), 100 / 110)
        self.assertEqual(pl._profit("+300", "L"), -1.0)
        for bad in ("0", "50", "nan", ""):
            with self.assertRaises(ValueError):
                pl._profit(bad, "W")


def _row(ts, start, result="W", model_p="0.60", mkt="0.50", price="-110"):
    return dict(ts_utc=ts, sport="CBB", game="A@B", start_utc=start, market="spread", pick="A",
                price_american=price, model_p=model_p, market_p_novig=mkt, result=result)


class PregameClock(unittest.TestCase):
    def count(self, rows):
        buf = io.StringIO()
        with redirect_stdout(buf):
            pl.audit(rows)
        first = buf.getvalue().splitlines()[0]
        return int(first.split(":")[1])

    def test_offset_start_time_pregame_row_kept(self):
        # start 22:00 CT == 04:00Z next day; logged 03:30Z -> pregame, must be kept
        self.assertEqual(self.count([_row("2026-12-03T03:30:00+00:00", "2026-12-02T22:00:00-06:00")]), 1)

    def test_offset_ts_after_start_excluded(self):
        # logged 22:30 CT (04:30Z) for a 04:00Z start -> after start, must be excluded
        self.assertEqual(self.count([_row("2026-12-02T22:30:00-06:00", "2026-12-03T04:00:00Z")]), 0)

    def test_naive_or_bad_clock_excluded(self):
        self.assertEqual(self.count([_row("2026-12-03T03:30:00", "2026-12-03T04:00:00Z"),
                                     _row("garbage", "2026-12-03T04:00:00Z"),
                                     _row("2026-12-03T03:30:00Z", "")]), 0)

    def test_plain_utc_still_works(self):
        self.assertEqual(self.count([_row("2026-12-03T03:30:00+00:00", "2026-12-03T04:00:00Z"),
                                     _row("2026-12-03T04:00:00+00:00", "2026-12-03T04:00:00Z")]), 1)


if __name__ == "__main__":
    unittest.main()
