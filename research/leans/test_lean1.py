"""LEAN-1 rule tests. Synthetic rows only."""
import unittest
from lean1 import select, family


def row(game, market, pick, ev, **k):
    return dict(game=game, market=market, pick=pick, odds=-110, p_model=.55, p_market=.5, ev_raw=ev, ev_blend=-.01, **k)


class Lean1(unittest.TestCase):
    def test_top_three_by_model_ev_one_per_family(self):
        rows = [row("G", "Total", "Over 48.5", .07), row("G", "Alt Total", "Over 47.5", .09),
                row("G", "Spread", "A -3.5", .05), row("G", "Alt Spread", "A -1.5", .02),
                row("G", "1H Total", "Over 24.5", .04), row("G", "H TT", "Over 20.5", .03)]
        picks = [r["pick"] for r in select(rows)["G"]]
        self.assertEqual(picks, ["Over 47.5", "A -3.5", "Over 24.5"])

    def test_non_positive_model_ev_never_a_lean(self):
        self.assertEqual(select([row("G", "Total", "Over", 0.0), row("G", "Spread", "A", -.02)]), {})

    def test_games_are_independent(self):
        out = select([row("G1", "Total", "O", .05), row("G2", "Total", "O", .04)])
        self.assertEqual(sorted(out), ["G1", "G2"])

    def test_families(self):
        self.assertEqual(family("Alt Spread"), "FG side")
        self.assertEqual(family("1H Spread"), "1H side")
        self.assertEqual(family("1H Total"), "1H total")
        self.assertEqual(family("Pittsburgh TT"), "Pittsburgh TT")
