"""Offline privacy guard for the legacy CBB RUN IT public metadata paths."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/cbb-run-it.yml"


class PublicReceipt(unittest.TestCase):
    def test_stages_only_fixed_metadata_without_reading_private_card(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            artifact = folder / "public" / "run_receipt.json"
            artifact.parent.mkdir()
            bait = folder / "evidence" / "card"
            bait.mkdir(parents=True)
            (bait / "cbb_card.md").write_text("PRIVATE-MARKDOWN-MARKER")
            (bait / "run_receipt.json").write_text('{"private":"PRIVATE-JSON-MARKER"}')
            env = dict(os.environ, RUNNER_TEMP=work, GITHUB_RUN_ID="123", GITHUB_RUN_ATTEMPT="1",
                       MODEL_OUTCOME="success", EVIDENCE_OUTCOME="success")
            result = subprocess.run([sys.executable, "-m", "tools.cbb_public_run_receipt", str(artifact)],
                                    cwd=ROOT, env=env, text=True, capture_output=True, check=True)
            self.assertEqual(list(artifact.parent.iterdir()), [artifact])
            self.assertEqual(json.loads(artifact.read_text()), {
                "schema": "sportsedge-cbb-public-run-receipt-v1", "label": "PAPER_0U",
                "run_id": "123", "run_attempt": "1", "model_outcome": "success",
                "evidence_outcome": "success", "status": "DIAGNOSTIC_COMPLETE",
            })
            self.assertNotIn("PRIVATE-", result.stdout + result.stderr + artifact.read_text())

    def test_unrecognized_outcomes_are_not_quoted(self):
        from tools.cbb_public_run_receipt import build_public_receipt
        receipt = build_public_receipt("123", "2", "PRIVATE-TEST-MARKER", "skipped")
        self.assertEqual(receipt["model_outcome"], "unknown")
        self.assertEqual(receipt["status"], "DIAGNOSTIC_INCOMPLETE")
        self.assertNotIn("PRIVATE-", json.dumps(receipt))
        with self.assertRaisesRegex(ValueError, "^CBB_PUBLIC_RUN_ID_INVALID$"):
            build_public_receipt("PRIVATE-ID-MARKER", "2", "success", "success")

    def test_workflow_public_steps_do_not_consume_any_private_files(self):
        workflow = WORKFLOW.read_text()
        self.assertNotIn('cat "$RUNNER_TEMP/evidence', workflow)
        self.assertNotIn("card_*.md", workflow)
        self.assertEqual(workflow.count("tools.cbb_public_run_receipt"), 2)
        self.assertIn("path: ${{ runner.temp }}/cbb-public/run_receipt.json", workflow)
        summary = workflow.split("      - name: Sanitized diagnostic summary", 1)[1]
        self.assertNotIn("/evidence/", summary)
        self.assertNotIn("actions/download-artifact", summary)
        crypto = workflow.split("      - name: Complete encrypted evidence", 1)[1].split(
            "      - name: Retain encrypted evidence only", 1)[0]
        self.assertIn("'card/cbb_card.md'", crypto)
        self.assertIn("cipher.encrypt(bundle.getvalue())", crypto)
