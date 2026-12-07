"""Anchor-gap regressions for the CBBD paper ledger (verdict N5b/N8/N9/N10).

The ledger hash chain is self-anchored: parse_ledger alone cannot see tail
truncation or a fully rehashed chain, nothing compared a card's stamped
model_code_sha256 to the executing module, and a ratings receipt's claimed
times were self-asserted. These tests pin the three evidence additions:
(1) a chain checkpoint (rows + terminal hash) preserved outside the chain in
the published run receipt, (2) append-time refusal of a foreign model SHA
stamp, (3) a capture commitment binding a receipt's claimed times to its
payload hash, verified at the eligibility gate and again at ledger append.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import tempfile
import unittest

import cbbd_paper_ledger as L
import cbb_run_it as R
from cbbd_native_score_model import MODEL_CODE_SHA256
from cbbd_paper_card import build_card, card_digest
from cbbd_paper_synthetic import (BUILT, FREEZE, SEASON, full_quotes, prior_games,
                                  ratings_body, receipt, write_slate)
from sportsedge.validation import daily_ratings_capture as DRC

T_APPEND = datetime(2026, 11, 21, 15, 10, tzinfo=timezone.utc)


class AnchorBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.ledger = self.dir / "ledger.jsonl"
        self.body = ratings_body()

    def make_card(self, sub="a"):
        d = self.dir / sub
        d.mkdir(exist_ok=True)
        slate, reg = write_slate(d)
        return build_card(freeze_utc=FREEZE, built_utc=BUILT, season=SEASON,
                          slate_path=slate, registry_path=reg, ratings_body=self.body,
                          ratings_receipt=receipt(self.body), prior_games=prior_games(),
                          quotes=[(x, "OPERATOR") for x in full_quotes("9001") + full_quotes("9002")])

    def freeze(self, card):
        return L.append(self.ledger, L.card_entries(card), clock=lambda: T_APPEND)


class CheckpointTest(AnchorBase):
    def test_tail_truncation_detected_against_preserved_checkpoint(self):
        self.freeze(self.make_card())
        L.append(self.ledger, L.close_entries(
            [{"game_id": "9001", "market": "moneyline", "book": "bookA", "line": None,
              "price_a": -170, "price_b": 150, "captured_utc": "2026-11-21T22:59:00Z"}]),
            clock=lambda: T_APPEND + timedelta(hours=9))
        checkpoint = L.chain_checkpoint(L.read(self.ledger))
        self.assertEqual(checkpoint["ledger_rows"], 2)
        # The untampered chain matches its own checkpoint.
        self.assertEqual(L.verify_checkpoint(L.read(self.ledger), checkpoint), checkpoint)
        # Bare chain verification cannot see the truncation (the documented gap)...
        lines = self.ledger.read_bytes().splitlines(keepends=True)
        self.ledger.write_bytes(lines[0])
        self.assertEqual(len(L.parse_ledger(self.ledger.read_bytes())), 1)
        # ...but the checkpoint preserved outside the chain can.
        with self.assertRaisesRegex(L.LedgerError, "LEDGER_CHECKPOINT_MISMATCH"):
            L.verify_checkpoint(L.read(self.ledger), checkpoint)

    def test_fully_rehashed_chain_detected_against_checkpoint(self):
        self.freeze(self.make_card())
        checkpoint = L.chain_checkpoint(L.read(self.ledger))
        other = self.make_card(sub="b")
        other["rows"] = other["rows"][:1]  # different content, honestly self-hashed
        other["row_count"] = 1
        other["card_sha256"] = card_digest(other)
        entries = []
        forged = L._make_entry(entries, "CARD_FROZEN", other, "2026-11-21T15:10:00.000000Z")
        self.assertEqual(len(L.parse_ledger(
            (json.dumps(forged, sort_keys=True) + "\n").encode())), 1)  # self-consistent
        with self.assertRaisesRegex(L.LedgerError, "LEDGER_CHECKPOINT_MISMATCH"):
            L.verify_checkpoint([forged], checkpoint)

    def test_empty_chain_checkpoint_is_genesis(self):
        cp = L.chain_checkpoint([])
        self.assertEqual(cp, {"ledger_rows": 0, "ledger_terminal_entry_sha256": L.GENESIS})


class RunReceiptCheckpointTest(AnchorBase):
    def test_run_receipt_records_terminal_hash_count_and_code_shas(self):
        card = self.make_card()
        self.freeze(card)
        out = self.dir / "out"
        R._write_receipt(out, "run-1", T_APPEND, card, None, [], self.ledger)
        rec = json.loads((out / "run_receipt.json").read_text())
        entries = L.read(self.ledger)
        self.assertEqual(rec["ledger_rows"], len(entries))
        self.assertEqual(rec["ledger_terminal_entry_sha256"], entries[-1]["entry_sha256"])
        self.assertEqual(rec["model_code_sha256"], MODEL_CODE_SHA256)
        self.assertIn("runner_git_sha", rec)


class ForeignModelShaTest(AnchorBase):
    def test_foreign_model_sha_stamp_refused_at_append(self):
        card = self.make_card()
        card["model_code_sha256"] = "f" * 64
        if isinstance(card.get("context"), dict):
            card["context"]["model_code_sha256"] = "f" * 64
        card["card_sha256"] = card_digest(card)  # self-consistent foreign stamp
        with self.assertRaisesRegex(L.LedgerError, "CARD_MODEL_CODE_SHA256_MISMATCH"):
            self.freeze(card)
        self.assertFalse(self.ledger.exists() and self.ledger.read_bytes())

    def test_honest_card_still_appends(self):
        self.assertEqual(self.freeze(self.make_card())["appended"], 1)


class CaptureCommitmentTest(AnchorBase):
    def _genuine_receipt(self):
        os.environ["CBBD_API_KEY"] = "test-key"
        self.addCleanup(os.environ.pop, "CBBD_API_KEY")
        body = self.body
        out = DRC.capture(self.dir / "cap", [DRC.cbbd_source(SEASON)],
                          fetch=lambda url, key: (200, body),
                          clock=lambda: datetime(2026, 11, 21, 12, 0, tzinfo=timezone.utc))
        rec = out["receipts"][0]
        self.assertEqual(rec["state"], "CAPTURED")
        return body, rec

    def _eligible(self, body, rec):
        return DRC.eligible_bytes(
            body, rec, source="cbbd_ratings_adjusted", season=SEASON,
            decision=datetime(2026, 11, 21, 15, 0, tzinfo=timezone.utc),
            kickoff=datetime(2026, 11, 21, 15, 0, 0, 1, tzinfo=timezone.utc),
            max_age_seconds=36 * 3600)

    def test_genuine_capture_receipt_carries_commitment_and_is_eligible(self):
        body, rec = self._genuine_receipt()
        self.assertIn("capture_commitment_sha256", rec)
        self.assertEqual(self._eligible(body, rec), body)

    def test_backdated_receipt_rejected(self):
        body, rec = self._genuine_receipt()
        forged = dict(rec)
        forged["request_started_utc"] = "2026-11-21T08:59:59Z"  # 3h before the real capture
        forged["observed_utc"] = "2026-11-21T09:00:00Z"
        # Internally consistent (started <= observed <= decision, age window, body hash):
        # only the capture commitment can refuse it.
        with self.assertRaisesRegex(ValueError, "RATINGS_RECEIPT_COMMITMENT_MISMATCH"):
            self._eligible(body, forged)

    def test_card_with_tampered_embedded_receipt_refused_at_append(self):
        card = self.make_card()
        self.assertIn("capture_commitment_sha256", card["ratings_receipt"])
        card["ratings_receipt"]["observed_utc"] = "2026-11-21T09:00:00Z"  # backdated claim
        card["card_sha256"] = card_digest(card)
        with self.assertRaisesRegex(L.LedgerError, "CARD_RATINGS_RECEIPT_COMMITMENT_MISMATCH"):
            self.freeze(card)


if __name__ == "__main__":
    unittest.main()
