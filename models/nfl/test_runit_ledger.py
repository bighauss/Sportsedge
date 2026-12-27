"""Synthetic tests for runit_ledger. All quotes below are invented fixtures."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import runit_ledger as L  # noqa: E402

ABBR = {"Alphas": "AAA", "Bravos": "BBB", "Cats": "CCC", "Dogs": "DDD"}
GAME = dict(away="AAA", home="BBB", spread=-3.5, sp_a=-110, sp_h=-110, total=44.5,
            o=-110, u=-110, ml_a=150, ml_h=-170, h1_spread=-1.5, h1_a=-110, h1_h=-110,
            h1_total=22.5, h1_o=-110, h1_u=-110, h1_ml_a=130, h1_ml_h=-150)
PROJ = {"AAA@BBB": (24.0, 25.0)}   # model total 49 vs market 44.5 -> scales props up


def prop(player, line, odds, file="8.03.30", game=("AAA Alphas", "BBB Bravos")):
    return dict(file=file, game=list(game), player=player, line=line, odds=odds)


PROPS = [
    prop("Qual QB", 240, -105),                      # mean scaled up -> qualifies
    prop("Neg QB", 240, -400),                       # heavy fav: blended EV <= 0
    prop("Over QB", 400, 300),                       # mean far below line -> filtered
    prop("Qual QB", 240, -105),                      # exact duplicate
    dict(file="8.03.30", game=["AAA Alphas", "BBB Bravos"], player="NoOdds", line=200, odds=None),
    prop("Ghost", 50, -110, game=("CCC Cats", "DDD Dogs")),   # game not on slate
    prop("Weird", 1, -110, file="9.99.99"),          # unsupported market
]


class SwappedSides(unittest.TestCase):
    """A main spread of 2.5+ and a moneyline naming the other favourite: one of them is transcribed with its
    sides swapped (seen in the Dec 6 2026 captures), so the game is held instead of priced as a huge edge."""

    def reasons(self, **kw):
        rows, _ = L.build_ledger([dict(GAME, **kw)], [], PROJ, ABBR)
        return {r["reject_reason"] for r in rows if r["status"] == "rejected_input"}

    def test_full_game_conflict_is_rejected(self):
        self.assertEqual(self.reasons(ml_a=-170, ml_h=150), {"conflicting_quote:moneyline_vs_spread"})

    def test_first_half_conflict_is_rejected(self):
        self.assertEqual(self.reasons(h1_spread=-3, h1_ml_a=-150, h1_ml_h=130),
                         {"conflicting_quote:h1_moneyline_vs_h1_spread"})

    def test_consistent_and_near_pickem_quotes_still_price(self):
        self.assertEqual(self.reasons(), set())
        self.assertEqual(self.reasons(spread=-1.5, ml_a=-112, ml_h=-108), set())


class RejectedGameWithoutFirstHalf(unittest.TestCase):
    """A board with no 1H lines (audit D7) whose game is rejected keeps one row per offer; it must not crash the run."""

    def test_no_projection_duplicate_and_conflict(self):
        g = {k: v for k, v in GAME.items() if not k.startswith("h1")}
        for games, proj, reason in (([g], {}, "missing_input:projection"), ([g, dict(g)], PROJ, "duplicate_offer"),
                                    ([dict(g, ml_a=-170, ml_h=150)], PROJ, "conflicting_quote:moneyline_vs_spread")):
            rows, s = L.build_ledger(games, [], proj, ABBR)
            self.assertEqual(s["attempted_rows"], 12 * len(games), reason)
            self.assertIn(reason, {r["reject_reason"] for r in rows})
            hit = [r for r in rows if r["reject_reason"] == reason]
            self.assertEqual(len([r for r in hit if r["odds"] is not None]), 6)


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.rows, self.s = L.build_ledger([GAME], PROPS, PROJ, ABBR)

    def find(self, sel_prefix):
        return [r for r in self.rows if r["selection"].startswith(sel_prefix)]

    def test_denominator_reconciles(self):
        self.assertEqual(self.s["attempted_rows"], 12 + len(PROPS))
        self.assertEqual(len(self.rows), 12 + len(PROPS))
        self.assertEqual(sum(self.s["status_counts"].values()), len(self.rows))

    def test_every_input_appears(self):
        for p in PROPS:
            self.assertTrue(self.find(f"{p['player']} "), p["player"])

    def test_qualifying(self):
        q = [r for r in self.find("Qual QB") if r["status"] == "on_card"]
        self.assertEqual(len(q), 1)
        self.assertTrue(q[0]["qualifies"])
        self.assertGreater(q[0]["blended_ev"], 0)

    def test_negative_blended_ev_retained(self):
        (r,) = self.find("Neg QB")
        self.assertFalse(r["qualifies"])
        self.assertLessEqual(r["blended_ev"], 0)
        self.assertIn(r["status"], ("negative_ev", "nonpositive_blended_ev", "below_2pct"))

    def test_above_projection_retained_with_reason(self):
        (r,) = self.find("Over QB")
        self.assertEqual(r["status"], "filtered_contradicts_projection")
        self.assertIn("below line", r["reject_reason"])
        self.assertIsInstance(r["model_p"], float)      # full precision kept

    def test_duplicate_rejected_not_dropped(self):
        dup = [r for r in self.find("Qual QB") if r["reject_reason"] == "duplicate_offer"]
        self.assertEqual(len(dup), 1)

    def test_missing_and_unknown_inputs(self):
        reasons = {r["reject_reason"] for r in self.rows if r["status"] == "rejected_input"}
        self.assertIn("missing_input:odds", reasons)
        self.assertIn("game_not_on_slate", reasons)
        self.assertIn("unsupported_market:9.99.99", reasons)

    def test_contradicting_totals_retained(self):
        under = [r for r in self.rows if r["selection"] == "Under 44.5"]
        self.assertEqual(under[0]["status"], "filtered_contradicts_projection")

    def test_qualifies_and_on_image_are_separate(self):
        for r in self.rows:
            if r["on_image"]:
                self.assertTrue(r["qualifies"])
        self.assertLessEqual(self.s["on_image"], self.s["qualifies"])

    def test_image_prop_cap(self):
        props = [prop(f"P{i}", 200, 100) for i in range(6)]
        rows, s = L.build_ledger([GAME], props, PROJ, ABBR)
        shown = [r for r in rows if r["on_image"] and r["kind"] == "prop"]
        self.assertLessEqual(len(shown), L.IMAGE_MAX_PROPS_PER_GAME)

    def test_missing_game_field(self):
        bad = dict(GAME, away="CCC", home="DDD", total=None)
        rows, s = L.build_ledger([GAME, bad], [], dict(PROJ, **{"CCC@DDD": (20, 20)}), ABBR)
        self.assertEqual(len(rows), 13)
        self.assertEqual(rows[-1]["reject_reason"], "missing_input:total")



class MalformedInputTests(unittest.TestCase):
    """Bad offers become retained rejection rows; valid offers keep pricing."""

    BAD = [
        ("zero odds", prop("Zero", 200, 0), "invalid_odds:odds"),
        ("small odds", prop("Small", 200, 50), "invalid_odds:odds"),
        ("string odds", prop("Str", 200, "-110"), "invalid_odds:odds"),
        ("bool odds", prop("Bool", 200, True), "invalid_odds:odds"),
        ("nan odds", prop("NaN", 200, float("nan")), "invalid_odds:odds"),
        ("empty game", dict(file="8.03.30", game=[], player="E", line=200, odds=-110), "invalid_input:game"),
        ("one-team game", dict(file="8.03.30", game=["AAA Alphas"], player="O", line=200, odds=-110), "invalid_input:game"),
        ("non-list game", dict(file="8.03.30", game="AAA@BBB", player="S", line=200, odds=-110), "invalid_input:game"),
        ("unknown team", prop("U", 200, -110, game=("ZZZ Zebras", "BBB Bravos")), "unknown_team"),
        ("negative line", prop("Neg", -5, -110), "invalid_input:line"),
        ("inf line", prop("Inf", float("inf"), -110), "invalid_input:line"),
        ("fractional TD line", prop("Frac", 1.5, -110, file="8.03.53"), "invalid_input:line"),
        ("blank player", prop("  ", 200, -110), "invalid_input:player"),
        ("not a dict", ["junk"], "invalid_input:not_a_mapping"),
    ]

    def test_each_bad_prop_rejected_and_batch_survives(self):
        props = [prop("Good QB", 240, -105)] + [b[1] for b in self.BAD]
        rows, s = L.build_ledger([GAME], props, PROJ, ABBR)
        self.assertEqual(len(rows), 12 + len(props))
        good = [r for r in rows if r["selection"].startswith("Good QB")]
        self.assertEqual(len(good), 1)
        self.assertNotEqual(good[0]["status"], "rejected_input")
        by_index = {r.get("input_index"): r for r in rows if r["status"] == "rejected_input"}
        for i, (label, _, reason) in enumerate(self.BAD, start=1):
            self.assertIn(i, by_index, label)
            self.assertEqual(by_index[i]["reject_reason"], reason, label)

    def test_bad_game_quotes_rejected_others_priced(self):
        good2 = dict(GAME, away="CCC", home="DDD")
        bads = [dict(GAME, away="EEE", home="FFF", ml_h=0),
                dict(GAME, away="GGG", home="HHH", total="44.5"),
                dict(GAME, away="III", home="III"),
                "junk"]
        projs = dict(PROJ, **{"CCC@DDD": (20.0, 21.0), "EEE@FFF": (20, 20),
                              "GGG@HHH": (20, 20), "III@III": (20, 20)})
        rows, s = L.build_ledger([GAME, good2] + bads, [], projs, ABBR)
        self.assertEqual(len(rows), 24 + len(bads))
        reasons = [r["reject_reason"] for r in rows if r["status"] == "rejected_input"]
        self.assertEqual(reasons, ["invalid_odds:ml_h", "invalid_input:total",
                                   "invalid_input:teams", "invalid_input:not_a_mapping"])

    def test_fractional_american_odds_fail_closed_without_repricing_valid_offers(self):
        bad_game = dict(GAME, away="CCC", home="DDD", ml_h=-110.5)
        props = [prop("Fractional Plus", 240, 110.5), prop("Fractional Minus", 240, -110.5),
                 prop("Whole Float", 240, -110.0), prop("Whole Int", 240, 110)]
        rows, summary = L.build_ledger([GAME, bad_game], props,
                                       dict(PROJ, **{"CCC@DDD": (20, 21)}), ABBR)
        self.assertEqual(summary["attempted_rows"], 12 + 1 + len(props))
        held = [r for r in rows if r["status"] == "rejected_input"]
        self.assertEqual([r["reject_reason"] for r in held],
                         ["invalid_odds:ml_h", "invalid_odds:odds", "invalid_odds:odds"])
        self.assertTrue(all(r["status"] != "rejected_input" for r in rows
                            if r["selection"].startswith(("Whole Float", "Whole Int"))))

    def test_bad_projection_rejected(self):
        rows, s = L.build_ledger([GAME], [prop("P", 200, -110)],
                                 {"AAA@BBB": (float("nan"), 20)}, ABBR)
        game = [r for r in rows if r["kind"] == "game"]
        self.assertEqual(len(game), 12)
        self.assertTrue(all(r["reject_reason"] == "invalid_input:projection" for r in game))
        self.assertEqual(rows[12]["reject_reason"], "game_not_on_slate")
        self.assertEqual(len(rows), 13)

    def test_rejected_well_formed_game_keeps_each_original_offer(self):
        # duplicate and missing-projection games keep all 12 known offers with odds
        other = dict(GAME, away="CCC", home="DDD")
        rows, s = L.build_ledger([GAME, GAME, other], [], dict(PROJ), ABBR)
        self.assertEqual(s["ledger_rows"], s["attempted_rows"])
        self.assertEqual(len(rows), 36)
        for reason, gm in (("duplicate_offer", "AAA@BBB"), ("missing_input:projection", "CCC@DDD")):
            rej = [r for r in rows if r.get("reject_reason") == reason]
            self.assertEqual(len(rej), 12)
            self.assertEqual({r["game"] for r in rej}, {gm})
            self.assertEqual([r["market"] for r in rej][::2],
                             ["Spread", "Total", "Moneyline", "1H Spread", "1H Total", "1H ML"])
            self.assertTrue(all(r["odds"] is not None and r["selection"] for r in rej))
        priced = [r for r in rows if r["game"] == "AAA@BBB" and r["status"] != "rejected_input"]
        self.assertEqual([(r["market"], r["selection"], r["odds"]) for r in priced],
                         L.game_offers(GAME))


class LegacyRoundingBoundaryTests(unittest.TestCase):
    """Frozen v3 compared totals against the 1-decimal note."""
    PROJ = {"AAA@BBB": (22.27, 22.27)}          # T = 44.54 vs line 44.5

    def _totals(self, legacy):
        rows, s = L.build_ledger([GAME], [], self.PROJ, ABBR, legacy_note_rounding=legacy)
        return {r["selection"]: r for r in rows if r["market"] == "Total"}, s

    def test_legacy_filters_both_sides_at_boundary(self):
        t, s = self._totals(True)
        self.assertEqual(s["filter_basis"], "v3_note_1dp")
        self.assertEqual(t["Over 44.5"]["status"], "filtered_contradicts_projection")
        self.assertEqual(t["Under 44.5"]["status"], "filtered_contradicts_projection")

    def test_full_precision_is_a_different_version(self):
        t, s = self._totals(False)
        self.assertEqual(s["filter_basis"], "full_precision")
        self.assertNotEqual(t["Over 44.5"]["status"], "filtered_contradicts_projection")
        self.assertEqual(t["Under 44.5"]["status"], "filtered_contradicts_projection")

    def test_default_is_legacy(self):
        rows, s = L.build_ledger([GAME], [], self.PROJ, ABBR)
        self.assertEqual(s["filter_basis"], "v3_note_1dp")


class TeamAbbrTests(unittest.TestCase):
    """Dec 12 2026: substring matching let 'LA' capture 'LAC' (LAC@LV props fell to game_not_on_slate)."""

    def test_longest_key_wins_whatever_the_dict_order(self):
        abbr = {"LA": "LA", "LAC": "LAC", "LV": "LV"}
        self.assertEqual(L.team_abbr("LAC", abbr), "LAC")
        self.assertEqual(L.team_abbr("LA", abbr), "LA")

    def test_nickname_substring_still_maps(self):
        self.assertEqual(L.team_abbr("New York Jets", {"Jets": "NYJ", "Bills": "BUF"}), "NYJ")

    def test_two_different_teams_matching_equally_is_refused(self):
        self.assertIsNone(L.team_abbr("Jets Rams", {"Jets": "NYJ", "Rams": "LA"}))


if __name__ == "__main__":
    unittest.main()


class H1AbsentD7(unittest.TestCase):
    """Audit D7 (owner go Dec 19): a game with no 1H lines on the board still prices its full game."""
    G = dict(away="CHI", home="BUF", spread=-3, sp_a=-104, sp_h=-115, total=55.5, o=-116, u=-103, ml_a=145, ml_h=-173)

    def test_full_game_priced_h1_labelled_no_price(self):
        rows, _ = L.build_ledger([dict(self.G)], [], {"CHI@BUF": (23.0, 25.6)}, {})
        self.assertEqual(len(rows), 12)
        fg = [r for r in rows if not r["market"].startswith("1H")]
        h1 = [r for r in rows if r["market"].startswith("1H")]
        self.assertEqual(len(fg), 6)
        self.assertTrue(all(r.get("model_p") is not None for r in fg))
        self.assertEqual({r["reject_reason"] for r in h1}, {L.H1_NO_PRICE})
        self.assertTrue(all(r["odds"] is None and r["status"] == "rejected_input" for r in h1))

    def test_partial_h1_still_rejected(self):
        g = dict(self.G, h1_spread=-1.5)
        rows, _ = L.build_ledger([g], [], {"CHI@BUF": (23.0, 25.6)}, {})
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]["reject_reason"].startswith("missing_input:"))

    def test_missing_full_game_field_still_rejected(self):
        g = dict(self.G); g.pop("ml_h")
        rows, _ = L.build_ledger([g], [], {"CHI@BUF": (23.0, 25.6)}, {})
        self.assertEqual(rows[0]["reject_reason"], "missing_input:ml_h")


class ImpossiblePairRefused(unittest.TestCase):
    """At model weight 0 the card EV is the no-vig price, so a pair that sums below 1 (a capture error;
    real ones sit in the Dec 13 and Dec 15 2026 files) was the only way onto the card."""
    G = dict(GAME, ml_a=150, ml_h=150)

    def test_negative_overround_pair_never_prices_but_the_rest_of_the_game_does(self):
        rows, s = L.build_ledger([self.G], [], PROJ, ABBR)
        ml = [r for r in rows if r["market"] == "Moneyline"]
        self.assertEqual(len(rows), 12)
        self.assertEqual({(r["status"], r["model_p"], r["qualifies"]) for r in ml}, {("rejected_input", None, False)})
        self.assertTrue(all(r["reject_reason"].startswith("novig_sum_out_of_range:") for r in ml))
        self.assertTrue(all(r["model_p"] is not None for r in rows if r["market"] != "Moneyline"))

    def test_typo_price_pair_refused(self):
        rows, _ = L.build_ledger([dict(GAME, o=-900, u=-110)], [], PROJ, ABBR)
        self.assertEqual({r["status"] for r in rows if r["market"] == "Total"}, {"rejected_input"})

    def test_prop_and_extra_pairs(self):
        import extra_markets as XM
        rows, _ = L.build_ledger([GAME], [dict(prop("Qual QB", 240, 130), under=120)], PROJ, ABBR)
        self.assertTrue(rows[-1]["reject_reason"].startswith("novig_sum_out_of_range:"))
        x = dict(game="AAA@BBB", market="Alt Total", line=40.5, over=120, under=110)
        out = XM.extra_rows([x], {"AAA@BBB": GAME}, PROJ)
        self.assertEqual([r["status"] for r in out], ["rejected_input"])
        self.assertTrue(out[0]["reject_reason"].startswith("novig_sum_out_of_range:"))

    def test_runner_card_is_empty_at_weight_zero(self):
        import runit_nfl as RN
        g = dict(self.G, book="DraftKings")
        base = {"AAA@BBB": {"away_pts": 24.0, "home_pts": 25.0, "source": "T", "ratings_half_present": True}}
        res = RN.run({"games": [g], "props": []}, base, abbr=ABBR, config={"book": "DraftKings"})
        self.assertEqual([r["selection"] for r in res["card"]], [])


class TwoSidedPropD6(unittest.TestCase):
    """Audit D6: with DK's Under price present, the market probability is the two-sided no-vig price."""
    G = dict(away="AAA", home="BBB", spread=-3, sp_a=-110, sp_h=-110, total=44.5, o=-110, u=-110, ml_a=140, ml_h=-160,
             h1_spread=-1.5, h1_a=-110, h1_h=-110, h1_total=22.5, h1_o=-110, h1_u=-110, h1_ml_a=130, h1_ml_h=-150)

    def prop_row(self, **kw):
        p = dict(file="8.03.30", game=["AAA", "BBB"], player="Q B", line=214, odds=-113, **kw)
        rows, _ = L.build_ledger([dict(self.G)], [p], {"AAA@BBB": (20.0, 24.5)}, {"AAA": "AAA", "BBB": "BBB"})
        return [r for r in rows if r["kind"] == "prop"][0]

    def test_two_sided_novig_used(self):
        r = self.prop_row(under=-111)
        self.assertEqual(r["vig_basis"], "two_sided_novig")
        self.assertAlmostEqual(r["market_p"], L.nv(-113, -111)[0])

    def test_one_sided_fallback_unchanged(self):
        r = self.prop_row()
        self.assertEqual(r["vig_basis"], "assumed_one_sided_1.045")
        self.assertAlmostEqual(r["market_p"], L.imp(-113) / L.ONE_SIDED_VIG)

    def test_invalid_under_falls_back(self):
        self.assertEqual(self.prop_row(under=-50)["vig_basis"], "assumed_one_sided_1.045")
