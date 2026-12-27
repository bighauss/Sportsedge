"""EndzoneAPI intake guards (independent repro of Dot's Dec 26 audit findings). PAPER / 0u. Synthetic only."""
import copy, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import endzone_dk_rows as E  # noqa: E402
from test_endzone_dk_rows import START, odds, p  # noqa: E402

ASOF = "2026-12-26T20:30:00Z"


def tweak(fn, **snap):
    d = copy.deepcopy(odds())
    fn(d["data"]); d["data"]["books"][0]["latest"].update(snap)
    return d


class GameGuards(unittest.TestCase):
    def refused(self, payload, why):
        rows, refused = E.endzone_game_rows([payload], ASOF)
        self.assertEqual(rows, [], why)
        self.assertEqual(len(refused), 1, why)

    def test_explicit_non_pregame_snapshot_refused(self):
        self.refused(tweak(lambda g: None, is_pregame=False), "is_pregame false")

    def test_pregame_true_or_absent_still_accepted(self):
        for payload in (odds(), tweak(lambda g: None, is_pregame=True)):
            rows, refused = E.endzone_game_rows([payload], ASOF)
            self.assertEqual((len(rows), refused), (1, []))

    def test_blank_or_self_matched_teams_refused(self):
        self.refused(tweak(lambda g: g.update(away_team="")), "blank away")
        self.refused(tweak(lambda g: g.update(home_team="  ")), "blank home")
        self.refused(tweak(lambda g: g.update(away_team="IND")), "self match")

    def test_nonpositive_total_refused(self):
        self.refused(tweak(lambda g: None, total=0), "zero total")
        self.refused(tweak(lambda g: None, total=-10.5), "negative total")

    def test_same_game_id_with_conflicting_identity_refused(self):
        older = tweak(lambda g: g.update(home_team="KC"), captured_at="2026-12-26T11:00:00Z")
        rows, refused = E.endzone_game_rows([older, odds()], ASOF)
        self.assertEqual(rows, [])
        self.assertTrue(any("conflicting event identity" in r["reason"] for r in refused))

    def test_same_game_id_consistent_vintages_keep_latest(self):
        older = tweak(lambda g: None, captured_at="2026-12-26T11:00:00Z", total=52.5)
        rows, refused = E.endzone_game_rows([older, odds()], ASOF)
        self.assertEqual(([r["total"] for r in rows], refused), ([53.5], []))


class PropGuards(unittest.TestCase):
    def test_explicit_non_pregame_prop_refused(self):
        x = dict(p(), is_pregame=False)
        rows, refused = E.endzone_rows([x], ASOF)
        self.assertEqual((rows, len(refused)), ([], 1))
        rows, _ = E.endzone_rows([dict(p(), is_pregame=True)], ASOF)
        self.assertEqual(len(rows), 1)


class FollowUps(unittest.TestCase):
    """Cases raised on #687 after the first guard PR (Dot, ChatGPT, independent review)."""
    def test_game_id_missing_blank_or_non_string_refused(self):
        for gid in (None, "", "   ", 401):
            rows, refused = E.endzone_game_rows([tweak(lambda g: g.update(game_id=gid))], ASOF)
            self.assertEqual((rows, len(refused)), ([], 1), gid)
        for gid in (None, "  "):
            rows, refused = E.endzone_rows([dict(p(), game_id=gid)], ASOF)
            self.assertEqual((rows, len(refused)), ([], 1), gid)

    def test_self_match_ignores_case_and_space(self):
        rows, refused = E.endzone_game_rows([tweak(lambda g: g.update(away_team=" ind "))], ASOF)
        self.assertEqual((rows, len(refused)), ([], 1))

    def test_equal_times_with_different_offsets_are_not_a_conflict(self):
        a = odds()
        b = tweak(lambda g: g.update(kickoff="2026-12-26T15:30:00-06:00"), captured_at="2026-12-26T06:05:47-06:00")
        rows, refused = E.endzone_game_rows([a, b], ASOF)
        self.assertEqual((len(rows), refused), (1, []))
        x, y = p(), dict(p(), captured_at="2026-12-26T04:05:52-06:00", scheduled_start="2026-12-26T15:30:00-06:00")
        rows, refused = E.endzone_rows([x, y], ASOF)
        self.assertEqual((len(rows), refused), (1, []))

    def test_different_quotes_at_the_same_instant_still_conflict(self):
        rows, refused = E.endzone_rows([p(), dict(p(), over_odds=-120)], ASOF)
        self.assertEqual(rows, [])
        self.assertTrue(any(r["reason"] == "conflicting latest quotes" for r in refused))

    def test_oversized_integers_refused_not_crash(self):
        rows, refused = E.endzone_rows([dict(p(), over_odds=10 ** 400)], ASOF)
        self.assertEqual((rows, len(refused)), ([], 1))
        rows, refused = E.endzone_game_rows([tweak(lambda g: None, ml_home=10 ** 400)], ASOF)
        self.assertEqual((rows, len(refused)), ([], 1))

    def test_one_name_two_ids_or_one_id_two_names_held(self):
        rows, refused = E.endzone_rows([p(), dict(p(), gsis_id="00-Z", line=40.5,
                                                  captured_at="2026-12-26T09:00:00Z")], ASOF)
        self.assertEqual(rows, [])
        self.assertEqual(sum(r["reason"].startswith("ambiguous player identity") for r in refused), 2)
        rows, refused = E.endzone_rows([p(), dict(p(name="B"), gsis_id="00-A", captured_at="2026-12-26T09:00:00Z")], ASOF)
        self.assertEqual(rows, [])
        self.assertEqual(sum(r["reason"].startswith("ambiguous player identity") for r in refused), 2)

    def test_same_name_same_id_vintages_keep_latest(self):
        rows, refused = E.endzone_rows([p(), dict(p(), line=40.5, captured_at="2026-12-26T09:00:00Z")], ASOF)
        self.assertEqual(([r["line"] for r in rows], refused), ([50.5], []))

    def test_malformed_event_is_refused_and_the_next_valid_one_survives(self):
        for bad in (None, 7, {"data": None}, {"data": {"books": None}}, {"data": {"books": [None]}},
                    {"data": {"books": "dk"}}, {"data": {"away_team": "A", "home_team": "B",
                                                        "books": [{"bookmaker": "draftkings", "latest": 3}]}}):
            rows, refused = E.endzone_game_rows([bad, odds()], ASOF)
            self.assertEqual((len(rows), len(refused)), (1, 1), bad)

    def test_malformed_prop_is_refused_and_the_next_valid_one_survives(self):
        for bad in (None, "x", dict(p(), game_id=["a"]), dict(p(), gsis_id={"x": 1})):
            rows, refused = E.endzone_rows([bad, p()], ASOF)
            self.assertEqual((len(rows), len(refused)), (1, 1), bad)

    def test_whole_number_lines_are_accepted(self):
        rows, refused = E.endzone_game_rows([tweak(lambda g: None, spread_home=3, spread_away=-3, total=44)], ASOF)
        self.assertEqual(([(r["spread"], r["total"]) for r in rows], refused), ([(3.0, 44.0)], []))
        rows, refused = E.endzone_rows([dict(p(), line=4)], ASOF)
        self.assertEqual(([r["line"] for r in rows], refused), ([4.0], []))

    def test_zero_or_negative_prop_line_refused(self):
        for bad in (0, -0.5, -10.5):
            rows, refused = E.endzone_rows([dict(p(), line=bad)], ASOF)
            self.assertEqual((rows, len(refused)), ([], 1), bad)

    def test_player_identity_is_checked_across_markets_of_one_game(self):
        a = p(); b = dict(p(), market="player_receptions", line=4.5, gsis_id="00-OTHER")
        rows, refused = E.endzone_rows([a, b], ASOF)
        self.assertEqual(rows, [])
        self.assertEqual(sum(r["reason"].startswith("ambiguous player identity") for r in refused), 2)

    def test_conflicting_scheduled_start_for_one_game_refuses_its_props(self):
        b = dict(p(name="B"), gsis_id="00-B", scheduled_start="2026-12-26T22:30:00Z")
        rows, refused = E.endzone_rows([p(), b], ASOF)
        self.assertEqual(rows, [])
        self.assertEqual(sum(r["reason"] == "conflicting scheduled start for the game" for r in refused), 2)
        same = dict(p(name="B"), gsis_id="00-B", scheduled_start="2026-12-26T15:30:00-06:00")
        rows, refused = E.endzone_rows([p(), same], ASOF)
        self.assertEqual((len(rows), refused), (2, []))


START = "2026-12-26T21:30:00.000Z"


def own(name, market="reception_yds", **kw):
    return dict({"player": name, "market": market, "line": 49.5, "over": -115, "under": -105,
                 "captured_at": "2026-12-26T20:00:00Z", "scheduled_start": START}, **kw)


class SameThingTwoSpellings(unittest.TestCase):
    """The owner's capture wins, whatever way the two sources spell a player or a team."""
    def test_owner_prop_wins_across_punctuation_accents_and_suffix(self):
        for mine, theirs in (("Kenneth Walker", "Kenneth Walker III"), ("AJ Brown", "A.J. Brown"),
                             ("Amon-Ra St Brown", "Amon-Ra St. Brown"), ("D\u2019Andre Swift", "D'Andre Swift"),
                             ("Jose Ramirez", "Jos\u00e9 Ram\u00edrez")):
            ez, _ = E.endzone_rows([dict(p(theirs), gsis_id="00-1")], ASOF)
            out = E.merge([own(mine)], ez)
            self.assertEqual([(r["player"], r["source"]) for r in out], [(mine, "owner_capture")], mine)
            self.assertEqual(E.compare([own(mine)], ez)["matched"], 1)

    def test_a_namesake_with_a_suffix_stays_a_second_player(self):
        ez, refused = E.endzone_rows([dict(p("Michael Carter"), gsis_id="00-1"),
                                      dict(p("Michael Carter II", line=9.5), gsis_id="00-2")], ASOF)
        self.assertEqual((len(ez), refused), (2, []))
        out = E.merge([own("Michael Carter")], ez)
        self.assertEqual([(r["player"], r["source"]) for r in out],
                         [("Michael Carter", "owner_capture"), ("Michael Carter II", "endzoneapi_draftkings")])
        with self.assertRaisesRegex(ValueError, "ambiguous owner prop"):
            E.merge([own("Michael Carter Jr.")], ez)

    def test_one_id_spelled_two_ways_is_one_player(self):
        rows, refused = E.endzone_rows([dict(p("A.J. Brown"), gsis_id="00-1"),
                                        dict(p("AJ Brown", line=40.5), gsis_id="00-1", captured_at="2026-12-26T09:00:00Z")], ASOF)
        self.assertEqual(([r["line"] for r in rows], refused), ([50.5], []))

    def test_one_id_with_and_without_the_suffix_is_one_player(self):
        old = dict(p("Kenneth Walker", line=40.5), gsis_id="00-1", captured_at="2026-12-26T09:00:00Z")
        rows, refused = E.endzone_rows([dict(p("Kenneth Walker III"), gsis_id="00-1"), old], ASOF)
        self.assertEqual(([(r["player"], r["line"]) for r in rows], refused), ([("Kenneth Walker III", 50.5)], []))

    def test_a_suffix_is_not_ignored_when_the_ids_differ(self):
        ez, _ = E.endzone_rows([dict(p("Michael Carter II"), gsis_id="00-2")], ASOF)
        self.assertEqual(len(E.merge([own("Michael Carter", gsis_id="00-1")], ez)), 2)
        self.assertNotEqual(E._name("Dee V", suffix=False), E._name("Dee", suffix=False))

    def test_owner_game_wins_across_team_spellings(self):
        ez, _ = E.endzone_game_rows([odds()], ASOF)
        for away, home in (("Cincinnati Bengals", "Indianapolis Colts"), ("CIN Bengals", "IND Colts"), ("cin", "ind")):
            g = dict(ez[0], away=away, home=home, spread=9.0, source="owner_capture"); del g["game_id"]
            board = E.build_board({"games": [g]}, ez, E.endzone_rows([p()], ASOF)[0], E._t(ASOF))
            self.assertEqual([(x["away"], x["spread"]) for x in board["games"]], [(away, 9.0)])
            self.assertEqual([x["game"] for x in board["props"]], [[away, home]])
        la = tweak(lambda x: x.update(away_team="LA", home_team="SEA", game_id="G2"))
        ez, _ = E.endzone_game_rows([la], ASOF)
        self.assertEqual(len(E.merge_games([dict(ez[0], away="LAR")], ez)), 1)

    def test_reversed_home_and_away_is_refused_not_a_second_game(self):
        ez, _ = E.endzone_game_rows([odds()], ASOF)
        with self.assertRaisesRegex(ValueError, "both orientations"):
            E.merge_games([dict(ez[0], away="IND", home="CIN")], ez)


    def test_a_rematch_weeks_later_with_sides_swapped_is_a_second_game(self):
        ez, _ = E.endzone_game_rows([odds()], ASOF)
        later = dict(ez[0], away="IND", home="CIN", kickoff="2027-01-09T21:30:00Z", game_id="G9")
        self.assertEqual(len(E.merge_games([later], ez)), 2)

    def test_board_prop_owner_ladder_wins_across_suffix_but_namesakes_both_stay(self):
        gm, _ = E.endzone_game_rows([odds()], ASOF)
        mine = dict(own("Kenneth Walker"), book="DK", game=["Bengals", "Colts"], file="8.03.35", odds=-110, line=51)
        ez, _ = E.endzone_rows([dict(p("Kenneth Walker III"), gsis_id="1"), dict(p("Michael Carter"), gsis_id="2"),
                                dict(p("Michael Carter II"), gsis_id="3")], ASOF)
        board = E.build_board({"props": [mine]}, gm, ez, E._t(ASOF))
        self.assertEqual([x["player"] for x in board["props"]], ["Kenneth Walker", "Michael Carter", "Michael Carter II"])
        board = E.build_board({"props": [dict(mine, player="Michael Carter")]}, gm, ez, E._t(ASOF))
        self.assertEqual([x["player"] for x in board["props"]], ["Michael Carter", "Kenneth Walker III", "Michael Carter II"])

    def test_a_player_the_owner_lists_twice_with_and_without_suffix_is_not_doubled(self):
        ez, _ = E.endzone_rows([dict(p("Michael Carter II"), gsis_id="00-2")], ASOF)
        out = E.merge([own("Michael Carter"), own("Michael Carter II")], ez)
        self.assertEqual([r["source"] for r in out], ["owner_capture"] * 2)
        self.assertEqual(E._provider_rows([own("Michael Carter"), own("Michael Carter II")], ez), [[], ez])


class QuoteSanity(unittest.TestCase):
    def test_quote_older_than_a_day_is_not_the_current_price(self):
        rows, refused = E.endzone_rows([p(cap="2026-12-25T20:29:59Z")], ASOF)
        self.assertEqual((rows, refused[0]["reason"]), ([], "captured more than 24 h before the run"))
        rows, refused = E.endzone_game_rows([odds(cap="2026-12-20T12:00:00Z")], ASOF)
        self.assertEqual((rows, refused[0]["reason"]), ([], "captured more than 24 h before the run"))

    def test_two_prices_that_together_beat_even_money_are_refused(self):
        """One book never offers +150 on both sides: a price is wrong, and it would show as free EV."""
        rows, refused = E.endzone_rows([p(o=150, u=140), p("B", o=100, u=100)], ASOF)
        self.assertEqual(([r["player"] for r in rows], refused[0]["reason"]), (["B"], "NOVIG_SUM_OUT_OF_RANGE: overround -0.183"))
        for bad in ({"ml_home": 341, "ml_away": 436}, {"spread_home_odds": 112}, {"total_under_odds": 140}):
            rows, refused = E.endzone_game_rows([tweak(lambda g: None, **bad)], ASOF)
            self.assertEqual((rows, len(refused)), ([], 1), bad)

class QuoteSanityAndOrientation(unittest.TestCase):
    """Adversarial intake findings, 2026-12-26 (synthetic prices only)."""
    def test_impossible_or_implausible_game_pairs_refused(self):
        for snap in (dict(spread_home_odds=150, spread_away_odds=150), dict(total_over_odds=-400, total_under_odds=-400),
                     dict(ml_home=50000), dict(ml_away=-6000), dict(spread_home_odds=105, spread_away_odds=-100)):
            rows, refused = E.endzone_game_rows([tweak(lambda g: None, **snap)], ASOF)
            self.assertEqual((rows, len(refused)), ([], 1), snap)
            self.assertTrue(any(k in refused[0]["reason"] for k in ("IMPLAUSIBLE_PRICE", "NOVIG_SUM")), refused)

    def test_ordinary_wide_pairs_still_accepted(self):
        for snap in (dict(ml_home=1200, ml_away=-3000), dict(spread_home_odds=-100, spread_away_odds=-100),
                     dict(total_over_odds=-130, total_under_odds=-130)):
            rows, refused = E.endzone_game_rows([tweak(lambda g: None, **snap)], ASOF)
            self.assertEqual((len(rows), refused), (1, []), snap)

    def test_impossible_prop_pair_refused(self):
        for o, u in ((150, 150), (50000, -120)):
            rows, refused = E.endzone_rows([dict(p(), over_odds=o, under_odds=u)], ASOF)
            self.assertEqual((rows, len(refused)), ([], 1), (o, u))

    def owner_game(self, away, home, **kw):
        g = dict(book="DK", away=away, home=home, spread=-9.5, sp_a=-107, sp_h=-112, total=53.5, o=-115, u=-104,
                 ml_a=-436, ml_h=341, captured_at="2026-12-26T12:10:00Z", kickoff="2026-12-26T21:30:00.000Z")
        g.update(kw)
        return g

    def test_matchup_listed_both_ways_refused(self):
        gm, _ = E.endzone_game_rows([odds()], ASOF)   # CIN @ IND
        with self.assertRaisesRegex(ValueError, "both orientations"):
            E.build_board({"games": [self.owner_game("IND", "CIN")]}, gm, [], E._t(ASOF))
        with self.assertRaisesRegex(ValueError, "both orientations"):
            E.build_board({"games": [self.owner_game("CIN", "IND"), self.owner_game("IND", "CIN")]}, [], [], E._t(ASOF))
        board = E.build_board({"games": [self.owner_game("CIN", "IND")]}, gm, [], E._t(ASOF))
        self.assertEqual([(g["away"], g["home"]) for g in board["games"]], [("CIN", "IND")])

    def test_owner_game_pair_sanity(self):
        with self.assertRaisesRegex(ValueError, "NOVIG_SUM"):
            E.build_board({"games": [self.owner_game("CIN", "IND", sp_a=150, sp_h=150)]}, [], [], E._t(ASOF))


class ReviewDot866(unittest.TestCase):
    """Independent review of #866 (ChatGPT "Dot") and break test round 3, 2026-12-27. Synthetic prices only."""
    owner_game = QuoteSanityAndOrientation.owner_game

    def test_case_or_space_variant_reverse_alias_refused(self):
        gm, _ = E.endzone_game_rows([odds()], ASOF)   # CIN @ IND
        for away, home in (("ind", "CIN"), ("IND ", " cin"), ("Ind", "Cin")):
            with self.subTest(away=away, home=home), self.assertRaisesRegex(ValueError, "both orientations"):
                E.build_board({"games": [self.owner_game(away, home, spread=9.5, ml_a=-436, ml_h=341)]}, gm, [],
                              E._t(ASOF))
        # same orientation, different case: one matchup, and the owner's row is the one kept
        board = E.build_board({"games": [self.owner_game("cin", "IND ", spread=9.5, ml_a=341, ml_h=-436)]}, gm, [], E._t(ASOF))
        self.assertEqual(len(board["games"]), 1)
        with self.assertRaises(ValueError):   # listed twice inside one capture
            E.build_board({"games": [self.owner_game("cin", "IND "), self.owner_game("CIN", "IND")]}, [], [], E._t(ASOF))

    def test_explicit_alt_spread_marker_refused(self):
        for snap in (dict(market="Alt Spread"), dict(market_type="alternate_spreads"), dict(is_alternate=True),
                     dict(alt=True), dict(line_type="ALT")):
            with self.subTest(snap=snap):
                rows, refused = E.endzone_game_rows([tweak(lambda g: None, **snap)], ASOF)
                self.assertEqual((rows, len(refused)), ([], 1))
                self.assertIn("NO ALTS", refused[0]["reason"])
        rows, refused = E.endzone_game_rows([tweak(lambda g: g.update(market="AltSpread"))], ASOF)
        self.assertEqual(rows, [])
        for marker in (dict(market="Alt Spread"), dict(alternate=True)):
            with self.subTest(owner=marker), self.assertRaisesRegex(ValueError, "NO ALTS"):
                E.build_board({"games": [self.owner_game("CIN", "IND", **marker)]}, [], [], E._t(ASOF))
        # "Baltimore" is not an alt marker
        rows, refused = E.endzone_game_rows([tweak(lambda g: None, market="Baltimore spread")], ASOF)
        self.assertEqual((len(rows), refused), (1, []))

    def test_scientific_or_decimal_price_string_refused(self):
        for bad in ("1.1e2", "-1.12E2", "1e3", "110.0", "0x6e", "+-110", "nan"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                E._price(bad)
        self.assertEqual([E._price(x) for x in ("+110", "-112", " 341 ", -436, 120.0)], [110, -112, 341, -436, 120])
        rows, refused = E.endzone_game_rows([tweak(lambda g: None, ml_home="3.41e2")], ASOF)
        self.assertEqual((rows, len(refused)), ([], 1))

    def test_spread_sign_contradicting_moneyline_refused(self):
        rows, refused = E.endzone_game_rows([odds(sh=-9.5, sa=9.5)], ASOF)   # home -9.5 but home ML +341
        self.assertEqual((rows, len(refused)), ([], 1))
        self.assertIn("SPREAD_SIGN_DISAGREES_ML", refused[0]["reason"])
        for snap in (dict(spread_home=0, spread_away=0),   # pick'em spread is not checked
                     dict(spread_home=-1.5, spread_away=1.5, ml_home=100, ml_away=-100)):   # even-money ML
            rows, refused = E.endzone_game_rows([tweak(lambda g: None, **snap)], ASOF)
            self.assertEqual((len(rows), refused), (1, []), snap)

    def test_owner_prop_pairs_checked_with_pair_sanity(self):
        board = {"games": [self.owner_game("CIN", "IND", spread=9.5)],
                 "props": [dict(book="DK", player="A", game=["CIN", "IND"], file="8.03.35", line=51, odds=150,
                                under=150, captured_at="2026-12-26T12:10:00Z", scheduled_start=START)]}
        with self.assertRaisesRegex(ValueError, "NOVIG_SUM"):
            E.build_board(board, [], [], E._t(ASOF))
        board["props"][0].update(odds=-110, under=-110)
        self.assertEqual(len(E.build_board(board, [], [], E._t(ASOF))["props"]), 1)

    def test_cli_owner_capture_prop_pair_sanity(self):
        import json as _json, tempfile as _tf
        d = Path(_tf.mkdtemp())
        (d / "ez.json").write_text(_json.dumps({"data": {"props": [p("A")]}}))
        (d / "cap.json").write_text(_json.dumps([{"player": "B", "market": "receptions", "line": 4.5, "over": 50000,
                                                  "under": -120, "captured_at": "2026-12-26T12:00:00Z",
                                                  "scheduled_start": START}]))
        with self.assertRaisesRegex(ValueError, "IMPLAUSIBLE_PRICE"):
            E.main(["--endzone", str(d / "ez.json"), "--capture", str(d / "cap.json"), "--asof-utc", ASOF,
                    "--out", str(d / "rows.json")])
        self.assertFalse((d / "rows.json").exists())


if __name__ == "__main__":
    unittest.main()
