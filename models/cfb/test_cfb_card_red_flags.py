"""CFB card red-flag rules (owner go Dec 19 2026): BIAS_SUSPECT_GAP and the +200 card ML cap. PAPER / 0u."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cfb_run_it as R  # noqa: E402


def row(gid, market, pick, line, odds, proj):
    return dict(gameId=gid, game=f"G{gid}", market=market, pick=pick, line=line, odds=odds, proj=proj)


class T(unittest.TestCase):
    def setUp(self):
        # Game 1: model home by 5.0, DK home -17.5 -> gap 12.5. Game 2: model home by 4.0, DK home -7.5 -> gap 3.5.
        self.rows = [row(1, "Spread", "Home -17.5", -17.5, -108, 5.0), row(1, "Spread", "Away +17.5", 17.5, -112, -5.0),
                     row(2, "Spread", "Home -7.5", -7.5, -110, 4.0), row(2, "Spread", "Away +7.5", 7.5, -110, -4.0)]

    def test_gap_both_sides_agree(self):
        self.assertEqual(R.spread_gaps(self.rows), {1: 12.5, 2: 3.5})

    def test_gap_withholds_side_markets_only(self):
        card = [row(1, "Spread", "Away +17.5", 17.5, -112, -5.0), row(1, "ML", "Away ML", None, 150, -5.0),
                row(1, "Total", "Under 51.5", 51.5, -112, 48.0), row(2, "Spread", "Away +7.5", 7.5, -110, -4.0)]
        kept, refused = R.card_red_flags(card, R.spread_gaps(self.rows))
        self.assertEqual([(r["gameId"], r["market"]) for r in kept], [(1, "Total"), (2, "Spread")])
        self.assertEqual(len(refused), 2)
        self.assertTrue(all("BIAS_SUSPECT_GAP" in why and "12.5" in why for _, why in refused))

    def test_gap_boundary_is_strict(self):
        rows = [row(3, "Spread", "Home -7", -7.0, -110, 0.0)]       # gap exactly 7.0 stays
        kept, refused = R.card_red_flags([row(3, "Spread", "Home -7", -7.0, -110, 0.0)], R.spread_gaps(rows))
        self.assertEqual((len(kept), len(refused)), (1, 0))

    def test_card_ml_cap(self):
        card = [row(2, "ML", "Away ML", None, 245, -4.0), row(2, "ML", "Away ML", None, 200, -4.0),
                row(2, "ML", "Home ML", None, -305, 4.0)]
        kept, refused = R.card_red_flags(card, R.spread_gaps(self.rows))
        self.assertEqual([r["odds"] for r in kept], [200, -305])
        self.assertIn("OWNER_CARD_ML_CAP", refused[0][1])

    def test_no_spread_row_means_no_gap_rule(self):
        kept, _ = R.card_red_flags([row(9, "ML", "X ML", None, 120, 1.0)], {})
        self.assertEqual(len(kept), 1)


if __name__ == "__main__":
    unittest.main()
