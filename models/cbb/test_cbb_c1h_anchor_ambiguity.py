"""Rusty Bill run 20261225, repair R2 — conflicting full-game anchors must HOLD
a game's 1H rows, never silently resolve first-wins.

Defect (Cluster C): cbb_c1h_shadow.price() built FG anchors with
`setdefault`, so two distinct FG lines for the same game+market silently
resolved to whichever row came first. The Dec 21 ruled fix (held commit
55dc2970 in the local final tree; draft PR #780 FG_ANCHOR_CONFLICT) holds the
game's 1H rows with skip reason FG_ANCHOR_AMBIGUOUS. Identical duplicate
anchors stay unambiguous. SYNTHETIC boards; PAPER / 0u.
"""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))
import cbb_c1h_shadow as C  # noqa: E402


def row(market, line, pa="-110", pb="-110", period="FG", home="Synthetic 1", away="Synthetic 2"):
    return {"sport": "CBB", "home": home, "away": away, "period": period, "market": market,
            "line": line, "price_a": pa, "price_b": pb}


def ok(_):
    return "ok"


class AnchorAmbiguity(unittest.TestCase):
    def test_conflicting_fg_spread_anchor_holds_1h_rows(self):
        board = [row("SPREAD", "-10"), row("SPREAD", "-9"),  # conflicting FG anchors
                 row("TOTAL", "150"),
                 row("SPREAD", "-5.5", period="1H"), row("TOTAL", "70.5", period="1H")]
        rows, skipped = C.price(board, totals_order=ok)
        self.assertEqual(rows, [])
        self.assertTrue(skipped)
        self.assertTrue(all(s["reason"] == "FG_ANCHOR_AMBIGUOUS" for s in skipped))

    def test_identical_duplicate_anchor_still_prices(self):
        board = [row("SPREAD", "-10"), row("SPREAD", "-10"),  # identical duplicate
                 row("TOTAL", "150"),
                 row("SPREAD", "-5.5", period="1H"), row("TOTAL", "70.5", period="1H")]
        rows, skipped = C.price(board, totals_order=ok)
        self.assertEqual(len(rows), 2)
        self.assertFalse(any(s["reason"] == "FG_ANCHOR_AMBIGUOUS" for s in skipped))


if __name__ == "__main__":
    unittest.main()
