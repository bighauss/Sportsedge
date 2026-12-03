"""Independent audit regressions for draft PRs #635 (CLAUDE-D2) and #637 (CLAUDE-D5).

PAPER / 0u / NON_COUNTED. Base-agnostic: these pass on current main and on the
PR heads, so they pin behavior that must NOT change when the fixes merge.
"""
import math
import unittest
from statistics import NormalDist

import cbb_pricing as PR
from cbbd_native_score_model import Pass
from cbbd_paper_card import _price


def _legacy_anchor(pm, mk, sides, sd_margin):
    """Pre-#637 formula with the fixed 7.8-point logistic scale."""
    s0, s1 = sides
    clip = lambda p: min(max(p, 1e-6), 1 - 1e-6)
    p0, k0 = clip(pm[s0]), clip(mk[s0])
    nd = NormalDist()
    gap = (nd.inv_cdf(p0) - nd.inv_cdf(k0)) * sd_margin
    q0 = 1 / (1 + math.exp(-(math.log(k0 / (1 - k0)) + gap / 7.8)))
    return q0, 1 - q0


class DefaultConfigAnchorUnchanged(unittest.TestCase):
    """CLAUDE-D5 repair must be output-neutral at the shipped sd_margin=12.5."""

    def test_default_sd_matches_legacy_mapping(self):
        cfg = PR.make_config()
        self.assertEqual(float(cfg["sd_margin"]), 12.5)
        sides = ("home", "away")
        for ph, kh in ((.67, .55), (.30, .45), (.50, .50), (.92, .80), (.08, .20)):
            with self.subTest(ph=ph, kh=kh):
                pm = {"home": ph, "away": 1 - ph, "push": 0.0}
                mk = {"home": kh, "away": 1 - kh}
                got = PR.market_anchored_ml(pm, mk, sides, cfg)
                h, a = _legacy_anchor(pm, mk, sides, 12.5)
                self.assertAlmostEqual(got["home"], h, places=12)
                self.assertAlmostEqual(got["away"], a, places=12)


class OperatorPriceTokens(unittest.TestCase):
    """CLAUDE-D2 neighbourhood: conventional ASCII American prices still parse."""

    def test_conventional_prices_parse(self):
        for raw, want in (("-110", -110), ("+100", 100), (" -110 ", -110), ("150", 150), (-110, -110)):
            with self.subTest(raw=raw):
                self.assertEqual(_price(raw), want)

    def test_non_numeric_tokens_rejected_without_crash(self):
        for raw in ("", "1_000", "+150.0", "- 150", None, 150.0, True):
            with self.subTest(raw=raw):
                with self.assertRaises(Pass):
                    _price(raw)

    @unittest.expectedFailure
    def test_known_gap_non_ascii_digits_rejected(self):
        # KNOWN GAP (main and #635): str.isdecimal()/int() accept Unicode
        # decimal digits, so Arabic-Indic or full-width "150" parses as +150.
        # Operator feeds are ASCII; such a token is malformed and should Pass.
        for raw in ("\u0661\u0665\u0660", "\uff11\uff15\uff10"):
            with self.subTest(raw=raw):
                with self.assertRaises(Pass):
                    _price(raw)


if __name__ == "__main__":
    unittest.main()
