"""Fail-closed tests for Sleeper state capture."""
import json, os, tempfile, unittest
from pathlib import Path
import sleeper_state as ss

class TestSleeperState(unittest.TestCase):
    def test_empty_payload(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ss.Reject) as cm:
                ss.take(b"{}", "2026-12-13T09:00:00Z", d)
            self.assertEqual(str(cm.exception), "EMPTY_PAYLOAD")

    def test_missing_keys(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ss.Reject) as cm:
                ss.take(b'{"foo": 1}', "2026-12-13T09:00:00Z", d)
            self.assertEqual(str(cm.exception), "MISSING_KEYS")

    def test_bad_json(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ss.Reject) as cm:
                ss.take(b"not json", "2026-12-13T09:00:00Z", d)
            self.assertEqual(str(cm.exception), "BAD_JSON")

    def test_bad_week_cases(self):
        cases = [
            (b'{"season":"2026","week":null}', "BAD_WEEK"),
            (b'{"season":"2026","week":"abc"}', "BAD_WEEK"),
            (b'{"season":"2026","week":99}', "BAD_WEEK"),
            (b'{"season":"2026","week":true}', "BAD_WEEK"),
            (b'{"season":"2026","week":false}', "BAD_WEEK"),
        ]
        for raw, code in cases:
            with tempfile.TemporaryDirectory() as d:
                with self.assertRaises(ss.Reject) as cm:
                    ss.take(raw, "2026-12-13T09:00:00Z", d)
                self.assertEqual(str(cm.exception), code)

    def test_season_mismatch(self):
        raw = b'{"season":"2025","week":14}'
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ss.Reject) as cm:
                ss.take(raw, "2026-12-13T09:00:00Z", d)
            self.assertEqual(str(cm.exception), "SEASON_MISMATCH")

    def test_valid_capture(self):
        raw = json.dumps({"season": "2026", "week": 14, "display_week": 14, "league_season": "2026"}).encode()
        with tempfile.TemporaryDirectory() as d:
            r = ss.take(raw, "2026-12-13T09:00:00Z", d)
            self.assertEqual(r["season"], "2026")
            self.assertEqual(r["week"], 14)
            self.assertTrue(Path(d, r["file"]).exists())
            self.assertTrue(Path(d, "state_receipts.jsonl").exists())

    def test_rejection_preserves_prior_receipt(self):
        good = json.dumps({"season": "2026", "week": 14}).encode()
        bad = b'{"season":"2026","week":true}'
        with tempfile.TemporaryDirectory() as d:
            ss.take(good, "2026-12-13T09:00:00Z", d)
            prior = (Path(d) / "state_receipts.jsonl").read_text()
            with self.assertRaises(ss.Reject):
                ss.take(bad, "2026-12-13T09:01:00Z", d)
            self.assertEqual((Path(d) / "state_receipts.jsonl").read_text(), prior)
            self.assertEqual(len(list(Path(d).glob("sleeper_state_*.json"))), 1)

    def test_january_playoff_rollover(self):
        # January 2027 playoff capture must accept season 2026 and reject 2027.
        good = json.dumps({"season": "2026", "week": 18}).encode()
        bad = json.dumps({"season": "2027", "week": 18}).encode()
        with tempfile.TemporaryDirectory() as d:
            r = ss.take(good, "2027-01-10T18:00:00Z", d)
            self.assertEqual(r["season"], "2026")
            self.assertEqual(r["week"], 18)
            self.assertTrue(Path(d, r["file"]).exists())
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ss.Reject) as cm:
                ss.take(bad, "2027-01-10T18:00:00Z", d)
            self.assertEqual(str(cm.exception), "SEASON_MISMATCH")

    def test_february_postseason_rollover(self):
        # February 2027 Super Bowl / postseason must accept season 2026 and reject 2027.
        good = json.dumps({"season": "2026", "week": 22}).encode()
        bad = json.dumps({"season": "2027", "week": 22}).encode()
        with tempfile.TemporaryDirectory() as d:
            r = ss.take(good, "2027-02-14T18:00:00Z", d)
            self.assertEqual(r["season"], "2026")
            self.assertEqual(r["week"], 22)
            self.assertTrue(Path(d, r["file"]).exists())
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ss.Reject) as cm:
                ss.take(bad, "2027-02-14T18:00:00Z", d)
            self.assertEqual(str(cm.exception), "SEASON_MISMATCH")

if __name__ == "__main__":
    unittest.main()
