"""Reproducibility check for the canonical SportsEdge RUN IT entry. PAPER / 0u.

The agent entry is ``models/cbb/cbb_run_it.build`` (CLI
``python models/cbb/cbb_run_it.py``). Muse, Grok, and ChatGPT do not have a
separate model path: shell agents call that runner, and ChatGPT's bridge
(``tools/run_it_bridge_main.run_model``) shells the same unmodified script.

The live CLI without ``--fixture-dir`` needs private CBBD capture bytes and a
private board. This test does not invent DraftKings bytes and does not call a
provider. It runs the public ``build`` twice on the pinned synthetic fixture
already in ``models/cbb/test_cbb_run_it.py``.

Cross-agent official identity of a live card is blocked until the same private
capture bytes are supplied. This test locks the canonical serializer
(``cbbd_paper_card.canonical_bytes``, sort_keys) on that fixture only.
"""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CBB = ROOT / "models" / "cbb"
for _path in (CBB, ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import cbbd_paper_card as PC
import test_cbb_run_it as FX


def canonical_sha256(obj) -> str:
    """sha256 of the existing canonical JSON (sort keys, compact separators)."""
    return hashlib.sha256(PC.canonical_bytes(obj)).hexdigest()


class RunItReceiptRepro(unittest.TestCase):
    # Synthetic fixture only. Not a live card and not a private DK capture.
    EXPECTED_CARD_SHA256 = "d4a52585f925270f1022ec2a34c999e7e51288705e89105d7b7baf8201a19680"
    EXPECTED_CANONICAL_SHA256 = "50c348302f9b5301e4a8f37a0ac3f035705db031ff76fa767328bf73f62f45f6"

    def test_pinned_fixture_canonical_sha_stable_and_paper(self):
        with tempfile.TemporaryDirectory() as directory:
            first, _, _ = FX.run(Path(directory) / "a")
        with tempfile.TemporaryDirectory() as directory:
            second, _, _ = FX.run(Path(directory) / "b")

        # The runner hardcodes PAPER / 0u. A counted claim is not this receipt.
        self.assertEqual(first["official_counted"], 0)
        self.assertEqual(first["approved_stake_u"], 0)
        self.assertIs(type(first["official_counted"]), int)
        self.assertEqual(second["official_counted"], 0)
        self.assertEqual(second["approved_stake_u"], 0)
        for row in first["rows"]:
            for market in row["markets"]:
                self.assertEqual(market["official_counted"], 0)
                self.assertEqual(market["approved_stake_u"], 0)

        sha_first = canonical_sha256(first)
        sha_second = canonical_sha256(second)
        self.assertEqual(sha_first, sha_second)
        self.assertEqual(sha_first, self.EXPECTED_CANONICAL_SHA256)
        self.assertEqual(first["card_sha256"], second["card_sha256"])
        self.assertEqual(first["card_sha256"], self.EXPECTED_CARD_SHA256)
        self.assertEqual(first["card_sha256"], PC.card_digest(first))

        # Fails if key order changes the hash (serializer must sort keys).
        reordered = {key: first[key] for key in reversed(tuple(first))}
        self.assertNotEqual(
            json.dumps(first, separators=(",", ":"), allow_nan=False),
            json.dumps(reordered, separators=(",", ":"), allow_nan=False),
        )
        self.assertEqual(sha_first, canonical_sha256(reordered))

        # Fails if an extra official_counted field (same forced 0, different
        # insertion point) changes the hash.
        body = {key: value for key, value in first.items() if key != "official_counted"}
        front = {"official_counted": 0, **body}
        back = {**body, "official_counted": 0}
        self.assertEqual(canonical_sha256(front), canonical_sha256(back))
        self.assertEqual(canonical_sha256(front), sha_first)

        # A forged official claim must not alias the paper receipt.
        claimed = {**first, "official_counted": 1}
        self.assertNotEqual(canonical_sha256(claimed), sha_first)
        self.assertNotEqual(PC.card_digest(claimed), first["card_sha256"])


if __name__ == "__main__":
    unittest.main()
