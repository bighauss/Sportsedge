import csv
import io
import itertools
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_it_bridge as B  # noqa: E402
import run_it_bridge_main as M  # noqa: E402

NOW = datetime(2026, 11, 28, 18, 0, tzinfo=timezone.utc)
HDR = ",".join(B.CBB_HEADER)


def row(market="SPREAD", line="4.5", a="-110", b="-110", player="", cap="2026-11-28T17:30:00Z",
        tip="2026-11-28T23:00:00Z", ev="35083406", period="FG"):
    return ",".join(["CBB", "Saint Bonaventure", "Belmont", market, line, a, b, period, player, ev,
                     tip, cap, "screenshot", ""])


def req(**kw):
    r = {"schema": B.SCHEMA, "request_id": "cbb-test-1", "sport": "CBB",
         "capture_source": "screenshot", "captured_utc": "2026-11-28T17:30:00Z",
         "board_csv": "\n".join([HDR, row()])}
    r.update(kw)
    return r


def block(**kw):
    return "RUN IT CBB\n```sportsedge-run-it\n" + json.dumps(req(**kw)) + "\n```"


def cmt(body, login="bighauss", at="2026-11-28T17:45:00Z"):
    return {"user": {"login": login}, "body": body, "created_at": at}


def norm(*rows, cap="2026-11-28T17:45:00Z"):
    return B.normalize_cbb("\n".join([HDR, *rows]), cap, NOW)


def reasons(excl):
    return [e["reason"] for e in excl]


NFL_G = "home,away,market,period,side,line,price_a,price_b"
NFL_P = "player,team,market,line,price_over,price_under"


def nfl_req(**kw):
    r = {"schema": B.SCHEMA, "request_id": "nfl-test-1", "sport": "NFL", "capture_source": "muse",
         "captured_utc": "2026-11-28T17:30:00Z", "week": 14, "hold_teams": "NO,MIA",
         "games_csv": NFL_G + "\nDET,TEN,spread,FG,home,-9.5,-114,-106",
         "props_csv": NFL_P + "\nJared Goff,DET,pass yds,289.5,-110,-110"}
    r.update(kw)
    return r


def nfl_block(**kw):
    return "RUN IT NFL\n```sportsedge-run-it\n" + json.dumps(nfl_req(**kw)) + "\n```"


class Parse(unittest.TestCase):
    def test_plain_comment_ignored(self):
        self.assertIsNone(B.parse_comment("RUN IT CBB please"))

    def test_valid(self):
        self.assertEqual(B.parse_comment(block())["sport"], "CBB")

    def test_malformed_json(self):
        with self.assertRaisesRegex(B.BridgeError, "REQUEST_JSON"):
            B.parse_comment("```sportsedge-run-it\n{not json\n```")

    def test_nan_literal_rejected(self):
        with self.assertRaisesRegex(B.BridgeError, "NONFINITE"):
            B.parse_comment('```sportsedge-run-it\n{"schema": NaN}\n```')

    def test_duplicate_key(self):
        with self.assertRaisesRegex(B.BridgeError, "DUPLICATE_KEY"):
            B.parse_comment('```sportsedge-run-it\n{"schema":"x","schema":"y"}\n```')

    def test_unknown_field(self):
        with self.assertRaisesRegex(B.BridgeError, "UNKNOWN_FIELD"):
            B.parse_comment(block(stake="5u"))

    def test_nfl_accepted_with_games_csv(self):
        r = B.parse_comment(nfl_block())
        self.assertEqual(r["sport"], "NFL")

    def test_nfl_rejects_cbb_payload_and_bad_week(self):
        with self.assertRaisesRegex(B.BridgeError, "UNKNOWN_FIELD"):
            B.parse_comment(nfl_block(board_csv="x"))
        with self.assertRaisesRegex(B.BridgeError, "REQUEST_WEEK"):
            B.parse_comment(nfl_block(week=0))
        with self.assertRaisesRegex(B.BridgeError, "REQUEST_HOLD_TEAMS"):
            B.parse_comment(nfl_block(hold_teams="NO;rm"))

    def test_unclosed_fence_is_malformed_not_ignored(self):
        # Re-review 4.
        with self.assertRaisesRegex(B.BridgeError, "FENCE_UNCLOSED"):
            B.parse_comment('```sportsedge-run-it\n{"schema": "sportsedge-run-it-v1"}')

    def test_unhashable_sport_or_source(self):
        # ChatGPT re-review P1-5: list-valued fields must be a BridgeError, not a TypeError.
        with self.assertRaisesRegex(B.BridgeError, "REQUEST_SPORT"):
            B.parse_comment(block(sport=["CBB"]))
        with self.assertRaisesRegex(B.BridgeError, "CAPTURE_SOURCE"):
            B.parse_comment(block(capture_source={"x": 1}))

    def test_bad_request_id_cannot_inject(self):
        with self.assertRaisesRegex(B.BridgeError, "REQUEST_ID"):
            B.parse_comment(block(request_id="x; rm -rf /"))

    def test_impossible_date(self):
        with self.assertRaisesRegex(B.BridgeError, "CAPTURE_TIME"):
            B.parse_comment(block(captured_utc="2026-02-31T10:00:00Z"))

    def test_non_string_board(self):
        with self.assertRaisesRegex(B.BridgeError, "PAYLOAD_TYPE"):
            B.parse_comment(block(board_csv=["a"]))


class CbbRows(unittest.TestCase):
    def one(self, r):
        _, excl, _ = norm(row(), r)
        return reasons(excl)

    def test_kept(self):
        text, excl, c = norm(row(), row("TOTAL", "137.5"))
        self.assertEqual((c["rows_kept"], excl), (2, []))

    def test_two_sided_requires_opposing_price(self):
        self.assertEqual(self.one(row("TOTAL", "137.5", b="")), ["ROW_MISSING_OPPOSING_PRICE"])

    def test_one_sided_milestone_allowed(self):
        self.assertEqual(self.one(row("PLAYER_POINTS_AT_LEAST", "10", a="-155", b="", player="Ari Fulton")), [])

    def test_bogus_odds(self):
        for bad in ("000", "-000", "+050", "-99", "abc"):
            self.assertEqual(self.one(row("TOTAL", "137.5", a=bad)), ["ROW_MISSING_PRICE"], bad)

    def test_unsupported_market_and_period(self):
        self.assertEqual(self.one(row("SPREAD_LOL")), ["ROW_MARKET_UNSUPPORTED"])
        self.assertEqual(self.one(row("TOTAL", "137.5", period="Q9")), ["ROW_PERIOD_UNSUPPORTED"])

    def test_line_must_be_finite(self):
        for bad in ("", "nan", "inf", "x"):
            self.assertEqual(self.one(row("TOTAL", bad)), ["ROW_LINE_INVALID"], bad)

    def test_ml_has_no_line(self):
        self.assertEqual(self.one(row("ML", "", "+170", "-205")), [])
        self.assertEqual(self.one(row("ML", "1.5", "+170", "-205")), ["ROW_LINE_INVALID"])

    def test_identities(self):
        self.assertEqual(self.one(row("PLAYER_POINTS_AT_LEAST", "10", b="")), ["ROW_PLAYER_IDENTITY"])
        self.assertEqual(self.one(row("TOTAL", "137.5", ev="")), ["ROW_EVENT_IDENTITY"])

    def test_row_newer_than_request_capture(self):
        _, excl, _ = norm(row(), row("TOTAL", "137.5", cap="2026-11-28T17:40:00Z"), cap="2026-11-28T17:30:00Z")
        self.assertEqual(reasons(excl), ["ROW_CAPTURE_IN_FUTURE"])

    def test_timestamps(self):
        self.assertEqual(self.one(row("TOTAL", "137.5", cap="2026-11-28T25:00:00Z")), ["ROW_TIMESTAMP"])
        self.assertEqual(self.one(row("TOTAL", "137.5", cap="2026-11-28T19:00:00Z")), ["ROW_CAPTURE_IN_FUTURE"])
        self.assertEqual(self.one(row("TOTAL", "137.5", cap="2026-11-28T09:00:00Z")), ["ROW_STALE"])
        self.assertEqual(self.one(row("TOTAL", "137.5", tip="2026-11-28T17:00:00Z")), ["ROW_STARTED"])

    def test_stale_and_future_request(self):
        with self.assertRaisesRegex(B.BridgeError, "CAPTURE_STALE"):
            B.normalize_cbb("\n".join([HDR, row()]), "2026-11-28T10:00:00Z", NOW)
        with self.assertRaisesRegex(B.BridgeError, "IN_FUTURE"):
            B.normalize_cbb("\n".join([HDR, row()]), "2026-11-28T19:00:00Z", NOW)

    def test_no_valid_rows(self):
        with self.assertRaisesRegex(B.BridgeError, "NO_VALID_ROWS"):
            norm(row(a=""))


class CbbReconcile(unittest.TestCase):
    def test_scientific_notation_line_refused_not_rewritten(self):
        # Re-review 1: '1.2e-10' must never become a different line.
        self.assertEqual(CbbRows.one(self, row("TOTAL", "1.2e-10")), ["ROW_LINE_INVALID"])
        self.assertEqual(B.canon_line("137.50"), "137.5")
        self.assertEqual(B.canon_line("-0.0"), "0")

    def test_line_bounds_and_half_points(self):
        self.assertEqual(CbbRows.one(self, row("SPREAD", "99.5")), ["ROW_LINE_OUT_OF_RANGE"])
        self.assertEqual(CbbRows.one(self, row("TOTAL", "137.25")), ["ROW_LINE_INVALID"])

    def test_half_lines_do_not_use_full_game_bounds(self):
        # A real half total was refused, and a full-game total on a half row was kept.
        self.assertEqual(CbbRows.one(self, row("TOTAL", "68.5", period="H1")), [])
        self.assertEqual(CbbRows.one(self, row("TOTAL", "68.5", period="FG")), ["ROW_LINE_OUT_OF_RANGE"])
        self.assertEqual(CbbRows.one(self, row("TOTAL", "148.5", period="H2")), ["ROW_LINE_OUT_OF_RANGE"])
        self.assertEqual(CbbRows.one(self, row("TOTAL", "148.5", period="FG")), [])
        self.assertEqual(CbbRows.one(self, row("SPREAD", "25.5", period="H1")), [])
        self.assertEqual(CbbRows.one(self, row("SPREAD", "40.5", period="H2")), ["ROW_LINE_OUT_OF_RANGE"])
        self.assertEqual(CbbRows.one(self, row("TT_HOME", "12.5", period="H1")), [])
        self.assertEqual(CbbRows.one(self, row("TT_AWAY", "9.5", period="H2")), ["ROW_LINE_OUT_OF_RANGE"])
        self.assertEqual(CbbRows.one(self, row("TT_HOME", "12.5", period="FG")), ["ROW_LINE_OUT_OF_RANGE"])

    def test_half_rows_reach_the_runner_under_the_runners_own_label(self):
        # The runner prices period "1H" only; the bridge accepted "H1" only, so no first-half row could be priced.
        for given, want in (("H1", "1H"), ("1H", "1H"), ("H2", "2H"), ("2H", "2H")):
            text, excl, _ = norm(row(), row("TOTAL", "68.5", period=given))
            self.assertEqual(excl, [], given)
            self.assertEqual({r["period"] for r in csv.DictReader(io.StringIO(text))}, {"FG", want}, given)
        text, excl, _ = norm(row("TOTAL", "68.5", period="H1"), row("TOTAL", "68.5", period="1H"))
        self.assertEqual(reasons(excl), ["DUPLICATE"])         # one market, whichever spelling

    def test_documented_side_order_is_the_order_the_runner_prices(self):
        # models/cbb/cbb_run_it.py: price_a = home / over, checked 43/43. The bridge doc said away first.
        doc = (Path(__file__).resolve().parents[1] / "docs/RUN_IT_BRIDGE.md").read_text()
        self.assertIn("SPREAD/ALT_SPREAD/ML `price_a` = home, `price_b` = away", doc)
        self.assertNotIn("`price_a` = away", doc)

    def test_equivalent_price_strings_canonical_output(self):
        # Re-review 1: comparison AND output canonical, so any order gives one receipt.
        rows = [row("TOTAL", "137.5", "-112", "-108"), row("TOTAL", "137.50", "-0112", "-108"), row()]
        shas = {B.capture_sha(norm(*p)[0]) for p in itertools.permutations(rows)}
        self.assertEqual(len(shas), 1)
        text, _, _ = norm(row("ML", "", "170", "-205"))
        self.assertIn('"+170","-205"', text)

    def test_differing_metadata_deterministic(self):
        a = row("TOTAL", "137.5")
        b = a[:-1] + "a note"   # same quote, different note column
        self.assertEqual(B.capture_sha(norm(row(), a, b)[0]), B.capture_sha(norm(row(), b, a)[0]))

    def test_equivalent_line_strings_reconcile(self):
        # ChatGPT re-review P1-4: '137.50' and '137.5' are one market.
        _, excl, c = norm(row(), row("ALT_TOTAL", "137.5"), row("ALT_TOTAL", "137.50", a="-115", b="-105"))
        self.assertEqual((c["rows_kept"], reasons(excl)), (1, ["CONFLICT_SAME_TIMESTAMP"] * 2))
        _, excl, c = norm(row(), row("ALT_TOTAL", "137.5"), row("ALT_TOTAL", "+137.50"))
        self.assertEqual((c["rows_kept"], reasons(excl)), (2, ["DUPLICATE"]))

    def test_event_identity_conflict(self):
        bad = row("TOTAL", "137.5").replace("Belmont", "Lipscomb")
        other = row("TOTAL", "150.5", ev="35083407")
        _, excl, c = norm(row(), row("ML", "", "+170", "-205"), bad, other)
        self.assertEqual((reasons(excl), c["rows_kept"]), (["EVENT_IDENTITY_CONFLICT"] * 3, 1))

    def test_tip_conflict_on_event(self):
        with self.assertRaisesRegex(B.BridgeError, "NO_VALID_ROWS"):
            norm(row(), row("TOTAL", "137.5", tip="2026-11-29T01:00:00Z"))

    def test_main_line_moves_replace_old_line(self):
        text, excl, c = norm(row("SPREAD", "4.5", cap="2026-11-28T17:00:00Z"),
                             row("SPREAD", "5.5", a="-105", b="-115", cap="2026-11-28T17:40:00Z"))
        self.assertEqual(c["rows_kept"], 1)
        self.assertIn('"5.5"', text)
        self.assertEqual(reasons(excl), ["SUPERSEDED_BY_NEWER_CAPTURE"])

    def test_two_main_lines_same_time_conflict(self):
        with self.assertRaisesRegex(B.BridgeError, "NO_VALID_ROWS"):
            norm(row("SPREAD", "4.5"), row("SPREAD", "5.5", a="-105", b="-115"))

    def test_alt_ladder_keeps_every_line(self):
        _, _, c = norm(row("ALT_SPREAD", "3.5", "-102", "-134"), row("ALT_SPREAD", "5.5", "-135", "-101"))
        self.assertEqual(c["rows_kept"], 2)

    def test_milestone_enum_matches_runner(self):
        self.assertEqual(CbbRows.one(self, row("PLAYER_STEALS_AT_LEAST", "2", b="", player="X")),
                         ["ROW_MARKET_UNSUPPORTED"])

    def test_duplicate(self):
        _, excl, c = norm(row(), row())
        self.assertEqual((c["rows_kept"], reasons(excl)), (1, ["DUPLICATE"]))

    def test_newer_wins(self):
        text, excl, _ = norm(row(a="-110", cap="2026-11-28T17:00:00Z"),
                             row(a="-120", b="+100", cap="2026-11-28T17:40:00Z"))
        self.assertIn('"-120","+100"', text)
        self.assertEqual(reasons(excl), ["SUPERSEDED_BY_NEWER_CAPTURE"])

    def test_newer_quote_recovers_older_conflict(self):
        # ChatGPT finding 3: an older same-time conflict must not block a strictly newer quote.
        rows = [row(a="-110", cap="2026-11-28T17:00:00Z"), row(a="-115", b="-105", cap="2026-11-28T17:00:00Z"),
                row(a="-120", b="+100", cap="2026-11-28T17:40:00Z")]
        for perm in itertools.permutations(rows):
            text, _, c = norm(*perm)
            self.assertEqual(c["rows_kept"], 1)
            self.assertIn('"-120","+100"', text)

    def test_newest_conflict_drops_group(self):
        _, excl, c = norm(row(), row(a="-120", b="+100"), row("TOTAL", "137.5"))
        self.assertEqual(c["rows_kept"], 1)
        self.assertEqual(set(reasons(excl)), {"CONFLICT_SAME_TIMESTAMP"})

    def test_permutation_invariant_receipt(self):
        rows = [row(), row("TOTAL", "137.5"), row("TOTAL", "137.5"), row("ML", "", "+170", "-205"),
                row(a="-120", b="+100", cap="2026-11-28T17:20:00Z")]
        shas = {B.capture_sha(norm(*p)[0]) for p in itertools.permutations(rows)}
        self.assertEqual(len(shas), 1)


def cfb_game(**kw):
    g = {"kickoff_utc": "2026-11-28T23:00:00Z", "awayTeam": "BYU", "homeTeam": "Kansas",
         "spread": 4.5, "spreadHomeOdds": -108, "spreadAwayOdds": -112,
         "overUnder": 46.5, "overOdds": -115, "underOdds": -105}
    g.update(kw)
    return {k: v for k, v in g.items() if v is not None}


def cfb(*games, props=None):
    d = {"lines": list(games)}
    if props is not None:
        d["props"] = props
    return B.normalize_cfb(d, "2026-11-28T17:30:00Z", NOW)


class Cfb(unittest.TestCase):
    def test_complete_game(self):
        text, excl, c = cfb(cfb_game())
        self.assertEqual((c["rows_kept"], excl), (1, []))

    def test_spread_without_prices_rejected(self):
        # ChatGPT finding 2: the old test accepted spread-only with no prices.
        with self.assertRaisesRegex(B.BridgeError, "NO_VALID_ROWS"):
            cfb(cfb_game(spreadHomeOdds=None, spreadAwayOdds=None, overUnder=None, overOdds=None, underOdds=None))

    def test_incomplete_market_removed_not_game(self):
        text, excl, _ = cfb(cfb_game(underOdds=None))
        doc = json.loads(text)
        self.assertNotIn("overUnder", doc["lines"][0])
        self.assertIn("spread", doc["lines"][0])
        self.assertEqual(excl[0]["market"], "TOTAL")

    def test_bad_odds_and_nan(self):
        _, excl, _ = cfb(cfb_game(overOdds=50))
        self.assertEqual(excl[0]["reason"], "MARKET_INCOMPLETE_OR_INVALID")
        _, excl, _ = cfb(cfb_game(spread=float("inf")))
        self.assertEqual(excl[0]["market"], "SPREAD")

    def test_conflicting_matchup_drops_all_copies(self):
        with self.assertRaisesRegex(B.BridgeError, "NO_VALID_ROWS"):
            cfb(cfb_game(), cfb_game(spread=3.5))

    def test_identical_matchup_is_duplicate(self):
        _, excl, c = cfb(cfb_game(), cfb_game())
        self.assertEqual((c["rows_kept"], reasons(excl)), (1, ["DUPLICATE"]))

    def test_undated_ct_kickoff_cannot_bypass(self):
        # ChatGPT re-review P0-1: "11:00 AM" CT is 17:00Z, already started at NOW=18:00Z.
        _, excl, _ = cfb(cfb_game(), cfb_game(awayTeam="Iowa", homeTeam="Illinois",
                                              kickoff_utc=None, kickoff_ct="11:00 AM"))
        self.assertEqual(reasons(excl), ["ROW_KICKOFF_UTC_REQUIRED"])

    def test_started_and_ct_mismatch(self):
        _, excl, _ = cfb(cfb_game(), cfb_game(awayTeam="Iowa", homeTeam="Illinois", kickoff_utc="2026-11-28T17:00:00Z"))
        self.assertEqual(reasons(excl), ["ROW_STARTED"])
        _, excl, _ = cfb(cfb_game(), cfb_game(awayTeam="Iowa", homeTeam="Illinois", kickoff_ct="11:00 AM"))
        self.assertEqual(reasons(excl), ["ROW_KICKOFF_CT_MISMATCH"])
        text, _, _ = cfb(cfb_game(kickoff_ct="5:00 PM"))
        self.assertEqual(json.loads(text)["lines"][0]["kickoff_ct"], "5:00 PM")

    def test_props_validated(self):
        # ChatGPT re-review P0-2: props must not pass through untouched.
        ok = {"away": "BYU", "home": "Kansas", "player": "LJ Martin", "market": "rush_yds",
              "line": 69.5, "overOdds": 116, "teamAbbr": "BYU", "truncated": False}
        bad = [dict(ok, away="Iowa", home="Illinois"), dict(ok, player=""), dict(ok, market="tackles"),
               dict(ok, line=float("nan")), dict(ok, line="69.5"), dict(ok, overOdds=50), dict(ok, overOdds="116"),
               dict(ok, stake=1)]
        text, excl, c = cfb(cfb_game(), props=[ok] + bad)
        self.assertEqual((c["props_in"], c["props_kept"]), (9, 1))
        self.assertEqual(sorted(reasons(excl)), sorted(["PROP_GAME_NOT_ACCEPTED", "PROP_PLAYER_IDENTITY",
                         "PROP_MARKET_UNSUPPORTED", "PROP_LINE_INVALID", "PROP_LINE_INVALID",
                         "PROP_MISSING_PRICE", "PROP_MISSING_PRICE", "PROP_SHAPE"]))

    def test_props_of_excluded_game_dropped(self):
        prop = {"away": "Iowa", "home": "Illinois", "player": "X Y", "market": "rec_yds", "line": 39.5, "overOdds": 110}
        _, excl, c = cfb(cfb_game(), cfb_game(awayTeam="Iowa", homeTeam="Illinois", kickoff_utc="2026-11-28T17:00:00Z"),
                         props=[prop])
        self.assertEqual(c["props_kept"], 0)
        self.assertIn("PROP_GAME_NOT_ACCEPTED", reasons(excl))

    def test_bad_prop_types_isolated_not_request_wide(self):
        # Re-review 2 (7244327497): a list/dict market must exclude that prop, not BLOCK the request.
        ok = {"away": "BYU", "home": "Kansas", "player": "LJ Martin", "market": "rush_yds", "line": 69.5,
              "overOdds": 116, "teamAbbr": "BYU"}
        text, excl, c = cfb(cfb_game(), props=[ok, dict(ok, market=["rush_yds"]), dict(ok, market={"a": 1}),
                                               dict(ok, teamAbbr=None), dict(ok, teamAbbr=["BYU"])])
        self.assertEqual(c["props_kept"], 1)
        self.assertEqual(sorted(reasons(excl)), ["PROP_MARKET_UNSUPPORTED"] * 2 + ["PROP_TEAM_IDENTITY"] * 2)

    def test_same_name_players_on_both_teams_stay_separate(self):
        a = {"away": "BYU", "home": "Kansas", "player": "J Smith", "market": "rec_yds", "line": 39.5,
             "overOdds": 110, "teamAbbr": "BYU"}
        _, excl, c = cfb(cfb_game(), props=[a, dict(a, teamAbbr="KU", overOdds=-115)])
        self.assertEqual((c["props_kept"], excl), (2, []))

    def test_conflicting_props_drop_both(self):
        p1 = {"away": "BYU", "home": "Kansas", "player": "LJ Martin", "market": "rush_yds", "line": 69.5,
              "overOdds": 116, "teamAbbr": "BYU"}
        _, excl, c = cfb(cfb_game(), props=[p1, dict(p1, overOdds=-110), dict(p1)])
        self.assertEqual(c["props_kept"], 0)
        self.assertIn("PROP_CONFLICT", reasons(excl))

    def test_same_team_both_sides(self):
        _, excl, _ = cfb(cfb_game(), cfb_game(awayTeam="Iowa", homeTeam="Iowa"))
        self.assertEqual(reasons(excl), ["ROW_TEAM_IDENTITY"])

    def test_season(self):
        self.assertEqual(B.season_for("CFB", "2027-01-05T17:00:00Z"), 2026)
        self.assertEqual(B.season_for("CBB", "2026-11-28T17:00:00Z"), 2027)


class Nfl(unittest.TestCase):
    def test_kept_rows_and_one_sided_prop(self):
        g = NFL_G + "\nDET,TEN,spread,FG,home,-9.5,-114,-106\nDET,TEN,total,FG,home,53.5,-110,-110"
        p = NFL_P + "\nJared Goff,DET,pass yds,289.5,-110,-110\nJared Goff,DET,anytime td,0.5,+950,"
        text, excl, counts = B.normalize_nfl(g, p, "2026-11-28T17:30:00Z", NOW)
        out = json.loads(text)
        self.assertEqual((counts["games_kept"], counts["props_kept"]), (2, 2))
        self.assertEqual(excl, [])
        self.assertTrue(out["games_csv"].startswith(NFL_G))

    def test_bad_rows_excluded_with_reason(self):
        g = NFL_G + "\nDET,TEN,spread,FG,home,-9.5,-114,\nDET,TEN,total,FG,home,abc,-110,-110\nDET,TEN,spread,FG,home,-9.5,-50,-110"
        p = NFL_P + "\nJared Goff,DET,pass yds,289.5,,-110\n,DET,pass yds,1.5,-110,-110"
        text, excl, counts = B.normalize_nfl(g, p, "2026-11-28T17:30:00Z", NOW)
        self.assertEqual((counts["games_kept"], counts["props_kept"]), (0, 0))
        self.assertEqual(sorted(reasons(excl)), sorted(["GAME_PRICE", "GAME_LINE", "GAME_PRICE",
                                                         "PROP_PRICE", "PROP_IDENTITY"]))

    def test_header_must_match(self):
        with self.assertRaisesRegex(B.BridgeError, "NFL_GAMES_HEADER"):
            B.normalize_nfl("home,away\nA,B", "", "2026-11-28T17:30:00Z", NOW)

    def test_nfl_csv_rejects_duplicate_or_blank_extension_headers(self):
        for games, props, code in (
            (NFL_G + ", price_a ", "", "NFL_GAMES_HEADER"),
            (NFL_G + ",", "", "NFL_GAMES_HEADER"),
            (NFL_G, NFL_P + ", team ", "NFL_PROPS_HEADER"),
        ):
            with self.subTest(code=code), self.assertRaisesRegex(B.BridgeError, code):
                B.normalize_nfl(games, props, "2026-11-28T17:30:00Z", NOW)

    def test_nfl_csv_keeps_valid_neighbor_and_named_extensions(self):
        games = (NFL_G + ",selection,original_market"
                 + "\nDET,TEN,spread,FG,home,-9.5,-114,-106,,Spread,extra"
                 + "\nDET,TEN,total,FG,home,53.5,-110,-110,,Total")
        normalized, excl, counts = B.normalize_nfl(games, "", "2026-11-28T17:30:00Z", NOW)
        self.assertEqual(counts["games_kept"], 1)
        self.assertEqual(excl, [{"row": 2, "board": "games_csv", "reason": "NFL_ROW_WIDTH"}])
        self.assertIn(",Total", json.loads(normalized)["games_csv"])

    def test_nfl_csv_counts_quoted_multiline_extension_as_one_record(self):
        games = (NFL_G + ',selection,original_market'
                 + '\nDET,TEN,total,FG,home,53.5,-110,-110,,"Total\nPoints"')
        normalized, excl, counts = B.normalize_nfl(games, "", "2026-11-28T17:30:00Z", NOW)
        self.assertEqual(counts, {"games_kept": 1, "props_kept": 0, "excluded": 0})
        self.assertEqual(excl, [])
        self.assertIn('"Total\nPoints"', json.loads(normalized)["games_csv"])

    def test_nfl_csv_rejects_malformed_quoting_with_format_reason(self):
        ext = ",selection,original_market"
        for games, props, code in (
            (NFL_G + ext + '\nDET,TEN,total,FG,home,53.5,-110,-110,,"Total\nPoints', "", "NFL_GAMES_FORMAT"),
            (NFL_G + ext + '\nDET,TEN,total,FG,home,53.5,-110,-110,,"Total"x', "", "NFL_GAMES_FORMAT"),
            (NFL_G, NFL_P + '\nJared Goff,DET,pass yds,289.5,-110,"-110', "NFL_PROPS_FORMAT"),
            (NFL_G, NFL_P + '\nJared Goff,DET,"pass"yds,289.5,-110,-110', "NFL_PROPS_FORMAT"),
        ):
            with self.subTest(games=games, props=props), self.assertRaisesRegex(B.BridgeError, code):
                B.normalize_nfl(games, props, "2026-11-28T17:30:00Z", NOW)

    def test_nfl_team_aliases_are_one_team(self):
        """'LAR' in the inactive list and 'LA' on the prop row left an inactive player priced."""
        for listed, quoted in (("LAR", "LA"), ("LA", "LAR"), ("WSH", "WAS"), ("JAC", "JAX")):
            g = NFL_G + "\nLA,SEA,total,FG,home,44.5,-110,-110"
            p = NFL_P + f"\nOut Guy,{quoted},rec yds,80.5,-110,-110\nMate Guy,{listed},rec yds,40.5,-110,-110"
            text, excl, counts = B.normalize_nfl(g, p, "2026-11-28T17:30:00Z", NOW, [f"Out Guy|{listed}"])
            self.assertEqual(reasons(excl), ["PROP_PLAYER_INACTIVE", "PROP_TEAMMATE_OF_INACTIVE_HELD"], (listed, quoted))
        g = NFL_G + "\nLA,SEA,total,FG,home,44.5,-110,-110\nLAR,SEA,total,FG,home,44.5,-150,+130"
        _, excl, _ = B.normalize_nfl(g, "", "2026-11-28T17:30:00Z", NOW)
        self.assertEqual(reasons(excl), ["GAME_QUOTE_CONFLICT"] * 2)

    def test_nfl_impossible_identity_and_lines_are_excluded(self):
        g = NFL_G + ("\nNE,NE,total,FG,home,44.5,-110,-110\nLA,LAR,total,FG,home,44.5,-110,-110"
                     "\nNE,BUF,total,FG,home,-44.5,-110,-110\nNE,BUF,spread,FG,home,4.25,-110,-110"
                     "\nNE,BUF,spread,FG,home,-4.5,-110,-110")
        p = NFL_P + "\nA B,NE,rec yds,-80.5,-110,-110\nA B,NE,rec yds,80.25,-110,-110\nA B,NE,rec yds,80.5,-110,-110"
        _, excl, counts = B.normalize_nfl(g, p, "2026-11-28T17:30:00Z", NOW)
        self.assertEqual(reasons(excl), ["GAME_IDENTITY"] * 2 + ["GAME_LINE"] * 2 + ["PROP_LINE"] * 2)
        self.assertEqual((counts["games_kept"], counts["props_kept"]), (1, 1))

    def test_nfl_duplicate_game_quote_kept_once(self):
        g = (NFL_G + "\nMIN,DET,spread,FG,home,4.5,-110,-110\nMIN,DET,spread,FG,home,+4.50,-110,-110"
             + "\nMIN,DET,spread,FG,away,-4.5,-110,-110")
        text, excl, counts = B.normalize_nfl(g, "", "2026-11-28T17:30:00Z", NOW)
        self.assertEqual(counts["games_kept"], 1)
        self.assertEqual(excl, [{"row": 3, "board": "games_csv", "reason": "DUPLICATE"},
                                {"row": 4, "board": "games_csv", "reason": "DUPLICATE"}])
        self.assertEqual(json.loads(text)["games_csv"].count("MIN,DET"), 1)

    def test_nfl_conflicting_game_quotes_all_held(self):
        for second in ("MIN,DET,spread,FG,home,4.5,-125,+105",   # same orientation, other price
                       "MIN,DET,spread,FG,away,-4.5,+105,-125"):  # mirrored row, other price
            g = NFL_G + "\nMIN,DET,spread,FG,home,4.5,-110,-110\n" + second + "\nMIN,DET,total,FG,home,44.5,-110,-110"
            with self.subTest(second=second):
                _, excl, counts = B.normalize_nfl(g, "", "2026-11-28T17:30:00Z", NOW)
                self.assertEqual(counts["games_kept"], 1)
                self.assertEqual(reasons(excl), ["GAME_QUOTE_CONFLICT", "GAME_QUOTE_CONFLICT"])

    def test_nfl_full_game_and_first_half_pairs_stay_distinct(self):
        g = (NFL_G + "\nMIN,DET,spread,FG,home,4.5,-110,-110\nMIN,DET,spread,1H,home,4.5,-115,-105"
             + "\nMIN,DET,moneyline,FG,home,,-150,+130\nMIN,DET,moneyline,1H,home,,-140,+120")
        _, excl, counts = B.normalize_nfl(g, "", "2026-11-28T17:30:00Z", NOW)
        self.assertEqual((counts["games_kept"], excl), (4, []))

    def test_nfl_duplicate_and_conflicting_props(self):
        p = (NFL_P + "\nChris Godwin,TB,rec yds,50.5,-110,-110\nChris Godwin Jr.,TB,rec yds,50.50,-110,-110"
             + "\nMike Evans,TB,rec yds,60.5,-110,-110\nMike Evans,TB,rec yds,60.5,-120,-100"
             + "\nMike Evans,TB,rec yds,70.5,+150,-190")
        _, excl, counts = B.normalize_nfl(NFL_G, p, "2026-11-28T17:30:00Z", NOW)
        self.assertEqual(counts["props_kept"], 2)
        self.assertEqual(excl, [{"row": 3, "board": "props_csv", "reason": "DUPLICATE"},
                                {"row": 4, "board": "props_csv", "reason": "PROP_QUOTE_CONFLICT"},
                                {"row": 5, "board": "props_csv", "reason": "PROP_QUOTE_CONFLICT"}])

    def test_nfl_csv_malformed_inactive_quote_preserves_teammate_hold(self):
        props = (NFL_P + "\nA,DET,rec yds,5.5,-110"
                 + "\nB,DET,rec yds,5.5,-110,-110")
        _, excl, counts = B.normalize_nfl(NFL_G, props, "2026-11-28T17:30:00Z", NOW,
                                          inactive=["A|DET"])
        self.assertEqual(counts["props_kept"], 0)
        self.assertEqual(excl, [{"row": 2, "board": "props_csv", "reason": "NFL_ROW_WIDTH"},
                                {"row": 3, "board": "props_csv", "reason": "PROP_TEAMMATE_OF_INACTIVE_HELD"}])

    def test_stale_capture_refused(self):
        with self.assertRaises(B.BridgeError):
            B.normalize_nfl(NFL_G + "\nDET,TEN,spread,FG,home,-9.5,-114,-106", "",
                            "2026-11-28T08:00:00Z", NOW)

    def test_multipart_joins_and_drops_repeated_header(self):
        a = nfl_req(part=1, parts=2, props_csv=NFL_P + "\nA,DET,pass yds,1.5,-110,-110")
        b = nfl_req(part=2, parts=2, games_csv="", props_csv=NFL_P + "\nB,DET,pass yds,1.5,-110,-110")
        full = B.assemble([a, b])
        self.assertEqual(full["props_csv"].count("player,team"), 1)
        self.assertIn("B,DET", full["props_csv"])

    def test_inactive_players_excluded_with_name_normalization(self):
        p = NFL_P + "\nChris Godwin,TB,anytime td,0.5,+500,-900\nMike Evans,TB,rec yds,60.5,-110,-110"
        text, excl, counts = B.normalize_nfl(NFL_G + "\nDET,TEN,spread,FG,home,-9.5,-114,-106", p,
                                             "2026-11-28T17:30:00Z", NOW, inactive=["Chris Godwin Jr.|TB"])
        self.assertEqual(counts["props_kept"], 0)  # Evans (TB rec yds) held: teammate of an inactive prop player
        self.assertEqual(reasons(excl), ["PROP_PLAYER_INACTIVE", "PROP_TEAMMATE_OF_INACTIVE_HELD"])

    def test_teammates_of_inactive_prop_player_held(self):
        p = (NFL_P + "\nChris Godwin,TB,rec yds,50.5,-110,-110\nMike Evans,TB,rec yds,60.5,-110,-110"
             "\nBucky Irving,TB,rush yds,70.5,-110,-110\nMark Andrews,BAL,rec yds,40.5,-110,-110")
        _, excl, counts = B.normalize_nfl(NFL_G + "\nBAL,TB,spread,FG,home,-2.5,-110,-110", p,
                                          "2026-11-28T17:30:00Z", NOW,
                                          inactive=["Chris Godwin Jr.|TB", "Some Lineman|BAL"])
        # Evans held (receiving family, inactive teammate had props); Irving rush kept; BAL lineman had no props
        self.assertEqual(sorted(reasons(excl)), ["PROP_PLAYER_INACTIVE", "PROP_TEAMMATE_OF_INACTIVE_HELD"])
        self.assertEqual(counts["props_kept"], 2)

    def test_verified_inactive_wr_without_quote_holds_same_team_workload(self):
        g = NFL_G + "\nBAL,TB,spread,FG,home,-2.5,-110,-110"
        p = (NFL_P + "\nSynthetic Passer,TB,pass attempts,25.5,-110,-110"
             "\nSynthetic Receiver,TB,rec yds,10.5,-110,-110"
             "\nSynthetic Runner,TB,rush yds,10.5,-110,-110"
             "\nSynthetic Opponent,BAL,rec yds,10.5,-110,-110")
        kwargs = {"inactive": ["Inactive Test Jr.|TB", "Second Inactive|TB"]}
        _, _, counts = B.normalize_nfl(g, p, "2026-11-28T17:30:00Z", NOW, **kwargs)
        self.assertEqual(counts["props_kept"], 4)
        _, excluded, counts = B.normalize_nfl(
            g, p, "2026-11-28T17:30:00Z", NOW, **kwargs,
            official_inactive_positions=[("Inactive Test", "TB", "WR"), ("Second Inactive", "TB", "WR")])
        self.assertEqual(counts["games_kept"], 1)
        self.assertEqual(counts["props_kept"], 2)
        self.assertEqual([(x["row"], x["reason"]) for x in excluded],
                         [(2, "PROP_TEAMMATE_OF_INACTIVE_HELD"), (3, "PROP_TEAMMATE_OF_INACTIVE_HELD")])

    def test_no_quote_role_requires_same_official_inactive_identity_and_unambiguous_wr(self):
        g = NFL_G + "\nBAL,TB,spread,FG,home,-2.5,-110,-110"
        p = NFL_P + "\nSynthetic Receiver,TB,rec yds,10.5,-110,-110"
        for positions in ([("Other Test", "TB", "WR")], [("Inactive Test", "BAL", "WR")],
                          [("Inactive Test", "TB", "CB")], [("Inactive Test", "TB", "")],
                          [("Inactive Test", "TB", "WR"), ("Inactive Test", "TB", "CB")]):
            with self.subTest(positions=positions):
                _, excluded, counts = B.normalize_nfl(
                    g, p, "2026-11-28T17:30:00Z", NOW, inactive=["Inactive Test|TB"],
                    official_inactive_positions=positions)
                self.assertEqual(counts["props_kept"], 1)
                self.assertEqual(excluded, [])

    def test_inactive_field_parsed(self):
        r = B.parse_comment(nfl_block(inactive_players=["Chris Godwin Jr.|TB"]))
        self.assertEqual(r["inactive_players"], ["Chris Godwin Jr.|TB"])
        with self.assertRaisesRegex(B.BridgeError, "REQUEST_INACTIVE"):
            B.parse_comment(nfl_block(inactive_players="Chris Godwin"))

    def test_season_for_nfl(self):
        self.assertEqual(B.season_for("NFL", "2027-01-10T18:00:00Z"), 2026)


class NflUnusedCells(unittest.TestCase):
    """Cells a market does not use must neither crash the board nor hide a conflict."""
    H = "home,away,market,period,side,line,price_a,price_b\n"

    def norm(self, rows):
        text, excl, counts = B.normalize_nfl(self.H + rows, "", "2026-11-28T17:30:00Z", NOW)
        return [e["reason"] for e in excl], counts["games_kept"]

    def test_text_line_on_a_moneyline_keeps_the_board(self):
        for cell in ("PK", "N/A", "-", "ML", "EVEN", "0", ""):
            with self.subTest(cell=cell):
                self.assertEqual(self.norm("PHI,SEA,spread,FG,home,-3.5,-110,-110\n"
                                           f"PHI,SEA,moneyline,FG,home,{cell},-160,135\n"), ([], 2))

    def test_unused_cells_do_not_hide_a_conflict(self):
        for a, b in (("moneyline,FG,home,PK,-160,135", "moneyline,FG,home,,-170,140"),
                     ("total,FG,home,44.5,-110,-110", "total,FG,,44.5,-115,-105")):
            with self.subTest(a=a):
                self.assertEqual(self.norm(f"PHI,SEA,{a}\nPHI,SEA,{b}\n"), (["GAME_QUOTE_CONFLICT"] * 2, 0))

    def test_team_total_side_still_separates_teams(self):
        self.assertEqual(self.norm("PHI,SEA,team_total,FG,home,24.5,-110,-110\n"
                                   "PHI,SEA,team_total,FG,away,24.5,-115,-105\n"), ([], 2))


class NflKickoff(unittest.TestCase):
    SCHED = [{"game_type": "REG", "gameday": "2026-12-13", "gametime": "13:00", "home_team": "BAL", "away_team": "TB"},
             {"game_type": "REG", "gameday": "2026-12-13", "gametime": "16:25", "home_team": "SF", "away_team": "LA"}]

    def test_started_and_unscheduled_games_dropped_with_props(self):
        g = NFL_G + "\nBAL,TB,total,FG,home,43.5,-110,-110\nSF,LA,total,FG,home,46.5,-110,-110\nGB,BUF,total,FG,home,51.5,-110,-110\n"
        p = NFL_P + "\nMike Evans,TB,rec yds,60.5,-110,-110\nPuka Nacua,LA,rec yds,80.5,-110,-110\n"
        now = datetime(2026, 12, 13, 18, 30, tzinfo=timezone.utc)  # 1:30 PM ET: TB@BAL started, LA@SF not
        g2, p2, excl = M.nfl_drop_started(g, p, self.SCHED, now)
        self.assertNotIn("BAL,TB", g2)
        self.assertNotIn("GB,BUF", g2)
        self.assertIn("SF,LA", g2)
        self.assertNotIn("Mike Evans", p2)
        self.assertIn("Puka Nacua", p2)
        self.assertEqual(sorted(e["reason"] for e in excl),
                         ["GAME_NOT_ON_SCHEDULE", "GAME_STARTED", "PROP_GAME_STARTED"])

    def test_alias_codes_match_schedule(self):
        sched = [{"game_type": "REG", "gameday": "2026-12-13", "gametime": "16:25", "home_team": "SF", "away_team": "LA"}]
        g2, _, excl = M.nfl_drop_started(NFL_G + "\nSF,LAR,total,FG,home,46.5,-110,-110\n", "", sched,
                                         datetime(2026, 12, 13, 18, 0, tzinfo=timezone.utc))
        self.assertIn("SF,LAR", g2)
        self.assertEqual(excl, [])


class Queue(unittest.TestCase):
    def bot(self, body, at="2026-11-28T17:50:00Z"):
        return cmt(body, M.BOT, at)

    def test_new_request_runs(self):
        reqs = M.requests_in([cmt(block())])
        self.assertEqual(M.next_action("cbb-test-1", reqs["cbb-test-1"], {}, NOW), ("run", 1))

    def test_unauthorized_never_queued(self):
        self.assertEqual(M.requests_in([cmt(block(), login="stranger")]), {})

    def test_terminal_is_done(self):
        cs = [cmt(block()), self.bot("x <!-- run-it:terminal:cbb-test-1 -->")]
        st = M.queue_state(cs)
        self.assertIsNone(M.next_action("cbb-test-1", M.requests_in(cs)["cbb-test-1"], st, NOW))

    def test_in_flight_not_duplicated(self):
        cs = [cmt(block()), self.bot("<!-- run-it:accepted:cbb-test-1:1 -->", at="2026-11-28T17:50:00Z")]
        self.assertIsNone(M.next_action("cbb-test-1", M.requests_in(cs)["cbb-test-1"], M.queue_state(cs), NOW))

    def test_lost_run_retried_after_stall(self):
        cs = [cmt(block()), self.bot("<!-- run-it:accepted:cbb-test-1:1 -->", at="2026-11-28T17:20:00Z")]
        self.assertEqual(M.next_action("cbb-test-1", M.requests_in(cs)["cbb-test-1"], M.queue_state(cs), NOW),
                         ("run", 2))

    def test_failed_attempt_retried_then_gives_up(self):
        cs = [cmt(block())]
        for i in (1, 2, 3):
            cs += [self.bot(f"<!-- run-it:accepted:cbb-test-1:{i} -->"), self.bot(f"<!-- run-it:failed:cbb-test-1:{i} -->")]
        self.assertEqual(M.next_action("cbb-test-1", M.requests_in(cs)["cbb-test-1"], M.queue_state(cs), NOW),
                         ("giveup", 3))

    def test_expired(self):
        cs = [cmt(block(), at="2026-11-28T10:00:00Z")]
        self.assertEqual(M.next_action("cbb-test-1", M.requests_in(cs)["cbb-test-1"], {}, NOW)[0], "expire")

    def test_markers_from_humans_ignored(self):
        cs = [cmt(block()), cmt("<!-- run-it:terminal:cbb-test-1 -->")]
        self.assertEqual(M.queue_state(cs), {})

    def test_chunked_prepare(self):
        p1 = cmt(block(part=1, parts=2, board_csv="\n".join([HDR, row()])))
        p2 = cmt(block(part=2, parts=2, board_csv=row("TOTAL", "137.5")))
        self.assertEqual(M.prepare(M.requests_in([p1])["cbb-test-1"], NOW)[0], "wait")
        st, acc = M.prepare(M.requests_in([p1, p2])["cbb-test-1"], NOW)
        self.assertEqual((st, acc["counts"]["rows_kept"]), ("ok", 2))
        self.assertNotEqual(acc["raw_request_sha256"], acc["normalized_input_sha256"])

    def test_prepare_blocks_not_crashes(self):
        bad = cmt(block(board_csv="not,a,header\n1,2,3"))
        self.assertEqual(M.prepare(M.requests_in([bad])["cbb-test-1"], NOW), ("blocked", "BOARD_HEADER"))


class Receipts(unittest.TestCase):
    """ChatGPT re-review P1-5: malformed requests always get exactly one terminal answer."""

    def test_old_malformed_still_gets_terminal_receipt(self):
        old = dict(cmt("```sportsedge-run-it\n{bad\n```", at="2026-11-27T01:00:00Z"), id=91)
        posted = MainCli.run_main(MainCli(), "scan", [old])
        self.assertEqual(len(posted), 1)
        self.assertIn("EXPIRED_REQUEST_JSON", posted[0])
        self.assertIn("run-it:receipt:c91", posted[0])

    def test_malformed_found_and_receipted_once(self):
        bad = dict(cmt("```sportsedge-run-it\n{oops\n```"), id=77)
        nfl = dict(cmt(block(sport="NFL")), id=78)
        found = M.malformed_in([bad, nfl, cmt("hello")])
        self.assertEqual([(c["id"], code) for c, code in found], [(77, "REQUEST_JSON"), (78, "REQUEST_UNKNOWN_FIELD")])
        reply = M.blocked_receipt(bad, "REQUEST_JSON")
        self.assertEqual(M.receipts([cmt(reply, M.BOT)]), {77})
        self.assertEqual(M.receipts([cmt(reply)]), set())  # human-typed receipts don't count


class Refresh(unittest.TestCase):
    """ChatGPT re-review P0-3: state and clock are re-read right before each launch."""

    def test_finished_elsewhere_is_skipped(self):
        fresh = [cmt(block()), cmt("<!-- run-it:terminal:cbb-test-1 -->", M.BOT)]
        parts = M.requests_in([cmt(block())])["cbb-test-1"]
        launched = []
        orig = M.run_model
        M.run_model = lambda *a: launched.append(1) or ("card", [])
        try:
            r = M.handle("cbb-test-1", parts, ("run", 1), lambda b: None, NOW, Path("."), "s", "1",
                         refresh=lambda: fresh)
        finally:
            M.run_model = orig
        self.assertEqual((r, launched), ("SKIPPED_FRESH_STATE", []))

    def test_game_starts_between_accepted_post_and_launch(self):
        # Re-review 5: freshness re-checked after the ACCEPTED network post, at the launch instant.
        clock = iter([datetime(2026, 11, 28, 22, 58, tzinfo=timezone.utc),   # refresh: still pregame
                      datetime(2026, 11, 28, 23, 0, 30, tzinfo=timezone.utc)])  # launch: tipped off
        posted, launched = [], []
        orig_now, orig_run = B.now_utc, M.run_model
        B.now_utc = lambda: next(clock)
        M.run_model = lambda *a: launched.append(1) or ("card", [])
        try:
            cs = [cmt(block(), at="2026-11-28T22:55:00Z")]
            r = M.handle("cbb-test-1", M.requests_in(cs)["cbb-test-1"], ("run", 1), posted.append, NOW,
                         Path("."), "s", "1", refresh=lambda: cs)
        finally:
            B.now_utc, M.run_model = orig_now, orig_run
        self.assertEqual((r, launched), ("BLOCKED", []))
        self.assertIn("ACCEPTED", posted[0])
        self.assertIn("at launch", posted[-1])
        self.assertIn("run-it:terminal", posted[-1])

    def test_game_started_since_snapshot_is_refused(self):
        posted = []
        orig_now, orig_run = B.now_utc, M.run_model
        B.now_utc = lambda: datetime(2026, 11, 28, 23, 1, tzinfo=timezone.utc)   # tip 23:00 passed
        M.run_model = lambda *a: ("card", [])
        try:
            cs = [cmt(block(), at="2026-11-28T22:59:00Z")]
            r = M.handle("cbb-test-1", M.requests_in(cs)["cbb-test-1"], ("run", 1), posted.append, NOW,
                         Path("."), "s", "1", refresh=lambda: cs)
        finally:
            B.now_utc, M.run_model = orig_now, orig_run
        self.assertEqual(r, "BLOCKED")
        self.assertIn("run-it:terminal", posted[-1])


class BlockCodes(unittest.TestCase):
    """Live #583 run 46180931522 surfaced a bare RUNNER_EXIT_2; #584 review: allowlist only, never free text."""

    def codes(self, err, rc=2):
        return M.block_codes(err, REPO, rc)

    def test_known_cfb_and_cbb_codes_surface(self):
        err = ("noise\nBLOCKED CFBD_games_BLOCKED:HTTPError\nBLOCKED HTTP_429\n"
               "BLOCKED CFBD neutralSite missing or not boolean\nBLOCKED FORECAST_HOUR_MISSING\n")
        self.assertEqual(self.codes(err), ["CFBD_games_BLOCKED:HTTPError", "HTTP_429",
                                           "CFBD_NEUTRAL_SITE_INVALID", "FORECAST_HOUR_MISSING"])

    def test_cbb_code_only_if_runner_defines_it(self):
        if not (REPO / "models/cbb/cbb_run_it.py").exists():
            self.skipTest("no CBB runner")
        self.assertEqual(self.codes("BLOCKED ValueError: TIP_NOT_UTC\n"), ["TIP_NOT_UTC"])
        self.assertEqual(self.codes("BLOCKED Hold: ZZ_NOT_A_REAL_CODE_9\n"), ["RUNNER_EXIT_2"])

    def test_http_status_suffix_allowlisted(self):
        self.assertEqual(self.codes("BLOCKED CFBD_advanced_BLOCKED:HTTPError:429\n"),
                         ["CFBD_advanced_BLOCKED:HTTPError:429"])
        self.assertEqual(self.codes("BLOCKED CFBD_advanced_BLOCKED:HTTPError:999\n"), ["RUNNER_EXIT_2"])
        self.assertEqual(self.codes("BLOCKED CFBD_advanced_BLOCKED:HTTPError:4291\n"), ["RUNNER_EXIT_2"])

    def test_secret_shaped_text_never_surfaces(self):
        for line in ("BLOCKED abcdef0123456789abcdef0123456789",
                     "BLOCKED Authorization Bearer secret-token-123",
                     "BLOCKED ValueError: sk_live_ABCDEF0123456789",
                     "BLOCKED Hold: ABCDEF0123456789ABCDEF0123456789",
                     "BLOCKED https://x.example/?key=abc",
                     "BLOCKED CFBD_games_BLOCKED:HTTPError key=abc",
                     "BLOCKED CFBD_secretendpoint_BLOCKED:HTTPError",
                     "BLOCKED injury file bad: token abc123",
                     "LEDGER_BLOCKED chain tampered by Bearer xyz"):
            out = self.codes(line + "\n")
            self.assertIn(out, (["RUNNER_EXIT_2"], ["LEDGER_BLOCKED"]), line)
            self.assertFalse(any(t in "".join(out) for t in ("abcdef", "Bearer", "secret", "sk_live", "key=", "xyz")))

    def test_exit2_integration_through_run_model(self):
        # Mocked subprocess exit 2 through the real run_model path, CFB and CBB.
        import os
        import subprocess
        import tempfile

        class P:
            returncode = 2
            stderr = "BLOCKED CFBD_talent_BLOCKED:HTTPError\nBLOCKED Bearer abcdef0123456789abcdef\n"

        body = "```sportsedge-run-it\n" + json.dumps({
            "schema": B.SCHEMA, "request_id": "cfb-test-1", "sport": "CFB", "capture_source": "muse",
            "captured_utc": "2026-11-28T17:30:00Z", "lines_json": {"lines": [cfb_game()]}}) + "\n```"
        _, acc = M.prepare(M.requests_in([cmt(body)])["cfb-test-1"], NOW)
        orig, env, orig_pf = subprocess.run, dict(os.environ), M.cfbd_preflight
        subprocess.run = lambda *a, **k: P()
        M.cfbd_preflight = lambda key: (None, {"http_status": 200, "remaining_calls": 900})
        os.environ["CFBD_API_KEY"] = "abcdef0123456789abcdef"
        try:
            with tempfile.TemporaryDirectory() as d:
                card, codes = M.run_model(acc, Path(d), REPO)
        finally:
            subprocess.run, M.cfbd_preflight = orig, orig_pf
            os.environ.clear()
            os.environ.update(env)
        self.assertIsNone(card)
        self.assertEqual(codes, ["CFBD_talent_BLOCKED:HTTPError"])
        bodies, _ = M.result_comments(acc, 1, None, codes, "sha", "1", False)
        self.assertNotIn("abcdef0123456789", bodies[0])


class Preflight(unittest.TestCase):
    """#57 directive 7244748015: check the key's allowance first; publish only validated numbers."""
    KEY = "abcdef0123456789abcdef0123456789"

    def test_enough_quota_runs(self):
        block, info = M.cfbd_preflight(self.KEY, lambda u, k: (200, b'{"patronLevel": 0, "remainingCalls": 512}'))
        self.assertEqual((block, info), (None, {"http_status": 200, "patron_level": 0, "remaining_calls": 512}))

    def test_low_quota_blocks_before_spending_calls(self):
        block, info = M.cfbd_preflight(self.KEY, lambda u, k: (200, b'{"patronLevel": 0, "remainingCalls": 3}'))
        self.assertEqual(block, "BLOCK_CFBD_QUOTA_LOW")
        self.assertTrue(M.FINAL_CODES.fullmatch(block))

    def test_http_error_numeric_only(self):
        import urllib.error

        def get(u, k):
            raise urllib.error.HTTPError(u, 401, "Unauthorized " + k, {}, None)
        block, info = M.cfbd_preflight(self.KEY, get)
        self.assertEqual((block, info), ("CFBD_INFO_HTTP_401", {"http_status": 401}))
        self.assertNotIn(self.KEY, json.dumps(info))

    def test_only_authoritative_statuses_block(self):
        import urllib.error

        def status(code):
            def get(u, k):
                raise urllib.error.HTTPError(u, code, "x", {}, None)
            return M.cfbd_preflight(self.KEY, get)
        for c in (401, 403, 429):
            self.assertEqual(status(c)[0], f"CFBD_INFO_HTTP_{c}")
        for c in (302, 404, 405, 500, 502, 503):
            block, info = status(c)
            self.assertIsNone(block, c)
            self.assertEqual(info, {"http_status": c, "note": "INFO_UNAVAILABLE"})
        self.assertTrue(M.FINAL_CODES.fullmatch("CFBD_INFO_HTTP_401"))
        self.assertFalse(M.FINAL_CODES.fullmatch("CFBD_INFO_HTTP_429"))   # rate limit: retry later

    def test_nullable_and_float_remaining(self):
        for body, want in ((b'{"remainingCalls": null}', {}), (b'{"remainingCalls": 40.0}', {"remaining_calls": 40}),
                           (b'{"remainingCalls": 40.5}', {}), (b'{"remainingCalls": true}', {})):
            block, info = M.cfbd_preflight(self.KEY, lambda u, k, b=body: (200, b))
            self.assertIsNone(block)
            self.assertEqual({k: v for k, v in info.items() if k == "remaining_calls"}, want)
        self.assertEqual(M.cfbd_preflight(self.KEY, lambda u, k: (200, b'{"remainingCalls": 2.0}'))[0],
                         "BLOCK_CFBD_QUOTA_LOW")

    def test_redirect_never_forwards_key(self):
        # A local server answers 302 -> second local server; the second must never be contacted.
        import http.server
        import threading
        import urllib.request
        hits = []

        class Target(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                hits.append(self.headers.get("Authorization"))
                self.send_response(200); self.end_headers(); self.wfile.write(b"{}")

            def log_message(self, *a):
                pass

        tgt = http.server.HTTPServer(("127.0.0.1", 0), Target)

        class Redir(Target):
            def do_GET(self):
                self.send_response(302)
                self.send_header("Location", f"http://127.0.0.1:{tgt.server_port}/steal")
                self.end_headers()

        src = http.server.HTTPServer(("127.0.0.1", 0), Redir)
        for srv in (tgt, src):
            threading.Thread(target=srv.handle_request, daemon=True).start()
        opener = urllib.request.build_opener(M._NoRedirect())
        req = urllib.request.Request(f"http://127.0.0.1:{src.server_port}/info",
                                     headers={"Authorization": f"Bearer {self.KEY}"})
        with self.assertRaises(Exception) as cm:
            opener.open(req, timeout=5)
        self.assertEqual(getattr(cm.exception, "code", None), 302)
        self.assertEqual(hits, [])
        tgt.server_close(); src.server_close()

    def test_host_pinned(self):
        with self.assertRaisesRegex(ValueError, "NOT_PINNED"):
            M._http_get("http://api.collegefootballdata.com/info", self.KEY)
        with self.assertRaisesRegex(ValueError, "NOT_PINNED"):
            M._http_get("https://evil.example/info", self.KEY)

    def test_unreachable_or_junk_does_not_block(self):
        def boom(u, k):
            raise OSError("down")
        self.assertEqual(M.cfbd_preflight(self.KEY, boom)[0], None)
        self.assertEqual(M.cfbd_preflight(self.KEY, lambda u, k: (200, b"<html>"))[0], None)

    def test_untrusted_fields_never_published(self):
        body = json.dumps({"remainingCalls": "lots", "patronLevel": 1.5, "token": self.KEY, "x": 1}).encode()
        _, info = M.cfbd_preflight(self.KEY, lambda u, k: (200, body))
        self.assertEqual(info, {"http_status": 200})

    def test_auth_failures_are_final_not_retried(self):
        for c in ("CFBD_advanced_BLOCKED:HTTPError:401", "CFBD_advanced_BLOCKED:HTTPError:403", "CFBD_INFO_HTTP_403"):
            self.assertTrue(M.FINAL_CODES.fullmatch(c), c)
        for c in ("CFBD_advanced_BLOCKED:HTTPError:429", "CFBD_advanced_BLOCKED:HTTPError:503"):
            self.assertFalse(M.FINAL_CODES.fullmatch(c), c)


class RunnerStatusCode(unittest.TestCase):
    """models/cfb/cfb_run_it.capture_cfbd keeps only the numeric HTTP status of a failed endpoint."""

    def test_status_suffix_and_no_body(self):
        import urllib.error
        sys.path.insert(0, str(REPO / "models" / "cfb"))
        import cfb_run_it as R

        def fetch(url, key):
            if "/games" in url:
                return b"[]"
            raise urllib.error.HTTPError(url, 429, "Too Many Requests secret-body " + key, {}, None)
        saved, R.RETRY_SLEEP = R.RETRY_SLEEP, 0
        try:
            with self.assertRaises(R.Fail) as cm:
                R.capture_cfbd(2026, "abcdef0123456789abcdef", fetch=fetch)
        finally:
            R.RETRY_SLEEP = saved
        self.assertEqual(str(cm.exception), "CFBD_advanced_BLOCKED:HTTPError:429")
        self.assertEqual(M.block_codes("BLOCKED " + str(cm.exception) + "\n", REPO, 2),
                         ["CFBD_advanced_BLOCKED:HTTPError:429"])


class RunnerPatientFetch(unittest.TestCase):
    """Live run 46183758048: /stats/season/advanced timed out at 60 s with quota left."""

    def setUp(self):
        sys.path.insert(0, str(REPO / "models" / "cfb"))
        import cfb_run_it as R
        self.R, self.saved = R, R.RETRY_SLEEP
        R.RETRY_SLEEP = 0

    def tearDown(self):
        self.R.RETRY_SLEEP = self.saved

    def run_with(self, failures):
        calls = []

        def fetch(url, key):
            calls.append(url)
            if "/stats/season/advanced" in url and failures:
                raise failures.pop(0)
            return b"[]"
        return calls, fetch

    def test_timeout_retried_once_then_succeeds(self):
        calls, fetch = self.run_with([TimeoutError()])
        out, _, _ = self.R.capture_cfbd(2026, "k", fetch=fetch)
        self.assertEqual(sum("/stats/season/advanced" in c for c in calls), 2)
        self.assertEqual(out["advanced"], [])

    def test_two_timeouts_fail_with_code(self):
        calls, fetch = self.run_with([TimeoutError() for _ in range(50)])
        with self.assertRaises(self.R.Fail) as cm:
            self.R.capture_cfbd(2026, "k", fetch=fetch)
        self.assertEqual(str(cm.exception), "CFBD_advanced_BLOCKED:TimeoutError")
        whole = [c for c in calls if "/stats/season/advanced" in c and "conference=" not in c]
        self.assertEqual(len(whole), 2)   # bounded: one retry on the whole-season call
        self.assertEqual(sum("conference=" in c for c in calls), 2)   # first part tried twice, then stop

    def test_5xx_and_429_retried_auth_and_4xx_not(self):
        import urllib.error
        for code, attempts in ((504, 2), (429, 2), (401, 1), (403, 1), (404, 1)):
            calls, fetch = self.run_with([urllib.error.HTTPError("u", code, "m", {}, None)] * 50)
            with self.assertRaises(self.R.Fail) as cm:
                self.R.capture_cfbd(2026, "k", fetch=fetch)
            self.assertEqual(str(cm.exception), f"CFBD_advanced_BLOCKED:HTTPError:{code}")
            whole = [c for c in calls if "/stats/season/advanced" in c and "conference=" not in c]
            self.assertEqual(len(whole), attempts, code)

    def test_slow_endpoint_gets_long_timeout(self):
        seen = []
        orig = self.R.http_bytes

        def fake(url, key=None, timeout=60):
            seen.append(timeout)
            return b"[]"
        try:
            self.R.http_bytes = fake   # the real-network path is identified by identity
            self.R._fetch_patient(fake, "https://x/stats/season/advanced", "k", "advanced")
            self.R._fetch_patient(fake, "https://x/talent", "k", "talent")
        finally:
            self.R.http_bytes = orig
        self.assertEqual(seen, [240, 60])


class RunnerAdvancedByConference(unittest.TestCase):
    """Live run 46186400685: whole-season /stats/season/advanced 504s; split by conference."""

    def setUp(self):
        sys.path.insert(0, str(REPO / "models" / "cfb"))
        import cfb_run_it as R
        self.R, self.saved = R, R.RETRY_SLEEP
        R.RETRY_SLEEP = 0

    def tearDown(self):
        self.R.RETRY_SLEEP = self.saved

    def fetcher(self, per_conf, whole_code=504, fbs=None):
        import urllib.error
        calls = []
        schools = fbs if fbs is not None else [f"T-{c}" for c in self.R.FBS_CONFERENCES]

        def fetch(url, key):
            calls.append(url)
            if "/teams/fbs" in url:
                return json.dumps([{"school": t} for t in schools]).encode()
            if "/stats/season/advanced" in url:
                if "conference=" not in url:
                    raise urllib.error.HTTPError(url, whole_code, "x", {}, None)
                conf = url.split("conference=")[1].split("&")[0]
                v = per_conf(conf)
                if isinstance(v, Exception):
                    raise v
                return json.dumps(v).encode()
            return b"[]"
        return calls, fetch

    def test_split_merges_all_conferences(self):
        calls, fetch = self.fetcher(lambda c: [{"team": f"T-{c}", "offense": {}}])
        out, raw, rec = self.R.capture_cfbd(2026, "k", fetch=fetch)
        self.assertEqual(len(out["advanced"]), len(self.R.FBS_CONFERENCES))
        self.assertEqual({k for k in raw if k.startswith("advanced__")},
                         {f"advanced__{c}" for c in self.R.FBS_CONFERENCES})
        self.assertNotIn("advanced", raw)
        self.assertEqual({r["source"] for r in rec} >= set(raw), True)

    def test_missing_fbs_team_fails_closed(self):
        # e.g. a wrong conference code returns [] instead of an error
        calls, fetch = self.fetcher(lambda c: [] if c == "MAC" else [{"team": f"T-{c}"}])
        with self.assertRaises(self.R.Fail):
            self.R.capture_cfbd(2026, "k", fetch=fetch)

    def test_any_part_failure_fails_closed(self):
        import urllib.error
        calls, fetch = self.fetcher(lambda c: urllib.error.HTTPError("u", 504, "x", {}, None) if c == "SEC"
                                    else [{"team": f"T-{c}"}])
        with self.assertRaises(self.R.Fail) as cm:
            self.R.capture_cfbd(2026, "k", fetch=fetch)
        self.assertEqual(str(cm.exception), "CFBD_advanced_BLOCKED:HTTPError:504")

    def test_conflicting_duplicate_team_fails(self):
        calls, fetch = self.fetcher(lambda c: [{"team": "Same", "v": c}])
        with self.assertRaises(self.R.Fail):
            self.R.capture_cfbd(2026, "k", fetch=fetch)

    def test_auth_error_never_splits(self):
        calls, fetch = self.fetcher(lambda c: [], whole_code=401)
        with self.assertRaises(self.R.Fail) as cm:
            self.R.capture_cfbd(2026, "k", fetch=fetch)
        self.assertEqual(str(cm.exception), "CFBD_advanced_BLOCKED:HTTPError:401")
        self.assertFalse(any("conference=" in c for c in calls))


class Replies(unittest.TestCase):
    ACC = {"request_id": "cbb-test-1", "sport": "CBB", "raw_request_sha256": "a" * 64,
           "normalized_input_sha256": "b" * 64, "counts": {"rows_in": 3, "rows_kept": 2, "rows_excluded": 1},
           "exclusions": [{"row": 3, "reason": "DUPLICATE"}]}

    def test_long_card_split_and_terminal_last(self):
        card = "\n".join(f"| row {i} | " + "x" * 200 for i in range(1000))
        bodies, _ = M.result_comments(self.ACC, 1, card, [], "sha", "1", True)
        self.assertGreater(len(bodies), 1)
        self.assertTrue(all(len(b) <= 65536 for b in bodies))
        self.assertEqual(sum("run-it:terminal" in b for b in bodies), 1)
        self.assertIn("run-it:terminal", bodies[-1])
        self.assertEqual(sum(b.count("| row ") for b in bodies), 1000)

    def test_multipart_says_done_only_on_final_part(self):
        # Re-review 3.
        card = "\n".join("x" * 300 for _ in range(600))
        bodies, _ = M.result_comments(self.ACC, 1, card, [], "sha", "1", True)
        self.assertGreater(len(bodies), 1)
        for b in bodies[:-1]:
            self.assertIn("PARTIAL", b.splitlines()[0])
            self.assertNotIn("DONE", b)
            self.assertNotIn("run-it:terminal", b)
        self.assertIn("DONE (final part", bodies[-1].splitlines()[0])

    def test_chunks_carry_attempt_and_manifest(self):
        # ChatGPT re-review P1-6: interrupted deliveries must be distinguishable from complete ones.
        card = "\n".join("x" * 300 for _ in range(600))
        bodies, s = M.result_comments(self.ACC, 2, card, [], "sha", "1", True)
        n = len(bodies)
        for i, b in enumerate(bodies, 1):
            self.assertIn(f"run-it:chunk:cbb-test-1:2:{i}/{n}", b)
        self.assertEqual((s["card_chunks"]["attempt"], s["card_chunks"]["count"]), (2, n))
        self.assertIn(s["card_chunks"]["sha256"][0], bodies[-1])

    def test_failure_retryable_vs_final(self):
        b, s = M.result_comments(self.ACC, 1, None, ["BLOCKED cbb: X_Y"], "sha", "1", False)
        self.assertIn("run-it:failed:cbb-test-1:1", b[0])
        self.assertEqual(s["status"], "FAILED")
        b, _ = M.result_comments(self.ACC, 3, None, [], "sha", "1", True)
        self.assertIn("run-it:terminal:cbb-test-1", b[0])

    def test_summary_has_exclusion_reasons(self):
        _, s = M.result_comments(self.ACC, 1, "card", [], "sha", "1", True)
        self.assertEqual(s["exclusion_reasons"], {"DUPLICATE": 1})


class Handle(unittest.TestCase):
    """Full request lifecycle with the runner and GitHub stubbed (no network)."""

    def run_handle(self, model_result, attempt=1):
        posted = []
        orig, orig_now = M.run_model, B.now_utc
        M.run_model = lambda acc, workdir, repo: model_result
        # Pin the launch-time clock to the fixture's NOW: with the wall clock these tests went red
        # once the fixture tip (2026-11-28T23:00Z) passed, and the launch freshness check said BLOCKED.
        B.now_utc = lambda: NOW
        try:
            parts = M.requests_in([cmt(block())])["cbb-test-1"]
            status = M.handle("cbb-test-1", parts, ("run", attempt), posted.append, NOW, Path("."), "sha", "9")
        finally:
            M.run_model, B.now_utc = orig, orig_now
        return status, posted

    def test_done(self):
        status, posted = self.run_handle(("| card |", []))
        self.assertEqual(status, "DONE")
        self.assertIn("run-it:accepted:cbb-test-1:1", posted[0])
        self.assertIn("run-it:terminal:cbb-test-1", posted[-1])
        st = M.queue_state([cmt(b, M.BOT) for b in posted])
        self.assertTrue(st["cbb-test-1"]["terminal"])

    def test_transient_failure_stays_retryable(self):
        status, posted = self.run_handle((None, ["RUNNER_EXIT_1"]))
        self.assertEqual(status, "FAILED")
        self.assertNotIn("run-it:terminal", posted[-1])

    def test_missing_key_is_final(self):
        _, posted = self.run_handle((None, ["BLOCK_SOURCE_KEY"]))
        self.assertIn("run-it:terminal", posted[-1])


REPO = Path(__file__).resolve().parents[1]


class RunnerContract(unittest.TestCase):
    """ChatGPT re-review P1-7: the exact commands the bridge launches must match the real runners."""

    def captured_cmds(self, acc):
        import os
        import subprocess
        import tempfile
        cmds = []

        class Done:
            returncode, stderr = 0, ""

        orig, orig_pf = subprocess.run, M.cfbd_preflight
        subprocess.run = lambda cmd, **kw: cmds.append(cmd) or Done()
        M.cfbd_preflight = lambda key: (None, {"http_status": 200, "remaining_calls": 900})
        env = dict(os.environ)
        os.environ.update({"CBBD_API_KEY": "x", "CFBD_API_KEY": "x", "GITHUB_RUN_ID": "1"})
        try:
            with tempfile.TemporaryDirectory() as d:
                (Path(d) / "models/cbb/lines").mkdir(parents=True)
                M.run_model(acc, Path(d), Path(d))
        finally:
            subprocess.run, M.cfbd_preflight = orig, orig_pf
            os.environ.clear()
            os.environ.update(env)
        return cmds

    def flags_in(self, path):
        import re
        return set(re.findall(r"[\"'](--[a-z][a-z0-9-]+)[\"']", (REPO / path).read_text()))

    def check(self, acc, runner):
        if not (REPO / runner).exists():
            self.skipTest(f"{runner} not in this checkout")
        known = self.flags_in(runner)
        for cmd in self.captured_cmds(acc):
            self.assertEqual(cmd[1], runner)
            used = {a for a in cmd if a.startswith("--")}
            self.assertTrue(used <= known, f"unknown flags {used - known}")

    def test_cbb_flags(self):
        _, acc = M.prepare(M.requests_in([cmt(block())])["cbb-test-1"], NOW)
        self.check(acc, "models/cbb/cbb_run_it.py")

    def test_cfb_flags(self):
        body = "```sportsedge-run-it\n" + json.dumps({
            "schema": B.SCHEMA, "request_id": "cfb-test-1", "sport": "CFB", "capture_source": "muse",
            "captured_utc": "2026-11-28T17:30:00Z", "lines_json": {"lines": [cfb_game()]}}) + "\n```"
        st, acc = M.prepare(M.requests_in([cmt(body)])["cfb-test-1"], NOW)
        self.assertEqual(st, "ok")
        self.check(acc, "models/cfb/cfb_run_it.py")


    def test_nfl_flags(self):
        """Every flag the bridge passes to the four NFL scripts exists in that script."""
        with tempfile.TemporaryDirectory() as d:
            sched = Path(d) / "private" / "nflwh" / "schedules"
            sched.mkdir(parents=True)
            ko = (datetime.now(timezone.utc) + timedelta(days=2)).strftime("%Y-%m-%d")
            (sched / "s.csv").write_text(f"home_team,away_team,gameday,gametime\nDET,TEN,{ko},13:00\n")
            text, _, _ = B.normalize_nfl(nfl_req()["games_csv"], nfl_req()["props_csv"], "2026-11-28T17:30:00Z", NOW)
            cmds, orig = [], M.subprocess.run
            done = type("Done", (), {"returncode": 0, "stderr": ""})
            M.subprocess.run = lambda cmd, **kw: cmds.append(cmd) or done
            try:
                M.run_model({"sport": "NFL", "input": text, "season": 2026, "week": 13, "hold_teams": "",
                             "exclusions": []}, Path(d), REPO)
            finally:
                M.subprocess.run = orig
        self.assertEqual([c[1] for c in cmds], ["research/nfl_warehouse/warehouse.py", "research/nfl_drive_sim/d2_board.py",
                                                "research/nfl_usage_props/cli.py", "research/nfl_experimental_card/render.py"])
        for c in cmds:
            self.assertLessEqual({a for a in c if a.startswith("--")}, self.flags_in(c[1]), c[1])


class MainCli(unittest.TestCase):
    """main() end to end with GitHub and the runner mocked: event, lost event + scan, replay."""

    def run_main(self, mode, comments, event=None, posted=None):
        import os
        import tempfile
        posted = [] if posted is None else posted
        saved = (M.gh_comments, M.gh_post, M.run_model, B.now_utc, dict(os.environ))
        M.gh_comments = lambda slug, issue: comments + [dict(cmt(b, M.BOT), id=900 + i) for i, b in enumerate(posted)]
        M.gh_post = lambda slug, issue, body: posted.append(body)
        M.run_model = lambda acc, w, r: ("| card |", [])
        B.now_utc = lambda: NOW
        os.environ.update({"GITHUB_REPOSITORY": "o/r", "RUN_IT_QUEUE_ISSUE": "583", "GITHUB_RUN_ID": "5"})
        try:
            if event is not None:
                with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
                    json.dump(event, f)
                os.environ["GITHUB_EVENT_PATH"] = f.name
            M.main(["x", mode])
        finally:
            M.gh_comments, M.gh_post, M.run_model, B.now_utc = saved[:4]
            os.environ.clear()
            os.environ.update(saved[4])
        return posted

    def test_event_runs_once(self):
        c = dict(cmt(block()), id=1)
        posted = self.run_main("event", [c], {"issue": {"number": 583}, "comment": c})
        self.assertIn("ACCEPTED", posted[0])
        self.assertIn("run-it:terminal:cbb-test-1", posted[-1])

    def test_nfl_request_reaches_the_runner(self):
        """normalize_nfl's counts had no rows_kept, so handle() died on every NFL request."""
        c = dict(cmt(nfl_block()), id=1)
        posted = self.run_main("event", [c], {"issue": {"number": 583}, "comment": c})
        self.assertIn("rows in 2, kept 2, excluded 0", posted[0])
        self.assertIn("run-it:terminal:nfl-test-1", posted[-1])

    def test_one_crashing_request_does_not_starve_the_rest_of_the_queue(self):
        bad, good = dict(cmt(block(request_id="cbb-aaa-1")), id=1), dict(cmt(block()), id=2)
        orig = M.handle
        def handle(rid, *a, **k):
            if rid == "cbb-aaa-1":
                raise KeyError("secret detail")
            return orig(rid, *a, **k)
        M.handle, posted = handle, []
        try:
            with self.assertRaises(SystemExit) as e:
                self.run_main("scan", [bad, good], posted=posted)
        finally:
            M.handle = orig
        self.assertIn("run-it:terminal:cbb-test-1", posted[-1])
        self.assertNotIn("secret detail", str(e.exception))     # the public log names the type only
        self.assertIn("KeyError", str(e.exception))

    def test_lost_event_recovered_by_scan_then_replay_is_noop(self):
        c = dict(cmt(block()), id=1)
        first = self.run_main("scan", [c])
        self.assertIn("run-it:terminal:cbb-test-1", first[-1])
        bots = [dict(cmt(b, M.BOT), id=50 + i) for i, b in enumerate(first)]
        self.assertEqual(self.run_main("scan", [c] + bots), [])
        self.assertEqual(self.run_main("event", [c] + bots, {"issue": {"number": 583}, "comment": c}), [])

    def test_other_issue_ignored(self):
        c = dict(cmt(block()), id=1)
        self.assertEqual(self.run_main("event", [c], {"issue": {"number": 57}, "comment": c}), [])

    def test_malformed_event_gets_one_receipt(self):
        c = dict(cmt("```sportsedge-run-it\n{bad\n```"), id=3)
        posted = self.run_main("event", [c], {"issue": {"number": 583}, "comment": c})
        self.assertEqual(len(posted), 1)
        self.assertIn("run-it:receipt:c3", posted[0])
        bots = [dict(cmt(posted[0], M.BOT), id=60)]
        self.assertEqual(self.run_main("scan", [c] + bots), [])


if __name__ == "__main__":
    unittest.main()
