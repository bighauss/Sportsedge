import tempfile, unittest
from pathlib import Path


class RebuildContaminatedTests(unittest.TestCase):
    def test_refuses_same_root(self):
        from research.odds_sources import rebuild_contaminated as rc
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(SystemExit):
                rc.main(["--old", d, "--new", d, "--only"])

    def test_audit_flags_holdout_by_et_and_mislabel(self):
        import pandas as pd
        from research.odds_sources import rebuild_contaminated as rc
        rows = pd.DataFrame({
            "sport": ["CBB", "CBB", "NFL"],
            "source_event_id": ["a:1", "b:1", "c:1"],
            # 2026-12-02 02:00Z is 2026-12-01 21:00 ET -> inside holdout; 2026-11-10 03:00Z is 11-09 ET -> outside
            "commence_utc": ["2026-12-02T02:00:00Z", "2026-11-10T03:00:00Z", "2024-09-08T17:00:00Z"],
            "game_date": ["2026-12-02", "2026-11-09", "2024-09-08"],
            "timestamp_utc": ["2026-12-02T01:00:00Z", None, "2024-09-08T18:00:00Z"],
            "close_trust": ["x", "x", "verified_pregame_timestamp"],
            "source_file": ["f", "f", "mlb_graded_props.csv"],
        })
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "t.parquet"
            rows.to_parquet(p, index=False)
            a = rc.audit(p)
        self.assertEqual(a["cbb_rows_in_spent_holdout_by_ET"], 1)
        self.assertEqual(a["cbb_events_in_spent_holdout_by_ET"], 1)
        self.assertEqual(a["game_date_not_ET_commence_date"], 1)
        self.assertEqual(a["pregame_trusted_but_not_before_commence"], 1)
        self.assertEqual(a["propline_sport_mislabelled"], 1)


if __name__ == "__main__":
    unittest.main()
