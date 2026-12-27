"""Adversarial regressions for the NFL runner, its ledger and its grader. Invented prices and scores only."""
import copy
import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import grade_runit as GR  # noqa: E402
import runit_ledger as L  # noqa: E402
import runit_nfl as R  # noqa: E402
from test_runit_nfl import game  # noqa: E402

ABBR = {t: t for t in ("NYJ", "BUF", "LV", "KC")}


def base(away=20.0, home=24.0, key="NYJ@BUF"):
    return {key: {"away_pts": away, "home_pts": home, "source": "t", "ratings_half_present": True}}


def board(*games, **kw):
    return {"games": list(games) or [game("NYJ", "BUF", -3.5, 44.5)], "props": [], "abbr": ABBR, **kw}


def prop(player, line, odds=-110, teams=("NYJ", "BUF"), file="8.03.35", **kw):
    return dict(book="DK", file=file, game=list(teams), player=player, line=line, odds=odds, **kw)


def alt_total(line, over=-110, under=-110, **kw):
    return dict(book="DK", game="NYJ@BUF", market="Alt Total", line=line, over=over, under=under, **kw)


def alt_spread(team, line, odds=-110, opp=-110):
    return dict(book="DK", game="NYJ@BUF", market="Alt Spread", team=team, line=line, odds=odds, opp_odds=opp)


class ScheduleInputs(unittest.TestCase):
    HDR = ["game_id", "season", "game_type", "week", "gameday", "gametime", "away_team", "away_score", "home_team",
           "home_score", "location", "away_rest", "home_rest", "spread_line", "total_line", "roof", "temp", "wind",
           "away_qb_id", "home_qb_id"]

    def project(self, slate, location="Home"):
        teams = ["BUF", "NYJ", "KC", "LV"]
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "h.csv")
            with open(p, "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(self.HDR)
                for wk in range(1, 15):
                    for a, h in ((teams[wk % 4], teams[(wk + 1) % 4]), (teams[(wk + 2) % 4], teams[(wk + 3) % 4])):
                        w.writerow([f"2025_{wk}_{a}_{h}", 2025, "REG", wk, f"2025-09-{wk + 6:02d}", "13:00", a, 17, h, 24,
                                    "Home", 7, 7, "", "", "outdoors", 60, 5, a + "Q", h + "Q"])
                w.writerow(["2025_15_NYJ_BUF", 2025, "REG", 15, "2025-10-05", "09:30", "NYJ", "", "BUF", "", location,
                            7, 7, "", "", "outdoors", "", "", "NYJQ", "BUFQ"])
            return R.r2_base_projections(str(p), slate, "2025-10-04T17:00:00Z")

    def test_neutral_site_comes_from_the_schedule_row(self):
        slate = [{"away": "NYJ", "home": "BUF"}]
        margin = lambda b: b[0]["NYJ@BUF"]["home_pts"] - b[0]["NYJ@BUF"]["away_pts"]  # noqa: E731
        home, neutral = self.project(slate), self.project(slate, "Neutral")
        told = self.project([dict(slate[0], neutral=True)], "Neutral")
        self.assertGreater(margin(home), 3)
        self.assertAlmostEqual(margin(neutral), margin(told))
        self.assertTrue(any("neutral" in n for n in neutral[1]))
        # a board that contradicts the schedule is left unprojected, whichever of the two is wrong (#867)
        held = self.project([dict(slate[0], neutral=False)], "Neutral")
        self.assertEqual(held[0], {})
        self.assertTrue(any("not projected" in n for n in held[1]))

    def test_explicit_null_inputs_default_instead_of_crashing(self):
        """A board that writes null for an input nobody filled is the same as leaving the key out."""
        slate = [{"away": "KC", "home": "LV", "neutral": False}]    # no upcoming schedule row: nothing is filled in
        nulls = [dict(slate[0], home_rest=None, away_rest=None, home_qb_new=None, away_qb_new=None, roof=None)]
        self.assertEqual(self.project(nulls)[0]["KC@LV"], self.project(slate)[0]["KC@LV"])


class ReadyRows(unittest.TestCase):
    """What the ledger file says about a row must describe the probabilities it carries."""

    @staticmethod
    def run_it(b, bs=None, **kw):
        return R.run(copy.deepcopy(b), copy.deepcopy(bs or base()), **kw)

    @staticmethod
    def blended(r):
        d, w = L.dec(r["odds"]), L.BLEND_MODEL
        p = w * r["model_p"] + (1 - w) * r["market_p"] * (1 - r["p_push"])
        return p * (d - 1) - (1 - p - r["p_push"])

    def test_blended_ev_and_status_follow_the_repriced_probability(self):
        for spread, total in ((-3.0, 44.0), (-3.5, 41.0), (-7.0, 47.0), (-2.5, 43.5)):
            for r in self.run_it(board(game("NYJ", "BUF", spread, total)))["rows"]:
                if r.get("model_p") is None:
                    continue
                self.assertAlmostEqual(r["blended_ev"], self.blended(r), places=9, msg=r["selection"])
                if r["status"] in ("filtered_contradicts_projection", "deduped_same_signal"):
                    continue
                fits = L.EV_MIN <= r["raw_ev"] <= L.EV_MAX and r["blended_ev"] > 0
                self.assertEqual(r["qualifies"], fits, (r["selection"], r["raw_ev"], r["blended_ev"], r["status"]))

    def test_status_moves_when_the_key_number_moves_the_edge(self):
        """BUF -2.5 at a fair price: the plain normal and the key-number pricing sit on different sides of a cut."""
        moved = 0
        for home in [22 + i / 10 for i in range(30)]:
            for odds in (-102, 100, 104, 108):
                b = board(game("NYJ", "BUF", -3.0, 44.5))
                b["games"][0].update(sp_h=odds, sp_a=-110 if odds > 0 else -120)
                kw = lambda p: self.run_it(b, base(20.0, home), config={"pricing": p})["rows"][0]  # noqa: E731
                old, new = kw("V3_NORMAL"), kw("R2_KEYWEIGHTED")
                want = L.EV_MIN <= new["raw_ev"] <= L.EV_MAX and self.blended(new) > 0
                self.assertEqual(new["qualifies"], want, (home, odds))
                moved += old["qualifies"] != new["qualifies"]
        self.assertGreater(moved, 0)

    def held_and_open(self):
        """NYJ@BUF agrees with the market; LV@KC is 12 points off its spread and carries the 6-point hold."""
        b = board(game("NYJ", "BUF", -2.5, 44.5), game("LV", "KC", -2.5, 46.5))
        b["games"][0].update(sp_h=102, sp_a=-122, ml_h=-125, ml_a=105)
        return self.run_it(b, {**base(20.0, 24.5), **base(17.0, 29.0, "LV@KC")})

    def test_a_held_row_is_never_in_the_display_set(self):
        rows = self.held_and_open()["rows"]
        self.assertTrue([r for r in rows if r["qualifies"] and r.get("policy_holds")])
        shown = [r for r in rows if r["on_image"]]
        self.assertTrue(shown)
        self.assertFalse([r["selection"] for r in shown if r["policy_holds"] or r["status"] != "on_card"])
        self.assertEqual(sorted(r["display_rank"] for r in shown), list(range(1, len(shown) + 1)))

    def test_manifest_summary_counts_the_rows_that_were_saved(self):
        b = board(props=[prop("A Receiver", 50)], extra=[alt_total(40.5), dict(alt_total(60.5), book="FD")])
        for res in (self.held_and_open(), self.run_it(b)):
            rows, s = res["rows"], res["ledger_summary"]
            count = {}
            for r in rows:
                count[r["status"]] = count.get(r["status"], 0) + 1
            self.assertEqual(s["status_counts"], count)
            self.assertEqual((s["ledger_rows"], s["attempted_rows"]), (len(rows), len(rows)))
            self.assertEqual(s["qualifies"], sum(bool(r["qualifies"]) for r in rows))
            self.assertEqual(s["on_image"], sum(bool(r["on_image"]) for r in rows))


class Holds(unittest.TestCase):
    run_it = staticmethod(ReadyRows.run_it)

    def test_gap_hold_uses_the_chance_given_no_push(self):
        """The no-vig price is a chance given no push. On a line of 3 the model's raw win chance is not."""
        rows = [dict(game="NYJ@BUF", kind="game", market="Alt Spread", selection=s, odds=-110, model_p=p, p_push=.10,
                     market_p=.5, raw_ev=.05, blended_ev=.01, status="on_card", qualifies=True, pricing="R2_KEYWEIGHTED")
                for s, p in (("BUF -3", .57), ("NYJ +3", .37))]          # .633 and .411 given no push
        R.apply_policy(rows, {}, {}, {})
        self.assertEqual([r["policy_holds"] for r in rows], [["GAP_HOLD_GT_12PP"], []])
        self.assertAlmostEqual(float(rows[0]["policy"]["general"]["raw_gap_pp"]), 100 * (.57 / .9 - .5))
        self.assertEqual(rows[0]["model_p"], .57)                         # the row keeps its own win chance

    def test_first_half_moneyline_tie_is_not_a_gap(self):
        b = board(game("NYJ", "BUF", -7.0, 44.5, ))
        b["games"][0].update(ml_h=-300, ml_a=240, h1_ml_h=-260, h1_ml_a=210)
        r = next(x for x in self.run_it(b, base(18.0, 25.0))["rows"] if x["selection"] == "BUF 1H ML")
        want = abs(r["model_p"] / (1 - r["p_push"]) - r["market_p"]) * 100
        self.assertAlmostEqual(float(r["policy"]["general"]["raw_gap_pp"]), want)

    def test_unusable_main_price_does_not_lift_the_line_hold(self):
        """KC -2.5 against a 12-point projection is held at 6 points. A mistyped spread price removed the spread row,
        and the hold with it, so the moneyline and first half were free to play."""
        g = game("LV", "KC", -2.5, 46.5)
        proj = base(17.0, 29.0, "LV@KC")
        for broken in ({}, {"sp_a": 150, "sp_h": 150}):
            rows = self.run_it(board(dict(g, **broken)), proj)["rows"]
            dep = [r for r in rows if r["market"] in ("Moneyline", "1H Spread", "1H ML") and r.get("model_p") is not None]
            self.assertEqual(len(dep), 6)
            self.assertTrue(all("XMARKET_DEP_HOLD:SPREAD" in r["policy_holds"] for r in dep), broken)
        b = board(dict(game("LV", "KC", -11.5, 36.5), o=150, u=150, ml_h=-600, ml_a=430, h1_ml_h=-300, h1_ml_a=240))
        rows = self.run_it(b, proj)["rows"]
        self.assertTrue(all("XMARKET_DEP_HOLD:TOTAL" in r["policy_holds"] for r in rows if r["market"] == "1H Total"))


class BoardRows(unittest.TestCase):
    run_it = staticmethod(ReadyRows.run_it)

    @staticmethod
    def of(res, market):
        return [r for r in res["rows"] if r["market"] == market and r["kind"] == ("prop" if market == "Rec Yds" else "game")]

    def test_one_prop_at_two_prices_is_held_whichever_comes_first(self):
        a, b = prop("A Receiver", 50, -110), prop("A Receiver", 50, 145)
        for props in ([a, b], [b, a], [prop("A Receiver", 50, -110, under=-110), a]):
            rows = self.of(self.run_it(board(props=props)), "Rec Yds")
            self.assertEqual([r["reject_reason"] for r in rows], ["conflicting_duplicate_offer"] * 2)
        rows = self.of(self.run_it(board(props=[a, dict(a), prop("B Receiver", 50, 120)])), "Rec Yds")
        self.assertEqual([r["reject_reason"] == "duplicate_offer" for r in rows], [False, True, False])

    def test_one_alternate_line_at_two_prices_is_held(self):
        for pair in ([alt_total(38.5, -200, 160), alt_total(38.5, -150, 120)],
                     [alt_spread("BUF", -6.5, 120, -145), alt_spread("NYJ", 6.5, -170, 140)]):
            rows = self.of(self.run_it(board(extra=pair)), pair[0]["market"])
            self.assertEqual([r["reject_reason"] for r in rows], ["conflicting_duplicate_offer"] * 2)

    def test_one_alternate_line_sent_twice_is_priced_once(self):
        for pair in ([alt_total(38.5, -200, 160), alt_total(38.5, -200, 160)],
                     [alt_spread("BUF", -6.5, 120, -145), alt_spread("NYJ", 6.5, -145, 120)]):
            rows = self.of(self.run_it(board(extra=pair)), pair[0]["market"])
            self.assertEqual([r["reject_reason"] for r in rows if r["status"] == "rejected_input"], ["duplicate_offer"])
            self.assertEqual(sum(r.get("model_p") is not None for r in rows), 2)

    def test_a_malformed_alternate_row_is_rejected_not_a_crash(self):
        good = alt_total(38.5, -200, 160)
        bad = [dict(good, game=["NYJ", "BUF"]), dict(good, market=["Alt Total"]), dict(good, game={"a": 1}),
               dict(alt_spread("BUF", -6.5), team=["BUF"]), dict(good, line=38.3), dict(good, line="38.5"), dict(good, line=float("nan"))]
        rows = [r for r in self.run_it(board(extra=[*bad, good]))["rows"] if r.get("extra_input_index") is not None
                or str(r["selection"]).startswith("extra input")]
        self.assertEqual([r["status"] == "rejected_input" for r in rows], [True] * len(bad) + [False, False])
        self.assertEqual(self.run_it(board(extra=[dict(bad[0], book="FD")]))["rows"][-1]["reject_reason"], "non_DK_book:FD")

    def test_owner_price_scope_reads_both_sides_of_props_and_alternates(self):
        """The owner rule refuses a two-sided quote whole. These rows only showed their own side's price."""
        b = board(props=[prop("A Receiver", 20, -330, under=260)], extra=[alt_total(30.5, -400, 310)])
        b["games"][0].update(o=-112, u=-108)
        rows = self.run_it(b, base(23.0, 26.0))["rows"]
        for r in rows:                                        # everything else about them is playable
            r.update(policy_holds=[], status=None)
        two = [r for r in rows if r["market"] in ("Rec Yds", "Alt Total")]
        self.assertEqual(len(two), 3)
        for r in two:
            r.update(model_p=min(.99, r["market_p"] + .2))
        plays, held = R.experimental_card(two, {}, .25)
        self.assertEqual(plays, [])
        self.assertTrue(all(w.startswith("OWNER_MAX_PRICE") for _, w in held), held)


class OnePositionPerPlayer(unittest.TestCase):
    def test_same_name_in_another_game_is_another_player(self):
        r = lambda gm, sel: dict(game=gm, market="Rec Yds", kind="prop", selection=sel)  # noqa: E731
        self.assertNotEqual(L._signal(r("NYJ@BUF", "J Williams 50+ Rec Yds")), L._signal(r("LV@KC", "J Williams 50+ Rec Yds")))
        for a, b in (("Pickens 50+ Rec Yds", "Pickens 60+ Rec Yds"), ("Marvin Harrison Jr. 50.5+ Rec Yds", "Marvin Harrison Jr. 60+ Rec Yds")):
            self.assertEqual(L._signal(r("NYJ@BUF", a)), L._signal(r("NYJ@BUF", b)))
        self.assertNotEqual(L._signal(r("NYJ@BUF", "Michael Carter 5+ Rec Yds")), L._signal(r("NYJ@BUF", "Michael Carter II 5+ Rec Yds")))

    def test_two_players_who_share_a_name_can_both_be_on_the_ledger_card(self):
        b = board(game("NYJ", "BUF", -2.5, 40.5), game("LV", "KC", -2.5, 40.5),
                  props=[prop("J Williams", 220, -105, t, "8.03.30", under=-105) for t in (("NYJ", "BUF"), ("LV", "KC"))])
        rows = ReadyRows.run_it(b, {**base(20.0, 24.0), **base(20.0, 24.0, "LV@KC")})["rows"]
        self.assertEqual([r["status"] for r in rows if r["kind"] == "prop"], ["on_card"] * 2)

    def test_half_point_prop_lines_of_one_player_share_a_cluster(self):
        r = lambda sel: dict(game="NYJ@BUF", kind="prop", selection=sel)  # noqa: E731
        self.assertEqual(R._cluster(r("A Receiver 50.5+ Rec Yds")), R._cluster(r("A Receiver 60+ Receptions")))


class Disposition(unittest.TestCase):
    """The ledger's own `on_card` is the old v3 rule. A reader must be able to tell a play from a withheld row."""

    def result(self):
        b = board(game("NYJ", "BUF", -2.5, 40.5), game("LV", "KC", -2.5, 46.5), extra=[alt_total(38.5, -160, 135)])
        b["games"][0].update(sp_h=102, sp_a=-122, h1_h=104, h1_a=-124, h1_ml_h=-190, h1_ml_a=160, ml_h=-125, ml_a=105, o=100, u=-120)
        return ReadyRows.run_it(b, {**base(20.0, 24.5), **base(17.0, 29.0, "LV@KC")})

    def test_every_priced_row_says_why_it_is_off_the_experimental_card(self):
        res = self.result()
        priced = [r for r in res["rows"] if r.get("model_p") is not None]
        plays = {(r["game"], r["market"], r["selection"]): r["experimental_rank"] for r in res["experimental_card"]}
        held = {(r["game"], r["market"], r["selection"]): w for r, w in res["experimental_withheld"]}
        self.assertTrue(plays and held)
        for r in priced:
            k = (r["game"], r["market"], r["selection"])
            self.assertEqual(r.get("experimental_rank"), plays.get(k), k)
            why = r["experimental_withheld_reason"]
            if k in plays:
                self.assertIsNone(why)
            elif k in held:
                self.assertEqual(why, held[k])
            elif r["policy_holds"]:
                self.assertTrue(why.startswith("POLICY_HOLD"), why)
            else:
                self.assertIn(why, ("CONTRADICTS_PROJECTION", "NO_POSITIVE_BLENDED_EV"))

    def test_a_ledger_on_card_row_past_the_price_limit_is_marked(self):
        row = dict(game="NYJ@BUF", kind="game", market="Moneyline", selection="NYJ ML", odds=230, model_p=.40, market_p=.32, p_push=0,
                   status="on_card", policy_holds=[], qualifies=True)
        plays, held = R.experimental_card([row], {}, .25)
        self.assertEqual((plays, row["status"]), ([], "on_card"))
        self.assertTrue(row["experimental_withheld_reason"].startswith("OWNER_ML_BAND"))
        self.assertEqual((held[0][0]["status"], held[0][0]["ledger_status"]), ("withheld", "on_card"))

    def test_a_withheld_row_in_the_card_file_does_not_read_on_card(self):
        res = self.result()
        with tempfile.TemporaryDirectory() as d:
            R.write_outputs(Path(d, "out"), dict(res, asof_utc="2026-01-01T00:00:00Z"), {})
            doc = json.loads(Path(d, "out", "experimental_card.json").read_text())
        self.assertTrue(doc["withheld"])
        for w in doc["withheld"]:
            self.assertEqual(w["row"]["status"], "withheld")
            self.assertIn(w["row"]["ledger_status"], ("on_card", "deduped_same_signal", "nonpositive_blended_ev", "below_2pct",
                                                      "negative_ev", "held_outlier_ev_gt_25pct"))


def espn_event(eid, away, home, date="2026-12-20T18:00Z", status="STATUS_FINAL"):
    side = lambda t, w: {"homeAway": w, "team": {"abbreviation": t[0]}, "score": t[1], "linescores": [{"value": q} for q in t[2]]}  # noqa: E731
    return {"id": eid, "date": date, "status": {"type": {"name": status}}, "competitions": [{"competitors": [side(away, "away"), side(home, "home")]}]}


def receiving(*rows):
    """rows: (team id, athlete id, name, receptions, yards)."""
    return {"header": {"id": "1"}, "boxscore": {"players": [
        {"team": {"id": t}, "statistics": [{"name": "receiving", "labels": ["REC", "YDS"],
                                            "athletes": [{"athlete": {"id": i, "displayName": n}, "stats": [str(r), str(y)]}]}]}
        for t, i, n, r, y in rows]}}


class Grader(unittest.TestCase):
    FINAL = espn_event("1", ("NYJ", "20", [3, 7, 7, 3]), ("BUF", "17", [7, 7, 0, 3]))

    @staticmethod
    def row(market, sel, kind="game"):
        return dict(game="NYJ@BUF", market=market, selection=sel, odds=-110, kind=kind)

    def test_two_men_with_one_name_are_ambiguous_in_either_order(self):
        fin = GR.finals({"events": [self.FINAL]})
        men = [("1", "11", "Mike Williams", 5, 90), ("2", "22", "Mike Williams", 1, 9)]
        for order in (men, men[::-1]):
            got = GR.settle(self.row("Rec Yds", "Mike Williams 50+ Rec Yds", "prop"), fin, {"1": GR.box_stats(receiving(*order))})
            self.assertEqual(got, ("NO_RESULT", "PLAYER_AMBIGUOUS"))
        got = GR.settle(self.row("Rec Yds", "Mike Williams 50+ Rec Yds", "prop"), fin, {"1": GR.box_stats(receiving(men[0]))})
        self.assertEqual(got, ("WIN", ""))

    def test_a_scheduled_game_without_a_score_does_not_stop_the_grade(self):
        for blank in (None, ""):
            later = espn_event("2", ("LV", blank, []), ("KC", blank, []), status="STATUS_SCHEDULED")
            fin = GR.finals({"events": [later, self.FINAL]})
            self.assertEqual(GR.settle(self.row("Moneyline", "NYJ ML"), fin), ("WIN", ""))
            self.assertEqual(GR.settle(dict(self.row("Moneyline", "LV ML"), game="LV@KC"), fin)[1], "NOT_FINAL:STATUS_SCHEDULED")
        broken = espn_event("3", ("NYJ", None, []), ("BUF", "3", []))      # final by name, no score
        self.assertEqual(GR.settle(self.row("Moneyline", "NYJ ML"), GR.finals({"events": [broken]})), ("NO_RESULT", "FINAL_SCORE_MISSING"))

    def test_first_half_needs_quarters_that_add_up_to_the_final(self):
        """A feed that dropped the first quarter still has two periods; the wrong two."""
        ok = GR.finals({"events": [self.FINAL]})
        self.assertEqual(GR.settle(self.row("1H Total", "1H Over 23.5"), ok), ("WIN", ""))
        for away in ([7, 7, 3], [7, 3], [3, 7, 7, 10]):
            fin = GR.finals({"events": [espn_event("1", ("NYJ", "20", away), ("BUF", "17", [7, 7, 0, 3]))]})
            self.assertEqual(GR.settle(self.row("1H Total", "1H Over 23.5"), fin), ("NO_RESULT", "NO_1H_SCORES"))
            self.assertEqual(GR.settle(self.row("Total", "Over 36.5"), fin), ("WIN", ""))

    def grade(self, events, asof="2026-12-20T15:00:00Z", sel="NYJ ML"):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "experimental_card.json").write_text(json.dumps({"plays": [self.row("Moneyline", sel)], "withheld": []}))
            Path(d, "ledger.jsonl").write_text("")
            Path(d, "manifest.json").write_text(json.dumps({"asof_utc": asof}))
            return GR.grade_dir(d, {"events": events})["experimental_plays"][0]

    def test_only_the_game_this_run_was_for_can_settle_it(self):
        """The same two teams at the same place in another week (a playoff rematch, or last season's file)."""
        other = lambda date: espn_event("9", ("NYJ", "3", [3, 0, 0, 0]), ("BUF", "30", [7, 7, 7, 9]), date=date)  # noqa: E731
        self.assertEqual(self.grade([self.FINAL])["result"], "WIN")
        for date in ("2026-10-04T17:00Z", "2027-01-10T18:00Z", "2025-12-20T18:00Z", None):
            self.assertEqual(self.grade([other(date)])["reason"], "GAME_NOT_FOUND", date)
            self.assertEqual(self.grade([other(date), self.FINAL])["result"], "WIN", date)      # not a duplicate either
        # an evening game is already tomorrow in UTC, and Thursday's run also covers Monday night
        night = espn_event("1", ("NYJ", "20", [3, 7, 7, 3]), ("BUF", "17", [7, 7, 0, 3]), date="2026-12-21T01:20Z")
        self.assertEqual(self.grade([night], "2026-12-21T00:30:00Z")["result"], "WIN")
        self.assertEqual(self.grade([night], "2026-12-17T15:00:00Z")["result"], "WIN")

    def test_half_point_prop_lines_settle(self):
        fin = GR.finals({"events": [self.FINAL]})
        box = {"1": GR.box_stats(receiving(("1", "11", "A Receiver", 5, 50)))}
        got = [GR.settle(self.row("Rec Yds", f"A Receiver {k}+ Rec Yds", "prop"), fin, box)[0] for k in ("49.5", "50", "50.5")]
        self.assertEqual(got, ["WIN", "WIN", "LOSS"])

if __name__ == "__main__":
    unittest.main()
