"""NFL point-in-time warehouse capture (synthetic bytes; PAPER / 0u)."""
import json, os, stat, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import warehouse as W

A = b"season,week,team\n2026,14,KC\n2026,14,BUF\n"
B = b"season,week,team\n2026,14,KC\n2026,14,BUF\n2026,15,KC\n"
C = b"season,wk,team\n2026,14,KC\n"


class Capture(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.url = "https://example.invalid/x.csv"

    def test_stores_original_bytes_privately_with_receipt(self):
        r = W.capture("injuries_2026", A, "2026-12-13T01:00:00Z", self.url, self.d)
        f = Path(self.d) / r["file"]
        self.assertEqual(f.read_bytes(), A)
        self.assertEqual(stat.S_IMODE(os.stat(f).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(self.d).st_mode), 0o700)
        self.assertEqual((r["rows"], r["bytes"], r["status"]), (2, len(A), "NEW"))
        self.assertEqual(r["sha256"], W.sha(A))
        self.assertEqual(r["columns"], ["season", "week", "team"])

    def test_unchanged_bytes_are_recorded_not_restored(self):
        W.capture("t", A, "2026-12-13T01:00:00Z", self.url, self.d)
        r = W.capture("t", A, "2026-12-13T02:00:00Z", self.url, self.d)
        self.assertEqual(r["status"], "UNCHANGED")
        self.assertEqual(len(list((Path(self.d) / "t").iterdir())), 1)
        self.assertEqual(len(W.receipts(self.d)), 2)

    def test_header_change_is_flagged(self):
        W.capture("t", A, "2026-12-13T01:00:00Z", self.url, self.d)
        self.assertEqual(W.capture("t", C, "2026-12-13T02:00:00Z", self.url, self.d)["status"], "NEW_HEADER_CHANGED")

    def test_duplicate_or_naive_observation_rejected(self):
        W.capture("t", A, "2026-12-13T01:00:00Z", self.url, self.d)
        with self.assertRaises(W.Reject):
            W.capture("t", B, "2026-12-13T01:00:00Z", self.url, self.d)
        with self.assertRaises(W.Reject):
            W.capture("t", B, "2026-12-13T03:00:00", self.url, self.d)

    def test_binary_tables_have_no_row_count(self):
        r = W.capture("ngs", b"\x1f\x8b\x08junk", "2026-12-13T01:00:00Z", self.url + ".gz", self.d)
        self.assertIsNone(r["rows"]); self.assertIsNone(r["columns"])


class PointInTime(unittest.TestCase):
    def test_as_of_returns_latest_capture_strictly_before(self):
        d = tempfile.mkdtemp(); u = "https://example.invalid/x.csv"
        W.capture("t", A, "2026-12-13T01:00:00Z", u, d)
        W.capture("t", B, "2026-12-13T03:00:00Z", u, d)
        self.assertIsNone(W.as_of(d, "t", "2026-12-13T01:00:00Z"))
        self.assertEqual(W.as_of(d, "t", "2026-12-13T02:59:59Z")[1], A)
        self.assertEqual(W.as_of(d, "t", "2026-12-13T05:00:00Z")[1], B)

    def test_as_of_cannot_see_subsecond_capture_early(self):
        with tempfile.TemporaryDirectory() as d:
            url = "https://example.invalid/x.csv"
            r = W.capture("t", A, "2026-12-13T01:00:00.700Z", url, d)
            self.assertIsNone(W.as_of(d, "t", "2026-12-13T01:00:00.500Z"))
            self.assertIsNone(W.as_of(d, "t", "2026-12-13T01:00:00.700Z"))
            self.assertEqual(W.as_of(d, "t", "2026-12-13T01:00:00.701Z")[1], A)
            self.assertEqual(W._utc(r["observed_utc"]).microsecond, 700000)

    def test_mixed_precision_receipts_sort_by_instant_and_reuse_latest(self):
        with tempfile.TemporaryDirectory() as d:
            url = "https://example.invalid/x.csv"
            first = W.capture("t", A, "2026-12-13T01:00:00Z", url, d)
            second = W.capture("t", B, "2026-12-12T19:00:00.700-06:00", url, d)
            self.assertEqual(W.as_of(d, "t", "2026-12-13T01:00:00.700Z")[1], A)
            self.assertEqual(W.as_of(d, "t", "2026-12-13T01:00:00.800Z")[1], B)
            unchanged = W.capture("t", B, "2026-12-13T01:00:00.900Z", url, d)
            self.assertEqual(unchanged["status"], "UNCHANGED")
            self.assertEqual(unchanged["file"], second["file"])
            self.assertNotEqual(first["file"], second["file"])
            with self.assertRaisesRegex(W.Reject, "DUPLICATE_CAPTURE_TIME"):
                W.capture("t", C, "2026-12-13T01:00:00.700000Z", url, d)

    def test_as_of_detects_tampered_file(self):
        d = tempfile.mkdtemp(); r = W.capture("t", A, "2026-12-13T01:00:00Z", "https://example.invalid/x.csv", d)
        p = Path(d) / r["file"]; os.chmod(p, 0o600); p.write_bytes(B)
        with self.assertRaises(W.Reject):
            W.as_of(d, "t", "2026-12-14T00:00:00Z")


class Catalog(unittest.TestCase):
    def test_catalog_urls_are_nflverse_releases_only(self):
        for name, url in W.catalog([2025, 2026]).items():
            self.assertTrue(url.startswith("https://github.com/nflverse/nflverse-data/releases/download/"), name)
        self.assertIn("injuries_2026", W.catalog([2026]))
        self.assertIn("officials", W.catalog([2026]))


if __name__ == "__main__":
    unittest.main()
