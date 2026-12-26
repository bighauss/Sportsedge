"""Tests for CBB capture CSV -> RUN IT bridge request converter. PAPER / 0u."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import unittest

from tools import cbb_capture_to_bridge as C
from tools import run_it_bridge as B

HEADER = ",".join(B.CBB_HEADER)


def _csv(*rows: str) -> str:
    return "\n".join([HEADER, *rows]) + "\n"


class TestCbbCaptureToBridge(unittest.TestCase):
    def test_valid_rows_roundtrip_through_run_it_bridge(self):
        raw = _csv(
            "CBB,Duke,UNC,SPREAD,-4.5,-110,-110,FG,,123456,2026-12-23T23:00:00Z,2026-12-23T18:00:00Z,dk_rendered,synthetic",
            "CBB,Duke,UNC,TOTAL,148.5,-112,-108,FG,,123456,2026-12-23T23:00:00Z,2026-12-23T18:00:00Z,dk_rendered,synthetic",
            "CBB,Duke,UNC,PLAYER_POINTS_AT_LEAST,15,-120,,FG,Cooper Flagg,123456,2026-12-23T23:00:00Z,2026-12-23T18:00:00Z,dk_rendered,synthetic",
        )
        res = C.convert_capture_csv_to_bridge_blocks(
            raw,
            request_id="cbb-2026-12-23-a",
            capture_source="screenshot",
            captured_utc="2026-12-23T18:05:00Z",
            max_rows_per_part=2,
        )
        self.assertEqual(res["status"], "PAPER_0U")
        self.assertEqual(res["attempted_rows"], 3)
        self.assertEqual(res["accepted_rows"], 3)
        self.assertEqual(res["skipped"], [])
        self.assertEqual(len(res["blocks"]), 2)
        self.assertEqual(res["blocks"][0]["part"], 1)
        self.assertEqual(res["blocks"][0]["parts"], 2)
        self.assertEqual(res["blocks"][1]["part"], 2)
        # Part 1 has header, Part 2 does not
        self.assertTrue(res["blocks"][0]["board_csv"].startswith(HEADER))
        self.assertFalse(res["blocks"][1]["board_csv"].startswith(HEADER))
        # Roundtrip through run_it_bridge.assemble_parts + normalize_cbb
        assembled = B.assemble(res["blocks"])
        now = datetime(2026, 12, 23, 18, 10, 0, tzinfo=timezone.utc)
        norm_csv, excluded, counts = B.normalize_cbb(assembled["board_csv"], assembled["captured_utc"], now)
        self.assertEqual(excluded, [])
        self.assertEqual(len(norm_csv.strip().splitlines()), 4)
        self.assertEqual([c.strip("\"") for c in norm_csv.strip().splitlines()[0].split(",")], B.CBB_HEADER)

    def test_permutation_determinism(self):
        r1 = "CBB,Kansas,Baylor,ML,,-140,120,FG,,9001,2026-12-23T23:00:00Z,2026-12-23T18:00:00Z,dk_rendered,s1"
        r2 = "CBB,Duke,UNC,SPREAD,-4.5,-110,-110,FG,,9002,2026-12-23T23:00:00Z,2026-12-23T18:00:00Z,dk_rendered,s2"
        r3 = "CBB,Duke,UNC,TOTAL,148.5,-110,-110,H1,,9002,2026-12-23T23:00:00Z,2026-12-23T18:00:00Z,dk_rendered,s3"
        a = C.convert_capture_csv_to_bridge_blocks(_csv(r1, r2, r3), "cbb-2026-12-23-d", "screenshot", "2026-12-23T18:05:00Z")
        b = C.convert_capture_csv_to_bridge_blocks(_csv(r3, r1, r2), "cbb-2026-12-23-d", "screenshot", "2026-12-23T18:05:00Z")
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))

    def test_fail_closed_invalid_rows_and_header(self):
        with self.assertRaises(ValueError) as ctx:
            C.convert_capture_csv_to_bridge_blocks("bad,header\n1,2\n", "cbb-2026-12-23-b", "screenshot", "2026-12-23T18:05:00Z")
        self.assertEqual(str(ctx.exception), "CAPTURE_HEADER_MISMATCH")

        with self.assertRaises(ValueError) as ctx2:
            C.convert_capture_csv_to_bridge_blocks(_csv(), "cbb-2026-12-23-b", "api_scrape", "2026-12-23T18:05:00Z")
        self.assertEqual(str(ctx2.exception), "INVALID_CAPTURE_SOURCE")

        bad = _csv(
            "NFL,Duke,UNC,SPREAD,-4.5,-110,-110,FG,,123456,2026-12-23T23:00:00Z,2026-12-23T18:00:00Z,dk_rendered,bad_sport",
            "CBB,Duke,UNC,SPREAD,-4.5,-110,,FG,,123456,2026-12-23T23:00:00Z,2026-12-23T18:00:00Z,dk_rendered,missing_opp",
            "CBB,Duke,UNC,SPREAD,-4.5,-110,-110,FG,,abc,2026-12-23T23:00:00Z,2026-12-23T18:00:00Z,dk_rendered,bad_event_id",
            "CBB,Duke,UNC,SPREAD,-4.5,-110,-110,FG,,123456,2026-12-23T17:00:00Z,2026-12-23T18:00:00Z,dk_rendered,post_tip",
            "CBB,Duke,UNC,SPREAD,-4.5,-110,-110,FG,,123456,2026-12-23T23:00:00Z,2026-12-23T18:00:00Z,dk_rendered,valid",
        )
        res = C.convert_capture_csv_to_bridge_blocks(bad, "cbb-2026-12-23-c", "muse", "2026-12-23T18:05:00Z")
        self.assertEqual(res["attempted_rows"], 5)
        self.assertEqual(res["accepted_rows"], 1)
        reasons = [s["reason"] for s in res["skipped"]]
        self.assertIn("ROW_SPORT", reasons)
        self.assertIn("ROW_MISSING_OPPOSING_PRICE", reasons)
        self.assertIn("ROW_EVENT_IDENTITY", reasons)
        self.assertIn("ROW_CAPTURED_AFTER_START", reasons)


if __name__ == "__main__":
    unittest.main()
