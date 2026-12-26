"""CFB DK CSV intake: exact provider observation instant vs CT minute text (Dot's #859 review). PAPER / 0u."""
import datetime as dt
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cfb_dk_csv_intake as I  # noqa: E402

UTC = dt.timezone.utc


class Observed(unittest.TestCase):
    def test_exact_instant_wins_in_the_fall_back_hour(self):
        r = {"capture_time_ct": "1:31 AM", "observed_utc": "2026-11-01T07:30:10Z"}
        self.assertEqual(I.row_observed("2026-11-01", r), dt.datetime(2026, 11, 1, 7, 30, 10, tzinfo=UTC))

    def test_minute_text_alone_in_the_fall_back_hour_is_refused(self):
        with self.assertRaises(ValueError):
            I.row_observed("2026-11-01", {"capture_time_ct": "1:31 AM"})

    def test_wrong_capture_date_cannot_backdate_a_provider_row(self):
        r = {"capture_time_ct": "8:16 AM", "observed_utc": "2026-12-26T14:15:20Z"}
        self.assertEqual(I.row_observed("2026-12-26", r), dt.datetime(2026, 12, 26, 14, 15, 20, tzinfo=UTC))
        with self.assertRaises(ValueError):
            I.row_observed("2026-12-25", r)

    def test_minute_text_that_disagrees_with_the_instant_is_refused(self):
        with self.assertRaises(ValueError):
            I.row_observed("2026-12-26", {"capture_time_ct": "8:15 AM", "observed_utc": "2026-12-26T14:15:20Z"})

    def test_owner_rows_without_the_column_are_unchanged(self):
        self.assertEqual(I.row_observed("2026-12-26", {"capture_time_ct": "8:15 AM"}),
                         dt.datetime(2026, 12, 26, 14, 15, tzinfo=UTC))
        self.assertEqual(I.row_observed("2026-12-26", {"capture_time_ct": "8:15 AM", "observed_utc": " "}),
                         dt.datetime(2026, 12, 26, 14, 15, tzinfo=UTC))


if __name__ == "__main__":
    unittest.main()
