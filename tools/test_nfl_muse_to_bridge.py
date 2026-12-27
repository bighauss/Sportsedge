import csv
import io
import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import nfl_muse_to_bridge as C  # noqa: E402
import run_it_bridge as B  # noqa: E402
import run_it_bridge_main as M  # noqa: E402


def cap(market, line="", o="-110", u="-110", team="", player="", game="TB @ BAL"):
    return {"player": player, "team": team, "game": game, "market": market, "line": line,
            "over_price": o, "under_price": u}


ROWS = [cap("Spread", "-2.5", "-108", "-111"), cap("Alt Spread", "+3.5", "+180", "-230"),
        cap("Total", "43.5"), cap("Moneyline", "", "-135", "+115"),
        cap("Team Total", "22.5", team="BAL"), cap("Alt Team Total", "17.5", "+200", "-260", team="TB"),
        cap("Anytime TD", "0.5", "+500", "-900", team="TB", player="Chris Godwin"),
        cap("Receiving Yards", "60.5", team="TB", player="Mike Evans"),
        cap("Longest Reception", "20.5", team="TB", player="Mike Evans"),
        cap("Receptions", "3.5", team="", player="Nobody")]
INACT = [{"game": "TB @ BAL", "team": "Tampa Bay Buccaneers", "player": "Chris Godwin Jr."}]


class Convert(unittest.TestCase):
    def test_every_row_mapped_or_skipped_with_reason(self):
        g, p, ina, skipped = C.convert(ROWS, INACT)
        self.assertEqual(len(g) + len(p) + sum(skipped.values()), len(ROWS))
        self.assertEqual(skipped, {"UNSUPPORTED_MARKET:Longest Reception": 1, "PROP_IDENTITY": 1})
        self.assertIn(["BAL", "TB", "spread", "FG", "home", "-2.5", "-108", "-111", "", "Spread"], g)
        self.assertIn(["BAL", "TB", "spread", "FG", "home", "3.5", "+180", "-230", "", "Alt Spread"], g)
        self.assertIn(["BAL", "TB", "team_total", "FG", "away", "17.5", "+200", "-260", "", "Alt Team Total"], g)
        self.assertEqual(ina, ["Chris Godwin Jr.|TB"])

    def test_capture_team_spellings_resolve_to_codes(self):
        """The archived captures spell teams 'BUF Bills', 'LA Rams', 'NY Jets', 'Kansas City Chiefs', 'LAR'."""
        for text, want in {"BUF Bills": "BUF", "SF 49ers": "SF", "LA Rams": "LA", "LA Chargers": "LAC", "NY Jets": "NYJ",
                           "NY Giants": "NYG", "Kansas City Chiefs": "KC", "LAR": "LA", "was commanders": "WAS",
                           "Washington Commanders": "WAS", "KC": "KC"}.items():
            self.assertEqual(C.code(text), want, text)
        g, p, _, skipped = C.convert([cap("Spread", "-10.5", game="NE Patriots @ KC Chiefs"),
                                      cap("Team Total", "17.5", team="NE", game="NE Patriots @ KC Chiefs"),
                                      cap("Rushing Yards", "60.5", team="LAR", player="A B", game="LA Rams @ SF 49ers")], [])
        self.assertEqual((skipped, [r[:2] for r in g], p[0][:2]), ({}, [["KC", "NE"], ["KC", "NE"]], ["A B", "LA"]))

    def test_unknown_team_is_skipped_by_name_not_passed_through(self):
        g, p, _, skipped = C.convert([cap("Total", "43.5", game="Foo Bars @ KC Chiefs"), cap("Total", "43.5", game="NY @ KC")], [])
        self.assertEqual((g, p, skipped), ([], [], {"TEAM_UNKNOWN": 2}))

    def test_captured_1h_moneyline_label_is_the_1h_ml_market(self):
        g, _, _, skipped = C.convert([cap("1H Moneyline", "", "-120", "+105")], [])
        self.assertEqual((g, skipped), ([["BAL", "TB", "moneyline", "1H", "home", "", "-120", "+105", "", "1H ML"]], {}))

    def test_moneyline_that_contradicts_the_spread_holds_both(self):
        rows = [cap("Spread", "+8.5", "-110", "-110"), cap("Moneyline", "", "-400", "+320"), cap("Total", "44.5")]
        g, _, _, skipped = C.convert(rows, [])
        self.assertEqual(([r[2] for r in g], skipped), (["total"], {"SPREAD_MONEYLINE_CONFLICT": 2}))
        g, _, _, skipped = C.convert([cap("Spread", "+1.5"), cap("Moneyline", "", "-112", "-108")], [])   # near pick'em is legal
        self.assertEqual((len(g), skipped), (2, {}))

    def test_ladder_with_reversed_sides_is_held(self):
        up = [cap("Alt Total", str(35.5 + i), str(-110 - 10 * i), str(100 + 8 * i)) for i in range(5)]
        ok = [cap("Alt Total", str(35.5 + i), str(-150 + 10 * i), "+100", game="KC @ LAC") for i in range(5)]
        sp = [cap("Alt Spread", str(-6.5 + i), str(150 - 10 * i), "-170") for i in range(4)] + [cap("Spread", "-2.5")]
        g, _, _, skipped = C.convert(up + ok + sp, [])
        self.assertEqual(skipped, {"LADDER_SIDES_REVERSED": 5})
        self.assertEqual(len(g), 10)

    def test_dst_anytime_routes_to_d2_and_retains_quote_through_bridge(self):
        rows = [cap("Anytime TD", "0.5", "+550", "", team="BAL", player="BAL D/ST"),
                cap("Anytime TD", "1", "+700", "", team="TB", player="Tampa Bay Buccaneers D/ST"),
                cap("Anytime TD", "0.5", "+250", "", team="TB", player="Mike Evans")]
        games, props, inactive, skipped = C.convert(rows, [])
        self.assertEqual((len(games), len(props), skipped), (2, 1, {}))
        reqs = C.requests(games, props, inactive, request_id="nfl-dst-test",
                          captured_utc="2026-12-13T16:24:00Z", week=14, hold_teams="")
        now = datetime(2026, 12, 13, 16, 30, tzinfo=timezone.utc)
        text, excluded, counts = B.normalize_nfl(reqs[0]["games_csv"], reqs[0]["props_csv"],
                                                reqs[0]["captured_utc"], now)
        self.assertEqual((excluded, counts["games_kept"], counts["props_kept"]), ([], 2, 1))
        board = list(csv.DictReader(io.StringIO(json.loads(text)["games_csv"])))
        self.assertEqual([(r["market"], r["side"], r["selection"], r["line"],
                           r["price_a"], r["price_b"]) for r in board],
                         [("defensive_touchdowns", "home", "over", "0.5", "+550", ""),
                          ("defensive_touchdowns", "away", "over", "0.5", "+700", "")])
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research/nfl_drive_sim"))
        import d2_board as D2
        outcomes = [D2.D.blank_outcome() for _ in range(4)]
        outcomes[0]["opp_tds"] = [1, 0]
        outcomes[1]["opp_tds"] = [0, 1]
        outcomes[2]["opp_tds"] = [0, 1]
        priced, rejected = D2.price_board(board, lambda *_: outcomes)
        self.assertEqual(rejected, [])
        self.assertEqual([r["p_a"] for r in priced], [.25, .50])
        self.assertTrue(all(r["ev_b"] is None for r in priced))
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research/nfl_experimental_card"))
        import render as R
        rendered, rejected = R.game_rows({"rows": priced})
        self.assertEqual(rejected, {})
        self.assertEqual([r["price"] for r in rendered], ["+550", "+700"])
        self.assertIn("defensive_touchdowns home over 0.5", rendered[0]["what"])
        self.assertIn("defensive_touchdowns away over 0.5", rendered[1]["what"])

    def test_dst_mismatched_identity_or_non_anytime_quote_fails_closed(self):
        rows = [cap("Anytime TD", "0.5", "+550", "", team="TB", player="BAL D/ST"),
                cap("Anytime TD", "0.5", "+550", "", team="KC", player="KC D/ST"),
                cap("Anytime TD", "2", "+550", "", team="BAL", player="BAL D/ST"),
                cap("Anytime TD", "0.5", "+550", "-700", team="BAL", player="BAL D/ST")]
        g, p, _, skipped = C.convert(rows, [])
        self.assertEqual((g, p), ([], []))
        self.assertEqual(skipped, {"DST_IDENTITY": 2, "DST_QUOTE": 2})

    def test_original_dk_market_survives_converter_price_render_and_grade(self):
        rows = [cap("Spread", "-2.5"), cap("Alt Spread", "+3.5"),
                cap("Alt Total", "43.5"), cap("Alt Team Total", "17.5", team="TB"),
                cap("Anytime TD", "0.5", "+500", "", team="BAL", player="BAL D/ST")]
        g, p, ina, skipped = C.convert(rows, [])
        self.assertEqual(skipped, {})
        raw = C.requests(g, p, ina, request_id="nfl-label-test",
                         captured_utc="2026-12-13T16:24:00Z", week=14, hold_teams="")[0]
        board = list(csv.DictReader(io.StringIO(raw["games_csv"])))
        self.assertEqual([r.get("original_market") for r in board], [r["market"] for r in rows])
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research/nfl_drive_sim"))
        import d2_board as D2
        outcome = D2.D.blank_outcome()
        outcome["pts"] = [[7, 7, 7, 7, 0], [7, 0, 0, 0, 0]]
        other = D2.D.blank_outcome()
        other["pts"] = [[7, 0, 0, 0, 0], [14, 14, 7, 7, 0]]
        priced, rejected = D2.price_board(board, lambda *_: [outcome, other])
        self.assertEqual(rejected, [])
        self.assertEqual([r.get("original_market") for r in priced], [r["market"] for r in rows])
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research/nfl_experimental_card"))
        import render as R
        sides, _ = R.game_rows({"rows": priced})
        alt = [r for r in sides if r.get("parlay_only")]
        self.assertEqual(len(alt), 6)
        self.assertEqual({r["original_market"] for r in alt}, {"Alt Spread", "Alt Total", "Alt Team Total"})
        md = R.render([], {"rows": priced})
        self.assertIn("Parlay/SGP only", md)
        self.assertNotIn("Alt Spread", md.split("### Parlay/SGP only")[0])
        self.assertTrue(any("Alt Spread" in r["what"] and "-3.5 away" in r["what"] for r in alt))
        self.assertTrue(any("Spread +2.5 away" in r["what"] for r in sides if not r["parlay_only"]))
        from models.nfl import runit_grade as G
        grade_rows = G.d2_rows({"rows": priced})
        self.assertEqual([r["market"] for r in grade_rows], ["Spread"]*2 + ["Alt Spread"]*2 +
                         ["Alt Total"]*2 + ["Alt Team Total"]*2 + ["Anytime TD"])
        self.assertEqual([r["selection"] for r in grade_rows[2:4]], ["BAL 3.5", "TB -3.5"])
        self.assertEqual(grade_rows[-1]["selection"], "BAL D/ST Anytime TD")

    def test_existing_u1_td_and_combo_market_capture_to_pricing(self):
        labels = {"Rushing TDs": "rush_tds", "Rushing Touchdowns": "rush_tds",
                  "Receiving TDs": "rec_tds", "Receiving Touchdowns": "rec_tds",
                  "Pass + Rush Yards": "pass_rush_yds", "Passing + Rushing Yards": "pass_rush_yds"}
        rows = [cap(label, "20.5" if "Yards" in label else "0.5", "-105", "+105",
                    team="BAL", player=f"Example Player {i}") for i, label in enumerate(labels)]
        g, p, ina, skipped = C.convert([cap("Total", "44.5"), *rows], [])
        self.assertEqual(skipped, {})
        req = C.requests(g, p, ina, request_id="nfl-u1-expanded", captured_utc="2026-12-13T16:24:00Z",
                         week=14, hold_teams="")[0]
        text, excluded, counts = B.normalize_nfl(req["games_csv"], req["props_csv"], req["captured_utc"],
                                                datetime(2026, 12, 13, 16, 30, tzinfo=timezone.utc))
        self.assertEqual((excluded, counts["props_kept"]), ([], len(labels)))
        board = list(csv.DictReader(io.StringIO(json.loads(text)["props_csv"])))
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research/nfl_usage_props"))
        import cli as U1
        class Projection:
            meta = {str(i): {"name": f"Example Player {i}", "team": "BAL"} for i in range(len(labels))}
            def project(self, pid, team):
                return {"rtd": .4, "ctd": .25, "pyd": 120., "ryd": 30., "att": 30.}, {}
        priced = U1.price_rows(Projection(), board, U1.U.DEFAULT)
        self.assertEqual([r["status"] for r in priced], ["PROJECTED"] * len(labels))
        self.assertEqual({r["original_market"]: r["u1_market"] for r in priced}, labels)
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research/nfl_experimental_card"))
        import render as R
        sides, rejected = R.prop_rows(priced)
        self.assertEqual(rejected, {})
        self.assertEqual(len(sides), 2 * len(labels))
        self.assertEqual({r["price"] for r in sides}, {"-105", "+105"})

    def test_new_receiving_and_passing_combo_aliases_respect_teammate_hold(self):
        rows = [cap("Total", "44.5"), cap("Receptions", "2.5", team="BAL", player="Inactive Player"),
                cap("Receiving TDs", "0.5", team="BAL", player="Example Receiver"),
                cap("Passing + Rushing Yards", "20.5", team="BAL", player="Example QB"),
                cap("Receiving TDs", "0.5", team="TB", player="Unrelated Player")]
        g, p, ina, skipped = C.convert(rows, [{"player": "Inactive Player", "team": "BAL"}])
        self.assertEqual(skipped, {})
        req = C.requests(g, p, ina, request_id="nfl-new-prop-hold", captured_utc="2026-12-13T16:24:00Z",
                         week=14, hold_teams="")[0]
        text, excluded, counts = B.normalize_nfl(req["games_csv"], req["props_csv"], req["captured_utc"],
                                                datetime(2026, 12, 13, 16, 30, tzinfo=timezone.utc), ina)
        self.assertEqual(counts["props_kept"], 1)
        self.assertEqual([r["reason"] for r in excluded], ["PROP_PLAYER_INACTIVE", *["PROP_TEAMMATE_OF_INACTIVE_HELD"]*2])
        self.assertEqual(list(csv.DictReader(io.StringIO(json.loads(text)["props_csv"])))[0]["team"], "TB")

    def test_two_plus_touchdowns_one_sided_threshold_and_label(self):
        rows = [cap("Total", "44.5"), *[cap(label, line, "+500", "", team="BAL", player=f"Example {i}")
                 for i, (label, line) in enumerate((("2+ TDs", ""), ("2+ Touchdowns", "2"), ("2+ TDs", "1.5")))],
                cap("2+ TDs", "3", "+500", "", team="BAL", player="Wrong Threshold"),
                cap("2+ TDs", "2", "+500", "-700", team="BAL", player="Wrong Quote"),
                cap("2+ TDs", "2", "+500", "", team="BAL", player="BAL D/ST")]
        g, p, ina, skipped = C.convert(rows, [])
        self.assertEqual((len(p), skipped), (3, {"TD2_QUOTE": 2, "TD2_IDENTITY": 1}))
        req = C.requests(g, p, ina, request_id="nfl-td2", captured_utc="2026-12-13T16:24:00Z", week=14, hold_teams="")[0]
        text, exc, counts = B.normalize_nfl(req["games_csv"], req["props_csv"], req["captured_utc"],
                                            datetime(2026, 12, 13, 16, 30, tzinfo=timezone.utc))
        self.assertEqual((exc, counts["props_kept"]), ([], 3))
        board = list(csv.DictReader(io.StringIO(json.loads(text)["props_csv"])))
        self.assertEqual([r["line"] for r in board], ["2"] * 3)
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research/nfl_usage_props"))
        import cli as U1
        class Projection:
            meta = {str(i): {"name": f"Example {i}", "team": "BAL"} for i in range(3)}
            def project(self, pid, team):
                return {"rtd": .5, "ctd": .5}, {}
        priced = U1.price_rows(Projection(), board, U1.U.DEFAULT)
        expect, _ = U1.U.prob_over("td_2plus", {"rtd": .5, "ctd": .5}, 1.5, U1.U.DEFAULT)
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research/nfl_experimental_card"))
        import render as R
        sides, rejected = R.prop_rows(priced)
        self.assertEqual(rejected, {})
        self.assertEqual(len(sides), 3)
        for s, r in zip(sides, priced):
            self.assertAlmostEqual(s["p"], expect, places=4)
            self.assertEqual(s["what"], f"{r['player']} {r['original_market']} (1-sided)")
            self.assertEqual(s["price"], "+500")
        # Existing model doesn't cover all scorer events, so don't invent a grade.
        from models.nfl import runit_prop_grade as G
        self.assertEqual(G.grade_two_sided([dict(r, game="TB@BAL") for r in priced], {}, b"", "", {}),
                         ["NO_GRADER:td_2plus"] * 3)
        # An officially inactive teammate continues to hold this usage-dependent family.
        rows = [cap("Total", "44.5"), cap("Receptions", "2.5", team="BAL", player="Inactive Player"), rows[1]]
        g, p, ina, _ = C.convert(rows, [{"player": "Inactive Player", "team": "BAL"}])
        req = C.requests(g, p, ina, request_id="nfl-td2-hold", captured_utc="2026-12-13T16:24:00Z", week=14, hold_teams="")[0]
        _, exc, counts = B.normalize_nfl(req["games_csv"], req["props_csv"], req["captured_utc"],
                                         datetime(2026, 12, 13, 16, 30, tzinfo=timezone.utc), ina)
        self.assertEqual(counts["props_kept"], 0)
        self.assertEqual([r["reason"] for r in exc], ["PROP_PLAYER_INACTIVE", "PROP_TEAMMATE_OF_INACTIVE_HELD"])

    def test_first_half_markets_use_half_scores_not_full_game(self):
        rows = [cap("1H Spread", "-2.5"), cap("1H Total", "13.5"), cap("1H ML", "", "-120", "+105"),
                cap("Total", "13.5")]
        g, p, ina, skipped = C.convert(rows, [])
        self.assertEqual((len(g), p, skipped), (4, [], {}))
        req = C.requests(g, p, ina, request_id="nfl-half", captured_utc="2026-12-13T16:24:00Z",
                         week=14, hold_teams="")[0]
        text, excluded, counts = B.normalize_nfl(req["games_csv"], req.get("props_csv", ""), req["captured_utc"],
                                                datetime(2026, 12, 13, 16, 30, tzinfo=timezone.utc))
        self.assertEqual((excluded, counts["games_kept"]), ([], 4))
        board = list(csv.DictReader(io.StringIO(json.loads(text)["games_csv"])))
        self.assertEqual([(r["market"], r["period"], r["original_market"]) for r in board],
                         [("spread", "1H", "1H Spread"), ("total", "1H", "1H Total"),
                          ("moneyline", "1H", "1H ML"), ("total", "FG", "Total")])
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research/nfl_drive_sim"))
        import d2_board as D2
        outcome = D2.D.blank_outcome()
        outcome["pts"] = [[7, 0, 0, 0, 0], [0, 0, 14, 14, 0]]
        priced, rejected = D2.price_board(board, lambda *_: [outcome])
        self.assertEqual(rejected, [])
        self.assertEqual([r["p_a"] for r in priced], [1., 0., 1., 1.])
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research/nfl_experimental_card"))
        import render as R
        sides, rejected = R.game_rows({"rows": priced})
        self.assertEqual(rejected, {})
        self.assertEqual(len(sides), 8)
        self.assertEqual([r["original_market"] for r in sides], [r["market"] for r in rows for _ in range(2)])
        self.assertIn("1H Spread", sides[0]["what"])
        self.assertIn("+2.5 away", sides[1]["what"])

    def test_unicode_minus_and_short_rows_do_not_cost_the_board(self):
        g, p, _, skipped = C.convert([cap("Spread", "\u22122.5", "\u2212108", "\u2212112"),
                                      dict(cap("Total", "44.5"), under_price=None, over_price=None)], [])
        self.assertEqual(g[0][5:8], ["-2.5", "-108", "-112"])
        self.assertEqual((len(g), skipped), (2, {}))         # the bridge then excludes the unpriced total by row

    def test_inactive_with_an_unknown_team_refuses_instead_of_dropping_him(self):
        """'Tampa' was silently dropped from the inactive list, so his props stayed on the board."""
        with self.assertRaisesRegex(ValueError, "INACTIVE_TEAM_UNKNOWN Chris Godwin"):
            C.convert(ROWS, [{"player": "Chris Godwin", "team": "Tampa"}])
        self.assertEqual(C.convert(ROWS, [{"player": "", "team": ""}])[2], [])

    def test_player_anytime_td_is_the_one_plus_event(self):
        rows = [cap("Anytime TD", ln, "+150", "", team="TB", player=f"P {i}")
                for i, ln in enumerate(("", "0.5", "1", "1+", "2"))]
        _, p, _, skipped = C.convert(rows, [])
        self.assertEqual([r[3] for r in p], ["0.5"] * 4)     # line 1 was priced as "over 1", i.e. two touchdowns
        self.assertEqual(skipped, {"ANYTIME_TD_LINE": 1})

    def test_one_sided_whole_number_prop_is_held(self):
        """A yes-only "5" is DK's 5+ milestone; pricing it as over 5 is a different bet."""
        rows = [cap("Receptions", ln, "+120", u, team="TB", player="Mike Evans")
                for ln, u in (("5", ""), ("5+", ""), ("4.5", ""), ("5", "-140"))]
        _, p, _, skipped = C.convert(rows, [])
        self.assertEqual([(r[3], r[5]) for r in p], [("4.5", ""), ("5", "-140")])
        self.assertEqual(skipped, {"ONE_SIDED_WHOLE_LINE": 2})

    def test_capture_clock_must_not_make_old_rows_look_fresh(self):
        old = dict(cap("Total", "44.5"), observed_utc="2026-12-13T09:00:00Z", capture_time_ct="3:00 AM")
        fresh = dict(cap("Total", "44.5"), observed_utc="2026-12-13T16:22:00Z", capture_time_ct="10:22 AM")
        C.check_clock([fresh, cap("Total", "44.5")], "2026-12-13T16:24:00Z")
        with self.assertRaisesRegex(ValueError, "CAPTURED_UTC_LATER_THAN_OLDEST_ROW"):
            C.check_clock([fresh, old], "2026-12-13T16:24:00Z")
        ct_only = {k: v for k, v in old.items() if k != "observed_utc"}
        with self.assertRaisesRegex(ValueError, "CAPTURED_UTC_LATER_THAN_OLDEST_ROW"):
            C.check_clock([ct_only], "2026-12-13T16:24:00Z")
        with self.assertRaisesRegex(ValueError, "CAPTURED_UTC_LATER_THAN_OLDEST_ROW"):   # 8 PM is last night's board
            C.check_clock([dict(ct_only, capture_time_ct="8:00 PM")], "2026-12-13T16:24:00Z")
        C.check_clock([old, fresh], "2026-12-13T09:00:00Z")  # the oldest row's own clock is the honest one

    def test_request_files_are_private_and_never_overwritten(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "cap.csv"
            with open(src, "w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(ROWS[0])); w.writeheader(); w.writerows(ROWS)
            args = ["--capture", str(src), "--captured-utc", "2026-12-13T16:24:00Z", "--week", "14",
                    "--request-id", "nfl-cli-1", "--out-dir", str(Path(d) / "o")]
            import contextlib
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertFalse(C.main(args))
                part = Path(d) / "o" / "request_part_1.md"
                self.assertEqual(part.stat().st_mode & 0o777, 0o600)       # it holds DK prices
                with self.assertRaises(FileExistsError):
                    C.main(args)

    def test_hold_teams_are_canonical_or_refused(self):
        self.assertEqual(C.hold_list("LAR, Dolphins,no"), "LA,MIA,NO")
        self.assertEqual(C.hold_list(""), "")
        with self.assertRaisesRegex(ValueError, "HOLD_TEAM_UNKNOWN XYZ"):
            C.hold_list("NO,XYZ")

    def test_alt_spread_without_main_line_is_skipped(self):
        g, _, _, skipped = C.convert([cap("Alt Spread", "+3.5")], [])
        self.assertEqual((g, skipped), ([], {"SPREAD_NO_MAIN_LINE": 1}))

    def test_requests_split_and_bridge_accepts_and_excludes_inactive(self):
        g, p, ina, _ = C.convert(ROWS, INACT)
        reqs = C.requests(g, p * 200, ina, request_id="nfl-conv-1", captured_utc="2026-12-13T16:24:00Z",
                          week=14, hold_teams="NO,MIA", limit=4000)
        self.assertGreater(len(reqs), 1)
        parsed = [B.parse_comment(C.comment(r)) for r in reqs]
        full = B.assemble(parsed)
        now = datetime(2026, 12, 13, 16, 30, tzinfo=timezone.utc)
        st, acc = M.prepare([(None, r) for r in parsed], now)
        self.assertEqual(st, "ok")
        self.assertEqual(acc["counts"]["games_kept"], 6)
        self.assertEqual(acc["counts"]["props_kept"], 0)  # 200 Evans rows held as Godwin teammates
        self.assertEqual(sum(e["reason"] == "PROP_PLAYER_INACTIVE" for e in acc["exclusions"]), 200)
        self.assertEqual(sum(e["reason"] == "PROP_TEAMMATE_OF_INACTIVE_HELD" for e in acc["exclusions"]), 200)
        self.assertEqual(full["props_csv"].count("player,team"), 1)


if __name__ == "__main__":
    unittest.main()
