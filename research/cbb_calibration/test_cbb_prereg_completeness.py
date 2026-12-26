"""Verify CBB slow-track preregistration docs include mandatory governance & statistical gates."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
MASTER_DOC = ROOT / "docs" / "research" / "CBB_FINISH_PLAN_AND_VALIDATION_MASTER_20261224.md"
CHALLENGERS_DOC = ROOT / "docs" / "research" / "CBB_STATISTICAL_CHALLENGERS_PREREG_20261224.md"

REQUIRED_MARKERS = (
    "PAPER / 0u",
    "zero families validated",
    "chronological holdout",
    "DraftKings",
    "Holm-Bonferroni",
    "Brier",
    "log-loss",
)


class TestCbbPreregCompleteness(unittest.TestCase):
    def test_master_finish_plan_exists_and_has_gates(self):
        self.assertTrue(MASTER_DOC.is_file(), f"Missing {MASTER_DOC}")
        text = MASTER_DOC.read_text(encoding="utf-8")
        low = text.lower()
        for m in REQUIRED_MARKERS:
            self.assertIn(m.lower(), low, f"Missing marker {m!r} in {MASTER_DOC.name}")
        for pr in ("#831", "#830", "#768", "#765", "#669", "#663", "#617"):
            self.assertIn(pr, text, f"Missing PR inventory entry {pr}")

    def test_statistical_challengers_cover_all_open_families(self):
        self.assertTrue(CHALLENGERS_DOC.is_file(), f"Missing {CHALLENGERS_DOC}")
        text = CHALLENGERS_DOC.read_text(encoding="utf-8")
        for challenger in ("H2", "E1", "ML-1", "TT-2", "ALT-1", "CP1-V2"):
            self.assertIn(challenger, text, f"Missing challenger section {challenger}")
        low = text.lower()
        for m in REQUIRED_MARKERS:
            self.assertIn(m.lower(), low, f"Missing marker {m!r} in {CHALLENGERS_DOC.name}")


if __name__ == "__main__":
    unittest.main()
