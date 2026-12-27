"""LEAN-1 rule tests. Synthetic rows only."""
import unittest
from lean2 import select, family


def row(game, market, pick, ev, **k):
    return dict(game=game, market=market, pick=pick, odds=-110, p_model=.55, p_market=.5, ev_raw=ev, ev_blend=-.01, **k)


class Lean1(unittest.TestCase):
    def test_top_three_by_model_ev_one_per_family(self):
        rows = [row("G", "Total", "Over 48.5", .07), row("G", "Alt Total", "Over 47.5", .09),
                row("G", "Spread", "A -3.5", .05), row("G", "Alt Spread", "A -1.5", .02),
                row("G", "1H Total", "Over 24.5", .04), row("G", "H TT", "Over 20.5", .03)]
        picks = [r["pick"] for r in select(rows)["G"]]
        self.assertEqual(picks, ["Over 48.5", "A -3.5", "Over 24.5"])  # alt rows never leans (LEAN-2)

    def test_non_positive_model_ev_never_a_lean(self):
        self.assertEqual(select([row("G", "Total", "Over", 0.0), row("G", "Spread", "A", -.02)]), {})

    def test_games_are_independent(self):
        out = select([row("G1", "Total", "O", .05), row("G2", "Total", "O", .04)])
        self.assertEqual(sorted(out), ["G1", "G2"])

    def test_owner_scope_no_alts_and_price_band(self):
        rows = [row("G", "Alt Total", "Over 51.5", .48, ), row("G", "Alt Spread", "A -3.5", .13),
                dict(row("G", "ML", "A", .10), odds=164), dict(row("G", "1H Total", "Over", .09), odds=-185),
                dict(row("G", "Total", "Under", .05), odds=205)]
        self.assertEqual([r["pick"] for r in select(rows)["G"]], ["A"])

    def test_families(self):
        self.assertEqual(family("Alt Spread"), "FG side")
        self.assertEqual(family("1H Spread"), "1H side")
        self.assertEqual(family("1H Total"), "1H total")
        self.assertEqual(family("Pittsburgh TT"), "Pittsburgh TT")


class Lean2Guards(unittest.TestCase):
    def test_invalid_ev_or_probability_never_selected(self):
        for k in (dict(ev_raw=float("nan")), dict(ev_raw="nan"), dict(ev_raw=float("inf")),
                  dict(p_model=1.7), dict(p_market=float("nan")), dict(p_model=-.1)):
            self.assertEqual(select([dict(row("G", "Total", "Over", .05), **k)]), {}, k)

    def test_alt_word_anywhere_is_out(self):
        for m in ("1H Alt Spread", "Spread (Alt)", "Alternate Total", " alt spread"):
            self.assertEqual(select([row("G", m, "A", .05)]), {}, m)
        self.assertTrue(select([row("G", "Halt TT", "Over", .05)]))

    def test_glued_alt_names_are_out(self):
        # same spellings every_market.ALT_RE already refuses (break test EM-*): \b missed "_" and glued words
        for m in ("AltSpread", "Alt_Spread", "ALT_TOTAL", "AltTotal", "1H_Alt_Spread", "Alt.Spread", "AltML"):
            self.assertEqual(select([row("G", m, "A", .05)]), {}, m)
        for m in ("Baltimore TT", "Salt Lake TT", "Alton TT"):
            self.assertTrue(select([row("G", m, "Over", .05)]), m)

    def test_family_case_insensitive_and_tie_order(self):
        p = select([row("G", "Total", "Over 40.5", .05), row("G", "total ", "Under 40.5", .04)])
        self.assertEqual(len(p["G"]), 1)
        self.assertEqual(family(" moneyline"), "FG side")
        a = [row("G", "Total", "Over 40.5", .05), row("G", "Total", "Under 40.5", .05)]
        self.assertEqual(select(a)["G"][0]["pick"], select(a[::-1])["G"][0]["pick"])

    def test_word_odds_parse_or_drop_row_only(self):
        p = select([dict(row("G", "Total", "O", .05), odds="EVEN"), dict(row("H", "Total", "O", .05), odds="pk"),
                    row("C", "Total", "O", .05), dict(row("D", "Total", "O", .05), odds="\u2212110")])
        self.assertEqual(sorted(p), ["C", "D", "G"])
