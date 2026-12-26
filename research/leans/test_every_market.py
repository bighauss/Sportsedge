"""every_market card tests (synthetic rows only; no real prices)."""
import unittest
from every_market import build, markdown, INVENTORY, simple, grade


def r(game, market, pick, pm, pk, odds=-110, **k):
    return dict(sport="NFL", game=game, market=market, pick=pick, odds=odds, p_model=pm, p_market=pk, reason="r", **k)


class EveryMarket(unittest.TestCase):
    def test_best_side_per_market_and_ev(self):
        rows = [r("A@B", "Spread", "A +3", .40, .50), r("A@B", "Spread", "B -3", .60, .50),
                r("A@B", "Total", "Over 40", .52, .50, odds=100)]
        card = build({"NFL": rows})
        lines = card["games"]["NFL"]["A@B"]
        self.assertEqual([x["pick"] for x in lines], ["B -3", "Over 40"])
        self.assertAlmostEqual(lines[0]["gap_pts"], 10.0)
        self.assertAlmostEqual(lines[0]["ev"], .60 * (1 + 100 / 110) - 1)
        self.assertAlmostEqual(lines[1]["ev"], .52 * 2 - 1)

    def test_flags_held_and_tier_c(self):
        rows = [r("A@B", "Spread", "A +9", .70, .50, held="policy_hold"),
                r("A@B", "Total", "Over 50", .60, .50, evidence="NEGATIVE")]
        lines = build({"NFL": rows})["games"]["NFL"]["A@B"]
        self.assertEqual({x["pick"]: x["flag"] for x in lines}, {"A +9": "HELD", "Over 50": "C"})

    def test_cfb_bowl_overs_are_held_431(self):
        # runner rule (cfb_run_it.bowl_over_bias): every Over lean in a postseason CFB game is BIAS_SUSPECT_431
        rows = [dict(r("A@B", "A TT", "Over 24.5", .60, .50), sport="CFB", postseason=True),
                dict(r("A@B", "1H Total", "Under 20.5", .60, .50), sport="CFB", postseason=True),
                dict(r("C@D", "Total", "Over 40.5", .60, .50), sport="CFB")]
        lines = {x["pick"]: x for g in build({"CFB": rows})["games"]["CFB"].values() for x in g}
        self.assertEqual(lines["Over 24.5"]["flag"], "HELD")
        self.assertIn("BIAS_SUSPECT_431", lines["Over 24.5"]["call"])
        self.assertTrue(lines["Under 20.5"]["call"].startswith("BET"))
        self.assertTrue(lines["Over 40.5"]["call"].startswith("BET"))

    def test_inventory_lists_every_sport_and_unpriced_market(self):
        card = build({"NFL": [r("A@B", "Spread", "A +3", .5, .5)]})
        inv = card["inventory"]
        self.assertEqual(set(inv), set(INVENTORY))
        self.assertEqual(inv["NFL"]["Spread"], "PRICED")
        self.assertTrue(inv["NFL"]["Player props"].startswith("NO_PRICE"))
        self.assertTrue(all(v.startswith("NO_DATA") for v in inv["MLB"].values()))
        md = markdown(card)
        for sport in INVENTORY:
            self.assertIn(f"## {sport}", md)
        self.assertIn("## CBB\n\nNo games priced on this card.", md)

    def test_too_close_is_no_bet(self):
        # projection 8.3 vs DK 8: model 52% vs DK 50% at -110 -> EV below the runner's 2% floor
        rows = [r("A@B", "Total", "Over 8", .52, .50), r("C@D", "Total", "Over 8", .60, .50)]
        g = build({"NFL": rows})["games"]["NFL"]
        self.assertEqual(g["A@B"][0]["call"], "NO BET: too close to DK")
        self.assertEqual(g["C@D"][0]["call"], "BET (paper 0.25u)")

    def test_runner_rule_blend_and_outlier(self):
        # NFL/CFB runners: bet only if 2% <= model-only EV <= 25% AND 30/70 blended EV > 0
        rows = [r("A@B", "Spread", "B -3", .60, .50, odds=100),     # raw 20%, blend +6% -> BET
                r("C@D", "Spread", "C +3", .54, .47, odds=-110),    # raw 3%, blend -6% -> NO BET
                r("E@F", "Spread", "E +9", .75, .50, odds=100)]     # raw 50% -> outlier
        g = build({"NFL": rows})["games"]["NFL"]
        self.assertAlmostEqual(g["A@B"][0]["ev_blend"], (.3 * .60 + .7 * .50) * 2 - 1)
        self.assertEqual(g["A@B"][0]["call"], "BET (paper 0.25u)")
        self.assertEqual(g["C@D"][0]["call"], "NO BET: too close to DK")
        self.assertEqual(g["E@F"][0]["call"], "NO BET: model too far from DK (outlier)")

    def test_push_is_refunded_like_the_runner(self):
        # 1H ML: tie (7%) is a push. p_model = P(win) unconditional; p_market = DK no-vig (no-tie) chance.
        # runner: ev = pw*d + pp - 1; blend = 0.3*pw + 0.7*pk*(1-pp)
        rows = [r("A@B", "1H ML", "A 1H ML", .50, .52, odds=100, p_push=.07),
                r("A@B", "1H ML", "B 1H ML", .4464, .48, odds=-110, p_push=.07)]
        x = build({"NFL": rows})["games"]["NFL"]["A@B"]
        a = {l["pick"]: l for l in x}["A 1H ML"]
        self.assertAlmostEqual(a["ev"], .50 * 2 + .07 - 1)
        self.assertAlmostEqual(a["ev_blend"], (.3 * .50 + .7 * .52 * .93) * 2 + .07 - 1)
        self.assertAlmostEqual(a["gap_pts"], (.50 / .93 - .52) * 100)

    def test_simple_grade_and_icon(self):
        # grade from the runners' 30/70 blended EV: 1% -> 60, 2% -> 70, 4% -> 90
        self.assertEqual(grade(0.01), (60, "🟡"))
        self.assertEqual(grade(0.025), (75, "🟢"))
        self.assertEqual(grade(0.045), (95, "🔥"))
        self.assertEqual(grade(0.30), (99, "🔥"))
        rows = [r("A@B", "Spread", "B -3", .60, .50, odds=100), r("A@B", "Total", "Over 8", .52, .50),
                r("C@D", "Spread", "C +9", .75, .50, held="policy_hold")]
        text = simple(build({"NFL": rows}))
        self.assertIn("🔥 99  B -3", text)
        self.assertNotIn("Over 8", text)          # too close: not shown
        self.assertNotIn("C +9", text)            # held: not shown
        self.assertNotIn("%", text)               # no model-vs-DK numbers in the owner view

    def test_owner_price_band_and_labels(self):
        rows = [r("A@B", "Moneyline", "A ML", .45, .25, odds=266), r("A@B", "Spread", "A +3", .60, .50, odds=-212),
                r("C@D", "1H Total", "Over 20.5", .60, .50), r("C@D", "Marshall TT", "Over 24.5", .60, .50),
                r("C@D", "ML", "Central Michigan", .45, .30, odds=195)]
        g = build({"CFB": [dict(x, sport="CFB") for x in rows]})["games"]["CFB"]
        self.assertTrue(all(x["call"] == "NO BET: outside owner price range" for x in g["A@B"]))
        self.assertEqual(sorted(x["label"] for x in g["C@D"]),
                         ["1H Over 20.5", "Central Michigan ML", "Marshall TT Over 24.5"])

    def test_bad_probability_refused(self):
        with self.assertRaises(ValueError):
            build({"NFL": [r("A@B", "Spread", "A +3", 1.2, .5)]})


if __name__ == "__main__":
    unittest.main()
