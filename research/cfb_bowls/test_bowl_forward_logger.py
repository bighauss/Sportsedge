"""Tests for preregistered CFB bowl forward-validation logger & evaluator. PAPER / 0u."""
from __future__ import annotations

import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import bowl_forward_logger as BFL  # noqa: E402

SHA_A = "sha256:" + hashlib.sha256(b"real-capture-a").hexdigest()
SHA_B = "sha256:" + hashlib.sha256(b"real-final-b").hexdigest()
REG = BFL.REGISTRATION_UTC
NOW = "2026-12-25T12:00:00Z"  # injected clock: before every kickoff used below


class BowlForwardLoggerTests(unittest.TestCase):
    def test_pit_guards_reject_post_kickoff_and_prereg_violations(self):
        with tempfile.TemporaryDirectory() as td:
            lp = Path(td) / "bowl.jsonl"
            # Capture at/after kickoff refused
            with self.assertRaisesRegex(BFL.ForwardValidationError, "CAPTURE_AT_OR_AFTER_KICKOFF"):
                BFL.record_prediction(
                    lp,
                    game_id="401677001",
                    family="BOWL_SPREAD",
                    home_team="Texas",
                    away_team="Georgia",
                    kickoff_utc="2026-12-26T20:00:00Z",
                    captured_utc="2026-12-26T20:00:00Z",
                    registration_utc=REG,
                    p_model=0.55,
                    p_market_novig=0.52,
                    dk_odds=-110,
                    source_receipt_sha256=SHA_A,
                    source_url="https://api.collegefootballdata.com/games",
                    line=-3.5,
                    side="HOME",
                    now_utc=NOW,
                )
            # Kickoff before preregistration refused
            with self.assertRaisesRegex(BFL.ForwardValidationError, "GAME_BEFORE_PREREGISTRATION"):
                BFL.record_prediction(
                    lp,
                    game_id="401677000",
                    family="BOWL_SPREAD",
                    home_team="Texas",
                    away_team="Georgia",
                    kickoff_utc="2026-12-23T18:00:00Z",
                    captured_utc="2026-12-23T17:00:00Z",
                    registration_utc=REG,
                    p_model=0.55,
                    p_market_novig=0.52,
                    dk_odds=-110,
                    source_receipt_sha256=SHA_A,
                    source_url="https://api.collegefootballdata.com/games",
                    side="HOME",
                    line=-3.5,
                    now_utc="2026-12-23T16:00:00Z",
                )

    def test_invalid_inputs_and_tampered_chain_fail_closed(self):
        with tempfile.TemporaryDirectory() as td:
            lp = Path(td) / "bowl.jsonl"
            with self.assertRaisesRegex(BFL.ForwardValidationError, "RECEIPT_SHA256_INVALID"):
                BFL.record_prediction(
                    lp,
                    game_id="1",
                    family="BOWL_ML",
                    home_team="A",
                    away_team="B",
                    kickoff_utc="2026-12-26T20:00:00Z",
                    captured_utc="2026-12-26T18:00:00Z",
                    registration_utc=REG,
                    p_model=0.6,
                    p_market_novig=0.55,
                    dk_odds=-120,
                    source_receipt_sha256="not-a-sha",
                    source_url="https://example.com",
                    side="HOME",
                    now_utc="2026-12-26T18:05:00Z",
                )
            BFL.record_prediction(
                lp,
                game_id="1",
                family="BOWL_ML",
                home_team="A",
                away_team="B",
                kickoff_utc="2026-12-26T20:00:00Z",
                captured_utc="2026-12-26T18:00:00Z",
                registration_utc=REG,
                p_model=0.6,
                p_market_novig=0.55,
                dk_odds=-120,
                source_receipt_sha256=SHA_A,
                source_url="https://example.com",
                side="HOME",
                now_utc="2026-12-26T18:05:00Z",
            )
            # Tamper with file -> chain verification fails closed
            raw = lp.read_text(encoding="utf-8").replace('"p_model": 0.6', '"p_model": 0.9')
            lp.write_text(raw, encoding="utf-8")
            with self.assertRaisesRegex(BFL.ForwardValidationError, "ENTRY_HASH_MISMATCH"):
                BFL.load_and_verify(lp)

    def test_chronological_evaluation_and_holm_bonferroni(self):
        with tempfile.TemporaryDirectory() as td:
            lp = Path(td) / "bowl.jsonl"
            for i in range(4):
                gid = f"g{i}"
                BFL.record_prediction(
                    lp,
                    game_id=gid,
                    family="BOWL_SPREAD",
                    home_team="H",
                    away_team="A",
                    kickoff_utc=f"2026-12-2{6 + i % 3}T20:00:00Z",
                    captured_utc=f"2026-12-2{6 + i % 3}T18:00:00Z",
                    registration_utc=REG,
                    p_model=0.62,
                    p_market_novig=0.50,
                    dk_odds=-110,
                    source_receipt_sha256=SHA_A,
                    source_url="https://api.collegefootballdata.com/games",
                    line=-3.5,
                    side="HOME",
                    now_utc=f"2026-12-2{6 + i % 3}T18:05:00Z",
                )
                BFL.record_outcome(
                    lp,
                    game_id=gid,
                    family="BOWL_SPREAD",
                    outcome="W" if i < 3 else "L",
                    settled_utc=f"2026-12-2{6 + i % 3}T23:59:00Z",
                    final_receipt_sha256=SHA_B,
                    second_source_confirmed=True,
                    now_utc="2026-12-29T12:00:00Z",
                )
            ev = BFL.evaluate_chronological(lp, min_n=35)
            self.assertEqual(ev["mode"], "PAPER")
            self.assertEqual(ev["stake_u"], 0)
            self.assertEqual(ev["validation_status"], "MODEL_UNVALIDATED_PAPER_0U")
            fam = ev["families"]["BOWL_SPREAD"]
            self.assertEqual(fam["n_decided"], 4)
            self.assertEqual(fam["status"], "UNDERPOWERED_HOLD")
            self.assertIn("p_value_holm", fam)
            self.assertLess(fam["delta_brier"], 0.0)

    def test_holm_bonferroni_step_down(self):
        adj = BFL.holm_bonferroni({"f1": 0.01, "f2": 0.04, "f3": 0.03, "f4": 0.20})
        self.assertEqual(adj["f1"], 0.04)
        self.assertEqual(adj["f3"], 0.09)
        self.assertEqual(adj["f2"], 0.09)
        self.assertEqual(adj["f4"], 0.20)


if __name__ == "__main__":
    unittest.main()
