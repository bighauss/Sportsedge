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

    def test_valid_capture(self):
        raw = json.dumps({"season": "2026", "week": 14, "display_week": 14, "league_season": "2026"}).encode()
        with tempfile.TemporaryDirectory() as d:
            r = ss.take(raw, "2026-12-13T09:00:00Z", d)
            self.assertEqual(r["season"], "2026")
            self.assertEqual(r["week"], 14)
            self.assertTrue(Path(d, r["file"]).exists())
            self.assertTrue(Path(d, "state_receipts.jsonl").exists())

if __name__ == "__main__":
    unittest.main()
