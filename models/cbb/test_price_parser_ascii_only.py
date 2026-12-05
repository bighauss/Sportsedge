"""Regression: operator American prices must be ASCII digits (Grok audit, full-width digit defect).

Previously a known-gap expectedFailure in grok-audit/cbb-pr635-637-review-20261202
(models/cbb/test_grok_audit_pr635_637.py::test_known_gap_non_ascii_digits_rejected).
PAPER / 0u / NON_COUNTED.
"""
import unittest

from cbbd_native_score_model import Pass, utc
from cbbd_paper_card import _price, select_quotes
from cbbd_paper_synthetic import FREEZE, quote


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


    def test_oversized_digit_tokens_pass_not_valueerror(self):
        # ChatGPT repro on #645 head 2daf7a1: a 5000-digit ASCII token matched the regex and int() raised
        # ValueError (CPython int-max-str-digits = 4300), escaping the Pass-based quote quarantine.
        for raw in ("1" * 5000, "+" + "9" * 5000, "-" + "1" * 4301, "1" * 4300, "1" * 7, "+1000000", "0000150"):
            with self.subTest(n=len(raw), head=raw[:8]):
                with self.assertRaises(Pass):
                    _price(raw)

    def test_digit_length_boundaries(self):
        for raw, want in (("100000", 100000), ("+100000", 100000), ("-100000", -100000), ("+000150", 150), ("100", 100)):
            with self.subTest(raw=raw):
                self.assertEqual(_price(raw), want)
        for raw in ("100001", "-99", "99"):  # 6 digits but out of decimal_odds range / too small
            with self.subTest(raw=raw):
                with self.assertRaises(Pass):
                    _price(raw)


class OversizedTokenQuoteIsolation(unittest.TestCase):
    def test_oversized_price_does_not_abort_other_quotes(self):
        rows = [quote("9001", "spread", -3.5, "1" * 5000, "-110"),
                quote("9001", "total", 140.5, "+100", " -110 ")]
        chosen, census = select_quotes([(r, "OPERATOR") for r in rows], utc(FREEZE, "f"), max_age_hours=24)
        self.assertEqual(set(chosen), {("9001", "total")})
        self.assertEqual(chosen[("9001", "total")]["price_a"], 100)
        self.assertEqual(chosen[("9001", "total")]["price_b"], -110)
        self.assertEqual(census["rejected:QUOTE_PRICE_NOT_TWO_SIDED_AMERICAN"], 1)


if __name__ == "__main__":
    unittest.main()
