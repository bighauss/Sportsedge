"""Grok post-merge audit of origin/main 145a0487 (2026-12-02 ~23:46 CT). PAPER / 0u / NON_COUNTED.

End-to-end (board CSV rows -> cbb_run_it card) regressions for the fixes merged tonight:
  D1 duplicate FG spread/total slots (#648 re-land of #636), D2 malformed operator price (#635),
  duplicate FG moneyline identity (#631), non-ASCII / oversized price tokens (#645).
Each defect must withhold ONLY the affected market slot; the run must not abort and the
unaffected markets must still price. Synthetic fixtures only; no real market data.

Also pins a CI-enforcement gap found in this audit: #645's regression module
test_price_parser_ascii_only is not listed in any workflow, so it is not CI-enforced.
Expected on 145a0487: every test passes EXCEPT CiEnforcement (documents the gap).
"""
import re, sys, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parents[1]))
import test_cbb_end_to_end_fixes as F

from cbbd_native_score_model import utc
from cbbd_paper_card import select_quotes
from cbbd_paper_synthetic import FREEZE, quote

row, go = F.row, F.go
LATER = "2026-11-26T14:10:00Z"
ML = lambda **k: row("ML", "", "-150", "+130", dk_event_id="E1", **k)
SP = lambda pa="-110", pb="-110": row("SPREAD", "-3.5", pa, pb, dk_event_id="E1")
TO = lambda: row("TOTAL", "145.5", dk_event_id="E1", totals_order="over_under")
BAD = ("+-150", "--110", "1_000", "+150.0", "\u0661\u0661\u0660", "\uff11\uff15\uff10", "1" * 5000)


def priced(board):
    card, _, _ = go(board)
    return sorted(m["market"] for r in card["rows"] for m in r["markets"] if m.get("model_prob") is not None)


class PostMergeEndToEnd(unittest.TestCase):
    """cffba84b (pre-merge) fails D1 / 631-mixed / non-ASCII; 145a0487 passes."""

    def test_baseline_prices_all_three(self):
        self.assertEqual(priced([ML(), SP(), TO()]), ["moneyline", "spread", "total"])

    def test_d1_duplicate_spread_and_total_withheld_ml_kept(self):
        sp, to = SP(), TO()
        self.assertEqual(priced([ML(), sp, dict(sp, line="-4.5", captured_utc=LATER)]), ["moneyline"])
        self.assertEqual(priced([ML(), sp, dict(sp, dk_event_id="")]), ["moneyline"])
        self.assertEqual(priced([ML(), to, dict(to, line="146.5", captured_utc=LATER)]), ["moneyline"])

    def test_631_mixed_event_id_moneyline_copies_withheld_spread_kept(self):
        self.assertEqual(priced([ML(), row("ML", "", "-120", "+100"), SP()]), ["spread"])

    def test_645_non_ascii_board_price_isolated(self):
        for bad in BAD:
            with self.subTest(bad=bad[:8], n=len(bad)):
                self.assertEqual(priced([ML(), SP(bad, "-110")]), ["moneyline"])
        self.assertEqual(priced([row("ML", "", "\uff0d\uff11\uff15\uff10", "+130", dk_event_id="E1"), SP()]),
                         ["spread"])


class PostMergeOperatorQuotes(unittest.TestCase):
    """D2 (#635) + #645 on the paper-card operator path: cffba84b raises ValueError / admits non-ASCII."""

    def test_bad_operator_price_rejected_valid_quote_kept(self):
        for bad in BAD:
            with self.subTest(bad=bad[:8], n=len(bad)):
                rows = [quote("9001", "spread", -3.5, bad, "-110"), quote("9001", "total", 140.5, "+100", " -110 ")]
                chosen, census = select_quotes([(r, "OPERATOR") for r in rows], utc(FREEZE, "f"), max_age_hours=24)
                self.assertEqual(set(chosen), {("9001", "total")})
                self.assertEqual((chosen[("9001", "total")]["price_a"], chosen[("9001", "total")]["price_b"]), (100, -110))
                self.assertEqual(census["rejected:QUOTE_PRICE_NOT_TWO_SIDED_AMERICAN"], 1)


class CiEnforcement(unittest.TestCase):
    """GAP: #645's regression module must be in the CBB RUN IT fixture-gate module list."""

    def test_price_parser_ascii_only_is_ci_enforced(self):
        wf = (HERE.parents[1] / ".github" / "workflows" / "cbb-run-it.yml").read_text()
        lists = re.findall(r"python -m unittest -v (test_cbb_run_it [^\n]+)", wf)
        self.assertTrue(lists)
        for mods in lists:
            self.assertIn("test_price_parser_ascii_only", mods.split())


if __name__ == "__main__":
    unittest.main()
