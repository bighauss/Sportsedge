"""Synthetic native C1H provenance regressions; not counted or validating."""
import copy
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

import cbb_c1h_lineage as L
import cbb_c1h_shadow as C

EARLY = "2026-12-19T12:37:00Z"
LATER = "2026-12-19T17:56:00Z"
FUTURE = "2026-12-19T17:59:00Z"


def row(market, line, *, period="FG", clock=EARLY, capture="fg", basis="ROW"):
    return {"sport":"CBB", "home":"Synthetic Home","away":"Synthetic Away","game_id":"101",
            "market":market, "line":line,"period":period,"price_a":"-110","price_b":"-110",
            "captured_utc":clock,"capture_id":capture,"_c1h_clock_basis":basis}


def board():
    return [row("SPREAD","-4"),row("TOTAL","150"),
            row("TOTAL","70.5",period="1H",clock=LATER,capture="half")]


def price(rows):
    return L.price_with_lineage(rows, totals_order=lambda _: "ok")


class LineageTests(unittest.TestCase):
    def test_three_declared_origins_and_frozen_price_parity(self):
        b=board(); before=copy.deepcopy(b)
        got, held=price(b); expected,_=C.price(b,totals_order=lambda _: "ok")
        self.assertEqual(held,[])
        line=got[0].pop("capture_lineage")
        self.assertEqual(got,expected)
        self.assertEqual(line["quote"]["capture_id"],"half")
        self.assertEqual(line["fg_spread"]["captured_utc"],EARLY)
        self.assertEqual(line["fg_total"]["capture_id"],"fg")
        self.assertEqual(line["status"],"MIXED_DECLARED_REVIEW_ONLY")
        self.assertEqual(b,before)

    def test_future_anchor_relative_to_quote_fails_order_independently(self):
        b=board(); b[1]["captured_utc"]=FUTURE
        for candidate in (b,list(reversed(b))):
            got,held=price(candidate)
            self.assertEqual(got,[])
            self.assertEqual(held[0]["reason"],"FG_ANCHOR_AFTER_1H_CAPTURE")

    def test_same_line_from_different_captures_is_ambiguous(self):
        b=board()+[row("TOTAL","150",clock=LATER,capture="later_fg")]
        for candidate in (b,list(reversed(b))):
            got,held=price(candidate)
            self.assertEqual(got,[])
            self.assertEqual(held[0]["reason"],"FG_ANCHOR_CONFLICT")

    def test_exact_duplicate_is_inert(self):
        b=board()
        self.assertEqual(price(b),price(b+[copy.deepcopy(b[1])]))

    def test_legacy_board_clock_is_not_row_attestation(self):
        b=[dict(r,captured_utc=EARLY,capture_id=None,_c1h_clock_basis="BOARD_FALLBACK") for r in board()]
        got,held=price(b)
        self.assertFalse(held)
        self.assertEqual(got[0]["capture_lineage"]["status"],"BOARD_CLOCK_NOT_ROW_ATTESTED")
        self.assertIsNone(got[0]["capture_lineage"]["quote"]["capture_id"])

    def test_mixed_explicit_and_fallback_clocks_hold(self):
        b=board(); b[0]["_c1h_clock_basis"]="BOARD_FALLBACK"; b[0]["capture_id"]=None
        got,held=price(b)
        self.assertEqual(got,[])
        self.assertEqual(held[0]["reason"],"CAPTURE_LINEAGE_INCOMPLETE")

    def test_unsupported_and_missing_anchor_reasons_preserved(self):
        b=board()
        self.assertEqual(price(b[1:])[1][0]["reason"],"NO_FG_ANCHOR")
        b[2]["market"]="ALT_TOTAL"
        self.assertEqual(price(b)[1][0]["reason"],"NO_MODEL_C1H_SCOPE")


    def test_native_build_preserves_source_clocks_and_rejects_later_anchor(self):
        import test_cbb_run_it as T
        import cbbd_paper_synthetic as S
        b=board()
        for r in b:
            r.pop("game_id")
            r.pop("_c1h_clock_basis")
            r.update(home="Synthetic 1",away="Synthetic 2",tip_utc=S.TIP,
                     captured_utc="2026-11-21T14:30:00Z")
        b[2]["captured_utc"]="2026-11-21T14:40:00Z"
        with tempfile.TemporaryDirectory() as d:
            _,_,extra=T.run(d,board_rows=b,totals_order_verified=True)
        got=extra["c1h_shadow"]["rows"]
        self.assertEqual(len(got),1)
        line=got[0]["capture_lineage"]
        self.assertEqual(line["quote"]["captured_utc"],"2026-11-21T14:40:00Z")
        self.assertEqual(line["fg_spread"]["capture_id"],"fg")
        self.assertEqual(line["fg_total"]["captured_utc"],"2026-11-21T14:30:00Z")
        b[1]["captured_utc"]="2026-11-21T14:45:00Z"
        with tempfile.TemporaryDirectory() as d:
            _,_,extra=T.run(d,board_rows=b,totals_order_verified=True)
        self.assertFalse(extra["c1h_shadow"]["rows"])
        self.assertEqual(extra["c1h_shadow"]["skipped"][0]["reason"],"FG_ANCHOR_AFTER_1H_CAPTURE")


if __name__=="__main__":
    unittest.main()
