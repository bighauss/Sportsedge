"""Mechanics of the cross-agent acceptance comparison (SYNTHETIC fixtures: made-up teams and
prices). These tests check the comparison itself. They are not the owner's acceptance test,
which needs his real private screenshots run by two independently authenticated agents."""
import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

from sportsedge.runit import acceptance as A

CBB = Path(__file__).resolve().parents[2] / "models" / "cbb"
sys.path.insert(0, str(CBB))
import test_cbb_run_it as T  # noqa: E402


def _run(board=None):
    with tempfile.TemporaryDirectory() as d:
        return T.run(d, **({"board_rows": board} if board is not None else {}))


def _receipt(card, extra, request_key="1" * 64):
    return {"sport": "CBB", "request_key": request_key, "canonical_engine": "cbb_run_it",
            "model_sha256": "3" * 64, "code_sha256": "4" * 64, "commit_sha": "0" * 40, "ranking": [],
            "board_conversion": {"board_sha256": "b" * 64}, "screenshot_sha256": "s" * 64,
            "acceptance_card": A.card_sections("CBB", card, extra)}


class Acceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.card, _names, cls.extra = _run()

    def fp(self, card=None, extra=None, **over):
        r = _receipt(card or self.card, extra or self.extra)
        r.update(over)
        return A.fingerprint("CBB", r)

    def test_two_identical_runs_pass_on_every_section(self):
        got = A.compare(self.fp(), self.fp())
        self.assertEqual(got["verdict"], "PASS")
        self.assertEqual(set(got["sections"]), set(A.SECTIONS))
        self.assertEqual(set(got["sections"].values()), {"EQUAL"})

    def test_rebuilding_the_card_from_the_same_inputs_is_identical(self):
        card2, _n, extra2 = _run()
        self.assertEqual(A.compare(self.fp(), self.fp(card2, extra2))["verdict"], "PASS")

    def test_changed_odds_fail_on_markets_probability_inputs_and_value(self):
        board = copy.deepcopy(T.BOARD)
        board[2]["price_a"], board[2]["price_b"] = "-160", "140"
        card2, _n, extra2 = _run(board)
        got = A.compare(self.fp(), self.fp(card2, extra2))
        self.assertEqual(got["verdict"], "FAIL")
        for name in ("extracted_markets", "market_probabilities", "expected_value", "final_card_hash"):
            self.assertEqual(got["sections"][name], "DIFFERENT", name)
        self.assertEqual(got["sections"]["projected_scores"], "EQUAL")

    def test_different_receipt_id_or_capture_fails(self):
        self.assertEqual(A.compare(self.fp(), self.fp(request_key="2" * 64))["sections"]["receipt_id"], "DIFFERENT")
        other = self.fp(board_conversion={"board_sha256": "d" * 64})
        self.assertEqual(A.compare(self.fp(), other)["sections"]["canonical_capture"], "DIFFERENT")

    def test_a_different_engine_fails_versions(self):
        got = A.compare(self.fp(), self.fp(canonical_engine="challenger_x"))
        self.assertEqual(got["sections"]["model_policy_versions"], "DIFFERENT")

    def test_sport_without_a_card_extractor_is_not_produced_and_fails(self):
        nfl = A.fingerprint("NFL", {"request_key": "1" * 64, "ranking": [], "canonical_engine": "runit_nfl"})
        got = A.compare(nfl, nfl)
        self.assertEqual(got["verdict"], "FAIL")
        self.assertEqual(got["sections"]["projected_scores"], "NOT_PRODUCED")
        self.assertEqual(got["sections"]["receipt_id"], "EQUAL")

    def test_two_sports_never_pass(self):
        a = self.fp()
        b = dict(a, sport="CFB")
        self.assertEqual(A.compare(a, b)["verdict"], "FAIL")

    def test_report_and_fingerprint_carry_no_prices_or_probabilities(self):
        import re
        fp = self.fp()
        for name, value in fp["sections"].items():
            self.assertTrue(value is None or re.fullmatch(r"[0-9a-f]{64}", value), name)
        self.assertEqual(set(fp), {"sport", "sections"})
        report = A.compare(fp, fp)
        self.assertTrue(set(report["sections"].values()) <= {"EQUAL", "DIFFERENT", "NOT_PRODUCED"})
        self.assertNotIn("Synthetic", json.dumps(report) + json.dumps(fp))

    def test_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = os.path.join(d, "a.json"), os.path.join(d, "b.json")
            Path(a).write_text(json.dumps({"acceptance": self.fp()}))
            Path(b).write_text(json.dumps({"acceptance": self.fp()}))
            self.assertEqual(A.main([a, b]), 0)
            Path(b).write_text(json.dumps({"acceptance": self.fp(request_key="2" * 64)}))
            self.assertEqual(A.main([a, b]), 1)
            self.assertEqual(A.main([a]), 2)


if __name__ == "__main__":
    unittest.main()
