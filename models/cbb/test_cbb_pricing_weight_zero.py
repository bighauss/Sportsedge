"""Rusty Bill run 20261225, repair R4 — CBB pricing blend default is 0.0.

Dec 21 2026 ruling: model weights are 0. Card selection already used
CARD_EV_WEIGHT_MODEL = 0.0, but cbb_pricing.DEFAULT_CONFIG still defaulted
blend_weight_model to 0.25 (EXPERIMENTAL), so any pricing path that did not
override the config silently blended 25% model. The held fix (aeef453f in the
local final tree) set the default to 0.0; this test pins that ruling.
PAPER / 0u.
"""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))
import cbb_pricing as PR  # noqa: E402


class PricingWeightZero(unittest.TestCase):
    def test_default_config_weight_is_zero(self):
        self.assertEqual(PR.DEFAULT_CONFIG["blend_weight_model"], 0.0)

    def test_make_config_default_weight_is_zero(self):
        self.assertEqual(PR.make_config()["blend_weight_model"], 0.0)


if __name__ == "__main__":
    unittest.main()
