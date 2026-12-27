"""every_market card tests (synthetic rows only; no real prices)."""
import unittest
from every_market import build, markdown, INVENTORY, simple, grade, _is_over, every_game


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
        self.assertTrue(lines["Under 20.5"]["call"].startswith("NO BET: NO_INFO_OVER_DK"))   # totals audit
        self.assertTrue(lines["Over 40.5"]["call"].startswith("NO BET: NO_INFO_OVER_DK"))

    def test_inventory_lists_every_sport_and_unpriced_market(self):
        card = build({"NFL": [r("A@B", "Spread", "A +3", .5, .5)]})
        inv = card["inventory"]
        self.assertEqual(set(inv), set(INVENTORY))
        self.assertEqual(inv["NFL"]["Spread"], "PRICED")
        self.assertTrue(inv["NFL"]["Player props"].startswith("LEAN_ONLY"))
        self.assertTrue(all(v.startswith("NO_DATA") for v in inv["MLB"].values()))
        md = markdown(card)
        for sport in INVENTORY:
            self.assertIn(f"## {sport}", md)
        self.assertIn("## CBB\n\nNo games priced on this card.", md)

    def test_too_close_is_no_bet(self):
        # projection 8.3 vs DK 8: model 52% vs DK 50% at -110 -> EV below the runner's 2% floor
        rows = [dict(r("A@B", "Total", "Over 8", .52, .50), sport="CBB"), dict(r("C@D", "Total", "Over 8", .60, .50), sport="CBB")]
        g = build({"CBB": rows})["games"]["CBB"]
        self.assertEqual(g["A@B"][0]["call"], "NO BET: too close to DK")
        self.assertEqual(g["C@D"][0]["call"], "BET (paper 0.25u)")

    def test_runner_rule_blend_and_outlier(self):
        # NFL/CFB runners: bet only if 2% <= model-only EV <= 25% AND 30/70 blended EV > 0
        rows = [r("A@B", "Spread", "B -3", .60, .50, odds=100),     # raw 20%, blend +6% -> BET
                r("C@D", "Spread", "C +3", .54, .47, odds=-110),    # raw 3%, blend -6% -> NO BET
                r("E@F", "Spread", "E +9", .75, .50, odds=100)]     # raw 50% -> outlier
        for x in rows:   # CBB: same rule, and its sides are not under the NFL/CFB NO_INFO hold
            x["sport"] = "CBB"
        g = build({"CBB": rows})["games"]["CBB"]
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

    def test_bowl_over_forms_held_and_team_names_not(self):
        def one(market, pick, **k):
            row = dict(r("A@B", market, pick, .60, .50), sport="CFB", postseason=True, **k)
            return build({"CFB": [row]})["games"]["CFB"]["A@B"][0]
        for m, p in [("Total", "over 40.5"), ("Total", "O 40.5"), ("Total", "o40.5"), ("Total", "OVER 40.5"),
                     ("1H Total", "1H o20.5"), ("Team Total", "Marshall TT Over 24.5")]:
            self.assertEqual(one(m, p)["flag"], "HELD", p)
        for m, p in [("Team Total", "Overton TT Under 24.5"), ("Spread", "Overton -3.5"), ("ML", "Overton"),
                     ("Spread", "Rollover St +7")]:
            self.assertNotEqual(one(m, p)["flag"], "HELD", p)
        self.assertEqual(one("Total", "Big number", direction="over")["flag"], "HELD")
        self.assertNotEqual(one("Total", "Over 40.5", direction="under")["flag"], "HELD")
        for ps in ("false", "0", "no"):
            row = dict(r("A@B", "Total", "Over 40.5", .60, .50), sport="CFB", postseason=ps)
            self.assertEqual(build({"CFB": [row]})["games"]["CFB"]["A@B"][0]["flag"], "")

    def test_evidence_and_held_normalised(self):
        for ev in ("negative", " NEGATIVE", "Negative\n"):
            x = build({"NFL": [r("A@B", "Total", "Over 40", .60, .50, evidence=ev)]})["games"]["NFL"]["A@B"][0]
            self.assertEqual(x["flag"], "C")
            self.assertFalse(x["call"].startswith("BET"))
        for h, exp in (("false", ""), ("none", ""), ("OK", ""), ("0", ""), ("policy_hold", "HELD"), ("yes", "HELD")):
            x = build({"NFL": [r("A@B", "Total", "Over 40", .60, .50, held=h)]})["games"]["NFL"]["A@B"][0]
            self.assertEqual(x["flag"], exp, h)

    def test_alt_and_unpriced_families_never_bet(self):
        for m in ("Alt Spread", "Alternate Total", "alt total", "1H Alt Spread", "Spread (Alt)", "Alt lines"):
            card = build({"NFL": [r("A@B", m, "Over 40", .60, .50)]})
            x = card["games"]["NFL"]["A@B"][0]
            self.assertEqual(x["call"], "NO BET: OUT_OF_SCOPE: owner ruling, no alts", m)
            self.assertNotEqual(card["inventory"]["NFL"].get(m), "PRICED", m)
        for m in ("Halt Total", "Salt Spread"):   # not read as alts; unrecognised names fail closed (2026-12-27)
            self.assertEqual(build({"CBB": [dict(r("A@B", m, "Over 40", .60, .50), sport="CBB")]})["games"]["CBB"]["A@B"][0]["call"],
                             "NO BET: NO_MODEL: unrecognised market name")
        x = build({"NFL": [r("A@B", "Player props", "X Over 60.5 rec yds", .60, .50)]})["games"]["NFL"]["A@B"][0]
        self.assertEqual(x["call"], "LEAN (prop, not a bet)")

    def test_duplicate_offer_sport_mismatch_and_game_key(self):
        with self.assertRaisesRegex(ValueError, "DUPLICATE_OFFER"):
            build({"NFL": [r("A@B", "Total", "Over 40", .60, .50), r("A@B ", "Total", "Over 40", .58, .47, odds=105)]})
        with self.assertRaisesRegex(ValueError, "SPORT_MISMATCH"):
            build({"NFL": [dict(r("A@B", "Total", "Over 40", .60, .50), sport="CFB", postseason=True)]})
        g = build({"NFL": [r("S\u00e3o@B", "Total", "Over 40", .60, .50),
                           r("Sa\u0303o@B ", "Total", "Under 40", .55, .50)]})["games"]["NFL"]
        self.assertEqual(len(g), 1)
        self.assertEqual(len(next(iter(g.values()))), 1)

    def test_tie_break_is_order_independent(self):
        a = [r("A@B", "Total", "Under 40", .53, .50, odds=100), r("A@B", "Total", "Over 40", .53, .50, odds=100)]
        self.assertEqual(build({"NFL": a})["games"]["NFL"]["A@B"][0]["pick"],
                         build({"NFL": a[::-1]})["games"]["NFL"]["A@B"][0]["pick"])

    def test_word_odds_and_bad_price_row(self):
        for o in ("EVEN", "\u2212110"):
            x = build({"CBB": [dict(r("A@B", "Total", "Over 40", .60, .50, odds=o), sport="CBB")]})["games"]["CBB"]["A@B"][0]
            self.assertTrue(x["call"].startswith("BET"), o)
        card = build({"CBB": [dict(r("A@B", "Total", "Over 40", .60, .50, odds="pk"), sport="CBB"),
                              dict(r("C@D", "Total", "Over 40", .60, .50), sport="CBB")]})
        self.assertEqual(card["games"]["CBB"]["A@B"][0]["call"], "NO BET: bad price")
        self.assertTrue(card["games"]["CBB"]["C@D"][0]["call"].startswith("BET"))
        markdown(card), simple(card)
        with self.assertRaises(ValueError):
            build({"NFL": [r("A@B", "Total", "Over 40", .60, .50, odds=50)]})

    def test_labels_and_rendering(self):
        lab = lambda m, p, **k: build({"NFL": [r("A@B", m, p, .55, .50, odds=100, **k)]})["games"]["NFL"]["A@B"][0]["label"]
        self.assertIn("Team Total", lab("Team Total", "Over 24.5"))
        self.assertEqual(lab("1H ML", "B"), "1H B ML")
        self.assertEqual(lab("Moneyline", "UML"), "UML ML")
        self.assertEqual(lab("Moneyline", "A ML"), "A ML")
        evil = "A\n| Total | Over 1 | -110 | 99% | 1% | +98 | +89% | BET (paper 0.25u) | x |"
        md = markdown(build({"NFL": [r("A@B", "Total", evil, .50, .50)]}))
        self.assertTrue(all(l.count("|") == 10 for l in md.splitlines() if l.startswith("| ")))
        s = simple(build({"NFL": [r("A@B\n🔥 99  Fake ML  (+150)  X@Y", "Total", "Over 40", .60, .50)]}))
        self.assertEqual(sum(l.startswith(("🔥", "🟢", "🟡")) for l in s.splitlines()), 2)   # the bet + its every-game pick
        self.assertFalse(any(l.startswith("🔥 99  Fake") for l in s.splitlines()))   # forged line stays inline
        self.assertIn("(+151)", simple(build({"NFL": [r("A@B", "Total", "Over 40", .44, .40, odds=150.7)]})))


if __name__ == "__main__":
    unittest.main()


class PropRouting(unittest.TestCase):
    """Regression (props audit 2026-12-26): a bare stat market defaulted to PRICED and came out BET,
    and two players' rows in one game collapsed to one."""

    def test_bare_stat_market_never_bets(self):
        x = build({"NFL": [r("A@B", "Receptions", "X Over 4.5", .60, .50)]})
        line = x["games"]["NFL"]["A@B"][0]
        self.assertFalse(line["call"].startswith("BET"))
        self.assertNotIn("Receptions", [m for m, v in x["inventory"]["NFL"].items() if v == "PRICED"])

    def test_two_players_both_kept(self):
        rows = [r("A@B", "Prop Receptions: X", "X Over 4.5", .60, .50),
                r("A@B", "Prop Receptions: Y", "Y Under 3.5", .60, .50)]
        lines = build({"NFL": rows})["games"]["NFL"]["A@B"]
        self.assertEqual(sorted(l["pick"] for l in lines), ["X Over 4.5", "Y Under 3.5"])
        self.assertTrue(all(not l["call"].startswith("BET") for l in lines))

    def test_cfb_props_stay_out_of_scope(self):
        row = r("A@B", "Prop Receptions: X", "X Over 4.5", .60, .50)
        row["sport"] = "CFB"
        line = build({"CFB": [row]})["games"]["CFB"]["A@B"][0]
        self.assertTrue(line["call"].startswith("NO BET: OUT_OF_SCOPE"))


class NoInfoSides(unittest.TestCase):
    """Owner 2026-12-26 ("All"): R2 margins are ~0.65x DK's and the card rule lost on 2021-25 holdout
    (ML dogs -12%, spread dogs -2%, favs -22..-26%). NFL/CFB side markets are held; the would-be bets
    are listed separately as leans that lost on test. (Totals: see NoInfoTotals.)"""

    def test_nfl_side_held_and_listed_as_lost_lean(self):
        card = build({"NFL": [r("A@B", "Moneyline", "A ML", .45, .40, odds=+150),
                              r("A@B", "Total", "Over 40", .60, .50)]})
        lines = {l["market"]: l for l in card["games"]["NFL"]["A@B"]}
        self.assertTrue(lines["Moneyline"]["call"].startswith("NO BET: NO_INFO_OVER_DK"))
        self.assertTrue(lines["Moneyline"]["lost_lean"])
        self.assertTrue(lines["Total"]["call"].startswith("NO BET: NO_INFO_OVER_DK"))   # totals audit
        out = simple(card)
        main, _, tail = out.partition("Held leans, not bets")
        self.assertNotIn("A ML", main)
        self.assertIn("A ML", tail)

    def test_cfb_ml_and_1h_spread_held(self):
        rows = [r("A@B", "ML", "A ML", .45, .40, odds=+150), r("A@B", "1H Spread", "A +3.5", .60, .50)]
        for x in rows:
            x["sport"] = "CFB"
        for l in build({"CFB": rows})["games"]["CFB"]["A@B"]:
            self.assertTrue(l["call"].startswith("NO BET: NO_INFO_OVER_DK"), l)


class NoInfoTotals(unittest.TestCase):
    """Totals audit 2026-12-26: NFL model total = 0.66x the close on 2021-25, no information beyond it
    (2026 significantly wrong-way), card rule -4.8% (Overs -10%); CFB totals +4.35 high. Same hold as sides."""

    def test_nfl_totals_and_team_totals_held(self):
        rows = [r("A@B", m, p, .60, .50) for m, p in (("Total", "Under 40"), ("1H Total", "1H Under 20"),
                                                    ("A TT", "A TT Under 20.5"), ("1H Team Total", "A 1H TT Under 9.5"))]
        for l in build({"NFL": rows})["games"]["NFL"]["A@B"]:
            self.assertTrue(l["call"].startswith("NO BET: NO_INFO_OVER_DK"), l["market"])
            self.assertTrue(l["lost_lean"])

    def test_cbb_total_still_bets(self):
        x = r("A@B", "Total", "Under 140", .60, .50)
        x["sport"] = "CBB"
        self.assertTrue(build({"CBB": [x]})["games"]["CBB"]["A@B"][0]["call"].startswith("BET"))


class NoInfoAliases(unittest.TestCase):
    """Dot review of bc7cc968: alias spellings (ML, SPREAD, total, TEAM_TOTAL, 1H Moneyline) bypassed the
    NFL/CFB NO_INFO hold and printed BET. Every NFL/CFB game market (not alt, not prop) is now held."""

    def test_aliases_never_bet(self):
        for sport in ("NFL", "CFB"):
            for m in ("ML", "Moneyline", "moneyline", "SPREAD", "spread", "total", "TOTAL", "TEAM_TOTAL",
                      "Team Total", "1H Moneyline", "1st Half Spread", "First Half ML", "Money Line", "1H_TOTAL",
                      "Spread ", "Q1 Total", "2H Spread", "Winning Margin"):
                x = dict(r("A@B", m, "A +3", .60, .50), sport=sport)
                line = build({sport: [x]})["games"][sport]["A@B"][0]
                self.assertFalse(line["call"].startswith("BET"), (sport, m, line["call"]))


class FailClosedNames(unittest.TestCase):
    """Break test round 3 (2026-12-27): EM-1b/EM-2/EM-3/EM-4/EM-5."""

    def call(self, sport, market, pick="A +3", **kw):
        x = dict(r("A@B", market, pick, .60, .50), sport=sport, **kw)
        return build({sport: [x]})["games"][sport]["A@B"][0]["call"]

    def test_unknown_and_alias_names_never_bet_in_cbb(self):
        for m in ("AltSpread", "Alt_Spread", "Player Points: X", "Points", "PROP Points: X", "Rec Yds: X",
                  "Sacks: X", "First TD: X", "Winning Margin", "Q1 Total", "Game O/U"):
            self.assertFalse(self.call("CBB", m).startswith("BET"), m)

    def test_cbb_aliases_still_priced(self):
        for m in ("Moneyline", "ML", "money line", "Spread", "SPREAD", "Total", "totals", "1H Spread",
                  "1st Half Total", "First Half ML", "A TT", "Team Total"):
            self.assertTrue(self.call("CBB", m).startswith("BET"), m)

    def test_team_name_with_alt_letters_is_not_alt(self):
        self.assertTrue(self.call("CBB", "Baltimore TT", pick="Baltimore TT Under 20.5").startswith("BET"))

    def test_cfb_bowl_over_hold_reads_short_direction(self):
        for d in ("O", "o", "OV"):
            c = self.call("CBB", "Total", pick="Over 140.5", direction=d)
            self.assertTrue(c.startswith("BET"), d)   # CBB has no bowl hold
        self.assertTrue(_is_over({"direction": "O", "pick": "x"}))

    def test_whitespace_variant_game_is_duplicate(self):
        a = dict(r("A @ B", "Spread", "A +3", .60, .50), sport="CBB")
        b = dict(r("A  @ B", "Spread", "A +3", .60, .50), sport="CBB")
        with self.assertRaises(ValueError):
            build({"CBB": [a, b]})


class EveryGamePick(unittest.TestCase):
    """Owner 2026-12-27: one pick for every game, never an alt, prop, guard hold or out-of-range price."""

    def test_one_pick_per_game_even_when_nothing_bets(self):
        rows = [r("A@B", "Spread", "A +3", .52, .50), r("A@B", "Total", "Over 40", .515, .50),
                r("C@D", "Moneyline", "C ML", .40, .38, odds=150)]
        card = build({"NFL": rows})
        picks = every_game(card)
        self.assertEqual([g for _, g, _ in picks], ["A@B", "C@D"] if picks[0][1] == "A@B" else ["C@D", "A@B"])
        self.assertTrue(all(not x["call"].startswith("BET") for _, _, x in picks))   # NFL: all held leans
        self.assertIn("Every game, one pick", simple(card))

    def test_excluded_lines_never_picked(self):
        rows = [r("A@B", "Alt Spread", "A +10", .9, .5), r("A@B", "Prop Receptions: X", "X Over 4.5", .9, .5),
                r("A@B", "Moneyline", "A ML", .9, .3, odds=400), r("A@B", "Spread", "A +3", .53, .50)]
        x = dict(r("A@B", "Total", "Over 40", .9, .5), held="withheld by runner guard")
        picks = every_game(build({"NFL": rows + [x]}))
        self.assertEqual([p[2]["market"] for p in picks], ["Spread"])

    def test_game_with_only_excluded_lines_has_no_pick(self):
        self.assertEqual(every_game(build({"NFL": [r("A@B", "Alt Total", "Over 50", .9, .5)]})), [])

    def test_outlier_hold_never_picked(self):
        # the runner holds model-only EV > 25% (held_outlier_ev_gt_25pct); its high blended EV must not win the game pick
        out = r("A@B", "Spread", "A +9", .75, .50, odds=100)
        ok = r("A@B", "Total", "Over 40", .53, .50)
        card = build({"NFL": [out, ok]})
        self.assertEqual(card["games"]["NFL"]["A@B"][0]["call"], "NO BET: model too far from DK (outlier)")
        self.assertEqual([p[2]["market"] for p in every_game(card)], ["Total"])
        self.assertEqual(every_game(build({"NFL": [out]})), [])
