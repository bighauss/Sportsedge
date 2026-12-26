"""Owner ruling (Dec 21, reaffirmed Dec 26 2026): a CFB moneyline is shown as a play only inside
-179..+199. Pricing and grading keep every moneyline. PAPER / 0u."""
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "models" / "common"))
import cfb_run_it as R  # noqa: E402


def row(market, odds, pick="Team"):
    return {"game": "A @ B", "gameId": 1, "market": market, "pick": pick, "odds": odds}


class CardMlBand(unittest.TestCase):
    def test_band_edges(self):
        card = [row("ML", -179), row("ML", 199), row("ML", -180), row("ML", 200), row("ML", 240), row("ML", "+150")]
        kept, refused = R.ml_band_hold(card)
        self.assertEqual([r["odds"] for r in kept], [-179, 199, "+150"])
        self.assertEqual(len(refused), 3)
        self.assertTrue(all("OWNER_ML_BAND_CARD" in why for _, why in refused))

    def test_non_ml_untouched(self):
        card = [row("Spread", 240), row("Total", -200), row("Alt Spread", 230)]
        kept, refused = R.ml_band_hold(card)
        self.assertEqual((len(kept), refused), (3, []))

    def test_wired_into_card_assembly(self):
        src = (HERE / "cfb_run_it.py").read_text()
        i, j = src.index("card, band_refused = ml_band_hold(card)"), src.index("card, capped = lane_caps(card)")
        self.assertLess(i, j)
        self.assertIn("bias_refused + gap_refused + band_refused + capped", src)


if __name__ == "__main__":
    unittest.main()
