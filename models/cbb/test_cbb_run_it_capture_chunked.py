"""Chunked CBBD season capture: the single season-to-date GET was truncated at the provider's
3000-row page (Dec 21 2026: box scores stopped at Nov 28, 1103 of 2596 finals had no possessions).
Synthetic transport only; no network."""
import json, os, sys, tempfile, unittest
import urllib.parse
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cbb_run_it as R  # noqa: E402


def fake_get(rows_for_window):
    calls = []
    def get(url, key=None):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
        calls.append(q)
        return json.dumps(rows_for_window(q["startDateRange"], q["endDateRange"])).encode()
    return get, calls


class CaptureChunked(unittest.TestCase):
    def run_capture(self, rows_for_window, start="2026-11-01T06:00:00Z", end="2026-11-22T06:00:00Z"):
        d = tempfile.mkdtemp(); os.chmod(d, 0o700)
        get, calls = fake_get(rows_for_window)
        rows, rec = R.capture_chunked("cbbd_games_teams", R.BOX_URL, {"season": 2027}, start, end, d, get=get)
        return d, rows, rec, calls

    def test_windows_cover_range_and_parts_archived(self):
        d, rows, rec, calls = self.run_capture(lambda s, e: [{"gameId": s, "teamId": 1}])
        self.assertEqual([c["startDateRange"] for c in calls],
                         ["2026-11-01T06:00:00Z", "2026-11-08T06:00:00Z", "2026-11-15T06:00:00Z"])
        self.assertEqual(calls[-1]["endDateRange"], "2026-11-22T06:00:00Z")
        self.assertTrue(all(c["season"] == "2027" for c in calls))
        self.assertEqual(len(rec["parts"]), 3)
        for i, p in enumerate(rec["parts"]):
            self.assertEqual(R.sha((Path(d) / f"cbbd_games_teams.part{i:02d}.raw.json").read_bytes()), p["sha256"])
        merged = (Path(d) / "cbbd_games_teams.raw.json").read_bytes()
        self.assertEqual(R.sha(merged), rec["sha256"]); self.assertEqual(json.loads(merged), rows)
        self.assertEqual(oct(os.stat(Path(d) / "cbbd_games_teams.raw.json").st_mode & 0o777), "0o600")

    def test_overlapping_boundary_rows_deduplicated(self):
        same = [{"gameId": 7, "teamId": 1}, {"gameId": 7, "teamId": 2}]
        _, rows, _, _ = self.run_capture(lambda s, e: same)
        self.assertEqual(rows, same)

    def test_full_provider_page_fails_closed(self):
        with self.assertRaises(R.Hold) as cm:
            self.run_capture(lambda s, e: [{"gameId": i, "teamId": 1} for i in range(R.PROVIDER_ROW_CAP)])
        self.assertIn("TRUNCATED", str(cm.exception))

    def test_non_list_payload_fails_closed(self):
        d = tempfile.mkdtemp()
        with self.assertRaises(R.Hold):
            R.capture_chunked("cbbd_games_season", "https://x", {}, "2026-11-01T00:00:00Z", "2026-11-02T00:00:00Z", d,
                              get=lambda url, key=None: b'{"error":"x"}')


if __name__ == "__main__":
    unittest.main()
