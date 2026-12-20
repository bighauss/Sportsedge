"""Synthetic native build-to-private-report C1H lineage regressions."""
import copy
import tempfile
import unittest

import cbb_run_it as R
import cbbd_paper_synthetic as S
import test_cbb_run_it as T
from test_cbb_c1h_lineage import board

EARLY = "2026-11-21T14:30:00Z"
LATER = "2026-11-21T14:40:00Z"


class C1HReportLineage(unittest.TestCase):
    def built(self, mode):
        b = board()
        for r in b:
            r.pop("game_id")
            r.pop("_c1h_clock_basis")
            r.update(home="Synthetic 1", away="Synthetic 2", tip_utc=S.TIP,
                     captured_utc=EARLY)
        b[-1]["line"] = "56.5"  # synthetic positive over for the ranked report
        if mode == "mixed":
            b[-1]["captured_utc"] = LATER
        elif mode == "same":
            b[-1]["capture_id"] = "fg"
        elif mode in ("clock", "fallback"):
            for r in b:
                r.pop("capture_id")
                if mode == "fallback":
                    r.pop("captured_utc")
        with tempfile.TemporaryDirectory() as d:
            return T.run(d, board_rows=b, totals_order_verified=True)

    def test_native_report_retains_all_declared_statuses(self):
        for mode, status in (
            ("mixed", "MIXED_DECLARED_REVIEW_ONLY"),
            ("same", "SAME_DECLARED_CAPTURE_NOT_ATTESTED"),
            ("clock", "ROW_CLOCK_ONLY_NOT_ATTESTED"),
            ("fallback", "BOARD_CLOCK_NOT_ROW_ATTESTED"),
        ):
            with self.subTest(mode=mode):
                card, names, extra = self.built(mode)
                original = copy.deepcopy((card, extra))
                rows = R.ev_report_rows(card, extra)
                half = [r for r in rows if r["market"] == "1h_total"]
                self.assertEqual(len(half), 2)
                self.assertEqual({r.get("capture_lineage_status") for r in half}, {status})
                self.assertTrue(all(r["approved_stake_u"] == 0 for r in half))
                self.assertTrue(all("capture_lineage_status" not in r for r in rows if r not in half))
                md = R.render(card, names, extra)
                ranked, rest = md.split("### All priced sides", 1)
                all_sides, detail = rest.split("## First half detail", 1)
                self.assertIn("C1H capture lineage", ranked)
                self.assertIn(status, ranked)
                self.assertEqual(sum(status in l for l in all_sides.splitlines() if "| 1h_total |" in l), 2)
                self.assertIn(status, detail)
                self.assertEqual((card, extra), original)

    def test_missing_and_unknown_lineage_are_review_only_and_numeric_parity(self):
        card, names, extra = self.built("mixed")
        expected = R.ev_report_rows(card, extra)
        for lineage, status in (
            (None, "C1H_LINEAGE_MISSING_REVIEW_ONLY"),
            ({"status": "FAKE_VERIFIED|\n"}, "C1H_LINEAGE_UNRECOGNIZED_REVIEW_ONLY"),
        ):
            with self.subTest(status=status):
                other = copy.deepcopy(extra)
                other["c1h_shadow"]["rows"][0]["capture_lineage"] = lineage
                rows = R.ev_report_rows(card, other)
                self.assertEqual({r.get("capture_lineage_status") for r in rows if r["market"] == "1h_total"}, {status})
                strip = lambda rs: [{k: v for k, v in r.items() if k != "capture_lineage_status"} for r in rs]
                self.assertEqual(strip(rows), strip(expected))
                self.assertEqual(strip(R.cbb_lane_caps(rows)[0]), strip(R.cbb_lane_caps(expected)[0]))
                md = R.render(card, names, other)
                self.assertIn(status, md)
                self.assertNotIn("FAKE_VERIFIED", md)


if __name__ == "__main__":
    unittest.main()
