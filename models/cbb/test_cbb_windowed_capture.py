"""D1 regression: CBBD season captures must never accept a possibly truncated (3,000-row) page."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cbb_run_it as R  # noqa: E402

T0 = datetime(2026, 11, 1, tzinfo=timezone.utc)
# 4,000 synthetic games, one per 15 minutes: a single season-to-date page would be truncated.
GAMES = [{"id": i, "startDate": (T0 + timedelta(minutes=15 * i)).strftime("%Y-%m-%dT%H:%M:%S.000Z")} for i in range(4000)]


def fake_get(calls, cap=3000, rows=GAMES):
    def get(url, key=None):
        q = parse_qs(urlparse(url).query)
        lo, hi = R.parse_z(q["startDateRange"][0]), R.parse_z(q["endDateRange"][0])
        hit = [g for g in rows if lo <= R.parse_z(g["startDate"]) <= hi]
        calls.append(len(hit))
        return json.dumps(hit[:cap]).encode()      # provider silently truncates at the cap
    return get


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def cap(self, **kw):
        calls = []
        rows, rec = R.capture_windowed("cbbd_games_season", "https://example.invalid/games", {"season": 2027},
                                       "2026-11-01T00:00:00Z", "2026-12-31T00:00:00Z", self.d,
                                       get=kw.pop("get", None) or fake_get(calls), **kw)
        return rows, rec, calls

    def test_single_get_would_truncate(self):
        calls = []
        b = fake_get(calls)("https://x.invalid/?startDateRange=2026-11-01T00:00:00Z&endDateRange=2026-12-31T00:00:00Z")
        self.assertEqual(len(json.loads(b)), 3000)          # the Dec 19 failure mode: exactly the cap

    def test_windowed_capture_is_complete_and_unique(self):
        rows, rec, calls = self.cap()
        self.assertEqual(sorted(r["id"] for r in rows), list(range(4000)))
        self.assertEqual(rec["merged_rows"], 4000)
        self.assertTrue(all(w["rows"] < 3000 for w in rec["windows"]))
        self.assertGreaterEqual(len(calls), 3)               # first page hit the cap and was split

    def test_merged_file_matches_receipt_and_windows_kept(self):
        rows, rec, _ = self.cap()
        merged = open(os.path.join(self.d, "cbbd_games_season.raw.json"), "rb").read()
        self.assertEqual(R.sha(merged), rec["sha256"])
        self.assertEqual(json.loads(merged), rows)
        for i, w in enumerate(rec["windows"]):
            self.assertEqual(R.sha(open(os.path.join(self.d, f"cbbd_games_season.w{i}.raw.json"), "rb").read()), w["sha256"])

    def test_unsplittable_full_page_holds(self):
        same_tip = [{"id": i, "startDate": "2026-11-01T00:00:00.000Z"} for i in range(3500)]
        with self.assertRaises(R.Hold) as e:
            self.cap(get=fake_get([], rows=same_tip))
        self.assertIn("PROVIDER_ROW_CAP_UNSPLITTABLE", str(e.exception))

    def test_conflicting_duplicate_holds(self):
        rows, _, _ = self.cap(get=lambda u, k=None: json.dumps([{"id": 1, "x": 1}]).encode())
        self.assertEqual(len(rows), 1)                       # identical repeats are kept once
        calls = {"n": 0}
        def split_then_conflict(url, key=None):
            calls["n"] += 1
            if calls["n"] == 1:
                return json.dumps([{"id": i} for i in range(3000)]).encode()
            return json.dumps([{"id": 1, "x": calls["n"]}]).encode()
        with self.assertRaises(R.Hold) as e:
            self.cap(get=split_then_conflict)
        self.assertIn("CONFLICTING_DUPLICATE", str(e.exception))

    def test_box_identity_is_game_and_team(self):
        boxes = [{"gameId": 7, "teamId": t, "startDate": "2026-11-02T00:00:00.000Z"} for t in (1, 2)]
        rows, _ = R.capture_windowed("cbbd_games_teams", "https://example.invalid/games/teams", {"season": 2027},
                                     "2026-11-01T00:00:00Z", "2026-11-03T00:00:00Z", self.d,
                                     get=lambda u, k=None: json.dumps(boxes).encode(),
                                     ident=lambda r: (r.get("gameId"), r.get("teamId")))
        self.assertEqual(len(rows), 2)


if __name__ == "__main__":
    unittest.main()
