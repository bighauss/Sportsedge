"""Owner moneyline band and +250 cap at their exact edges (mutation check, Dec 26 2026)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import owner_price_scope as OS  # noqa: E402


def test_the_band_ends_at_minus_179_and_plus_199():
    for ok in (-179, 199, "+199", "\u2212179"):
        assert OS.refusal([ok], moneyline=True) is None
    for out in (-180, 200, "+200", "\u2212180"):
        assert OS.refusal([out], moneyline=True) == OS.ML_REASON
        assert OS.refusal([out], moneyline=False) is None
    assert OS.refusal([250], moneyline=False) is None and OS.refusal([251], moneyline=False) == OS.MAX_REASON
