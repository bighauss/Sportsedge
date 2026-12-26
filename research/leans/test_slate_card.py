"""LEAN-3 slate card tests. Synthetic rows only (no real prices)."""
import unittest
from slate_card import build, tier


def row(game, market, pick, ev, blend=-.01, odds=-110, **k):
    return dict(game=game, market=market, pick=pick, odds=odds, p_model=.55, p_market=.5,
                ev_raw=ev, ev_blend=blend, line=-3.5, reason="model -6.0 vs DK -3.5", **k)


class SlateCard(unittest.TestCase):
    def test_every_priced_game_is_listed_even_with_no_lean(self):
        card = build({"NFL": [row("A@B", "Spread", "B -3.5", .05)]},
                     games={"NFL": ["A@B", "C@D"]}, holds={"NFL": {"C@D": 4}})
        self.assertEqual([g["game"] for g in card["games"]], ["A@B", "C@D"])
        self.assertEqual(card["games"][1]["leans"], [])
        self.assertIn("4 positive rows held", card["games"][1]["no_lean_reason"])

    def test_lean_carries_price_number_reason_and_label(self):
        lean = build({"CFB": [row("A @ B", "Total", "Over 48.5", .07)]}, games={"CFB": ["A @ B"]})["games"][0]["leans"][0]
        for k in ("odds", "line", "reason", "p_model", "p_market", "ev_raw", "ev_blend", "tier"):
            self.assertIn(k, lean)
        self.assertEqual(lean["label"], "LEAN_UNVALIDATED")

    def test_selection_is_lean2(self):
        rows = [row("G", "Alt Total", "Over 47.5", .30), row("G", "Total", "Over 48.5", .07),
                row("G", "Spread", "A -3.5", .05), row("G", "Total", "Under 48.5", .04),
                row("G", "1H Total", "Over 24.5", .03), row("G", "ML", "A", .02, odds=250)]
        picks = [x["pick"] for x in build({"NFL": rows}, games={"NFL": ["G"]})["games"][0]["leans"]]
        self.assertEqual(picks, ["Over 48.5", "A -3.5", "Over 24.5"])

    def test_tier_is_a_only_when_market_weighted_ev_positive(self):
        self.assertEqual(tier(dict(ev_blend=.004)), "A")
        self.assertEqual(tier(dict(ev_blend=0.0)), "B")
        self.assertEqual(tier(dict(ev_blend=-.02)), "B")

    def test_slate_ranking_puts_tier_a_first_then_model_ev(self):
        rows = [row("G1", "Total", "O", .20, blend=-.01), row("G2", "Total", "O", .05, blend=.01),
                row("G3", "Total", "O", .10, blend=.02)]
        top = [(x["game"], x["tier"]) for x in build({"NFL": rows}, games={"NFL": ["G1", "G2", "G3"]})["ranked"]]
        self.assertEqual(top, [("G3", "A"), ("G2", "A"), ("G1", "B")])

    def test_evidence_negative_is_tier_c_and_ranked_last(self):
        rows = [row("G1", "Total", "Over 44.5", .20, blend=.03, evidence="NEGATIVE", evidence_note="hist 45%"),
                row("G2", "Total", "Under 40.5", .02, blend=-.01)]
        card = build({"NFL": rows}, games={"NFL": ["G1", "G2"]})
        self.assertEqual([(x["game"], x["tier"]) for x in card["ranked"]], [("G2", "B"), ("G1", "C")])
        self.assertEqual(card["ranked"][1]["evidence_note"], "hist 45%")

    def test_unpriced_game_keeps_its_stated_reason(self):
        card = build({"CFB": []}, games={"CFB": ["X @ Y"]}, holds={"CFB": {"X @ Y": "not projected: weather fetch failed"}})
        self.assertEqual(card["games"][0]["no_lean_reason"], "not projected: weather fetch failed")

    def test_game_missing_from_games_list_is_refused(self):
        with self.assertRaises(ValueError):
            build({"NFL": [row("X@Y", "Total", "O", .05)]}, games={"NFL": ["A@B"]})

    def test_tier_c_casing_and_bad_probability(self):
        self.assertEqual(tier(dict(ev_blend=.05, evidence=" negative\n")), "C")
        card = build({"NFL": [dict(row("A@B", "Total", "O", .05), p_model=1.7)]}, games={"NFL": ["A@B"]})
        self.assertEqual(card["ranked"], [])

    def test_repeated_game_listed_once(self):
        card = build({"NFL": [row("A@B", "Total", "O", .05)]}, games={"NFL": ["A@B", "A@B"]})
        self.assertEqual(len(card["ranked"]), 1)
        self.assertEqual(len(card["games"]), 1)

    def test_empty_hold_reason_and_sport_without_rows(self):
        card = build({"NFL": []}, games={"NFL": ["A@B"]}, holds={"NFL": {"A@B": ""}})
        self.assertIn("no row with model EV", card["games"][0]["no_lean_reason"])
        card = build({}, games={"NFL": ["A@B"]})
        self.assertEqual(len(card["games"]), 1)

    def test_markdown_cells_sanitised(self):
        from slate_card import markdown
        card = build({"NFL": [row("A@B", "Total", "Over | 40.5\n| 1 | A |", .05)]}, games={"NFL": ["A@B"]})
        rows = [l for l in markdown(card).splitlines() if l.startswith("| ") and not l.startswith("| #")]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].count("|"), 12)


if __name__ == "__main__":
    unittest.main()
