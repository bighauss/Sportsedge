"""Regression: operator American prices must be ASCII digits (Grok audit, full-width digit defect).

Previously a known-gap expectedFailure in grok-audit/cbb-pr635-637-review-20261202
(models/cbb/test_grok_audit_pr635_637.py::test_known_gap_non_ascii_digits_rejected).
PAPER / 0u / NON_COUNTED.
"""
import unittest

from cbbd_native_score_model import Pass
from cbbd_paper_card import _price


class AsciiOnlyPrices(unittest.TestCase):
    def test_non_ascii_decimal_digits_rejected(self):
        for raw in ("\u0661\u0665\u0660", "\uff11\uff15\uff10", "+\uff11\uff15\uff10", "-\u0661\u0661\u0660", "1\uff15\uff10"):
            with self.subTest(raw=raw):
                with self.assertRaises(Pass):
                    _price(raw)

    def test_ascii_prices_still_parse(self):
        for raw, want in (("-110", -110), ("+100", 100), (" -110 ", -110), ("150", 150), (-110, -110)):
            with self.subTest(raw=raw):
                self.assertEqual(_price(raw), want)

    def test_malformed_ascii_rejected_without_crash(self):
        for raw in ("", "1_000", "+150.0", "- 150", "+-150", "--110", None, 150.0, True):
            with self.subTest(raw=raw):
                with self.assertRaises(Pass):
                    _price(raw)


if __name__ == "__main__":
    unittest.main()
