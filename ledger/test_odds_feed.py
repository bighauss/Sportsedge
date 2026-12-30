"""Invented prices, in the shape of the provider's documented examples."""
import json, os, sys, tempfile, unittest
from unittest import mock
from contextlib import redirect_stdout
from datetime import datetime, timezone
from io import StringIO

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import book_check as K  # noqa: E402
import odds_feed as F  # noqa: E402

NOW = datetime(2027, 1, 1, 18, 5, tzinfo=timezone.utc)
SEEN = "2027-01-01T18:00:00Z"


def out(name, price, point=None, who=None):
    return {k: v for k, v in dict(name=name, price=price, point=point, description=who).items() if v is not None}


def market(key, *outcomes, seen=SEEN):
    return dict(key=key, last_update=seen, outcomes=list(outcomes))


def event(books, home="Red Hawks", away="Blue Jays", sport="basketball_ncaab"):
    return dict(id="e1", sport_key=sport, commence_time="2027-01-02T00:00:00Z", home_team=home, away_team=away,
                bookmakers=[dict(key=k, title=k, markets=v) for k, v in books.items()])


def spread(h, a, line=3.5, key="spreads"):
    return market(key, out("Blue Jays", a, -line), out("Red Hawks", h, line))


def board(dk, other, names=("fanduel", "betmgm", "bovada"), **k):
    return event({"draftkings": dk, **{n: other for n in names}}, **k)


def answers(ev):
    dk, others, left = F.rows([ev], "x.json")
    return K.check(dk, others, NOW)[0], left


class Feed(unittest.TestCase):
    def test_a_better_draftkings_price_is_found_and_the_right_side_gets_it(self):
        r, left = answers(board([spread(108, -130)], [spread(-110, -110)]))
        self.assertEqual({x["bet"]: x["status"] for x in r}, {"Red Hawks +3.5": "CANDIDATE", "Blue Jays -3.5": "NO_EDGE"})
        self.assertEqual((r[0]["price"], r[0]["books"], left), ("108", 3, []))

    def test_every_kind_of_market_pairs_up(self):
        two = lambda key, line, who=None, a="Over", b="Under": market(key, out(b, -110, line, who), out(a, -110, line, who))
        ms = [market("h2h", out("Blue Jays", -110), out("Red Hawks", -110)), spread(-110, -110), two("totals", 140.5), two("totals_h1", 66.5),
              two("team_totals", 71.5, "Red Hawks"), two("player_points", 12.5, "A. Smith"), two("player_anytime_td", None, "B. Jones", "Yes", "No")]
        r, left = answers(board(ms, ms))
        self.assertEqual((len(r), left, {x["status"] for x in r}), (14, [], {"NO_EDGE"}))
        self.assertIn("Red Hawks Over 71.5", [x["bet"] for x in r]); self.assertIn("1H Total", {x["market"] for x in r})

    def test_a_first_half_line_never_matches_a_full_game_line(self):
        r, _ = answers(board([spread(108, -130)], [spread(-110, -110, key="spreads_h1")]))
        self.assertEqual({x["status"] for x in r}, {"NO_PRICE"})

    def test_an_alternate_line_is_never_admitted_even_when_it_repeats_the_main_line(self):
        # Owner rule: NO ALTS. An alternate market is left out by name, never read as the main line.
        alt = market("alternate_spreads", *spread(-110, -110)["outcomes"], *spread(150, -180, 1.5)["outcomes"])
        r, left = answers(board([spread(108, -130), market("alternate_spreads", *spread(108, -130)["outcomes"])], [alt]))
        self.assertEqual((len(r), {x["status"] for x in r}), (2, {"NO_PRICE"}))
        self.assertEqual(len(left), 4)
        self.assertTrue(all("NO_ALTS" in why for _, why in left), left)
        r, left = answers(board([spread(108, -130)], [spread(-110, -110)]))
        self.assertEqual((len(r), r[0]["status"], left), (2, "CANDIDATE", []))

    def test_opposite_signs_are_two_different_lines(self):
        m = market("spreads", *spread(-110, -110, 3.5)["outcomes"], *spread(-400, 300, -3.5)["outcomes"])
        dk, _, left = F.rows([event({"draftkings": [m]})], "x")
        self.assertEqual(sorted((r["side_a"], r["line_a"], r["line_b"], r["price_a"]) for r in dk),
                         [("Red Hawks", "+3.5", "-3.5", "-110"), ("Red Hawks", "-3.5", "+3.5", "-400")])
        self.assertEqual(left, [])

    def test_alternate_markets_are_left_out_by_name(self):
        for key in ("alternate_spreads", "alternate_totals", "alternate_team_totals_h1", "player_points_alternate"):
            dk, others, left = F.rows([event({"draftkings": [market(key, *spread(-110, -110)["outcomes"])],
                                             "fanduel": [market(key, *spread(-110, -110)["outcomes"])]})], "x")
            self.assertEqual((dk, others, [w for _, w in left]), ([], [], ["NO_ALTS: alternate lines are never admitted (owner rule)"] * 2), key)

    def test_touchdown_price_with_no_other_side(self):
        dk, _, _ = F.rows([event({"draftkings": [market("player_anytime_td", out("Yes", 340, who="B. Jones"))]}, sport="americanfootball_nfl")], "x")
        self.assertEqual((dk[0]["side_a"], dk[0]["price_b"], dk[0]["market"]), ("B. Jones Yes", "NOT_OFFERED", "Anytime TD"))

    def test_two_players_on_the_same_line_are_never_mixed(self):
        m = market("player_points", out("Over", -120, 12.5, "A. Smith"), out("Under", 100, 12.5, "B. Jones"), out("Over", -140, 12.5, "B. Jones"), out("Under", -102, 12.5, "A. Smith"))
        dk, _, left = F.rows([event({"draftkings": [m]})], "x")
        self.assertEqual(([(r["side_a"], r["price_a"], r["side_b"], r["price_b"]) for r in dk], left),
                         ([("A. Smith Over", "-120", "A. Smith Under", "-102"), ("B. Jones Over", "-140", "B. Jones Under", "100")], []))

    def test_owner_exclusions_hold_under_the_providers_names(self):
        for name in ("Northern Illinois Huskies", "Illinois State Redbirds", "Loyola (Chi) Ramblers", "Northwestern Wildcats"):
            ms = lambda h, a: [market("h2h", out(name, a), out("Red Hawks", h))]
            r, _ = answers(board(ms(108, -130), ms(-110, -110), away=name))
            self.assertEqual({x["reason"] for x in r}, {K.SCOPE.EXCLUSION_REASON}, name)
        for name, sport, n in (("Illinois Newname Bears", "basketball_ncaab", 0), ("Tennessee Volunteers", "basketball_ncaab", 1),
                               ("Chicago Bears", "americanfootball_nfl", 1), ("Tennessee Tech Golden Eagles", "basketball_ncaab", 1),
                               ("Northwestern St Demons", "basketball_ncaab", 1)):
            dk, _, left = F.rows([board([market("h2h", out(name, -110), out("Red Hawks", -110))], [], away=name, sport=sport)], "x")
            self.assertEqual((len(dk), len(left)), (n, 1 - n), name)
            self.assertFalse(dk and any(K.SCOPE.excluded(t) for t in dk[0]["game"].split(" @ ")), name)

    def test_bad_markets_are_named_not_dropped(self):
        ms = [market("h2h_3_way", out("Draw", 900)), market("h2h", out("Draw", 900)), dict(spread(1, 1), last_update=None),
              market("totals", out("Over", -110)), market("totals", out("Over", -110, 5), out("Over", -115, 5))]
        dk, _, left = F.rows([event({"draftkings": ms})], "x")
        self.assertEqual((dk, [w for _, w in left]), ([], ["MARKET_NOT_SUPPORTED", "SIDES_NOT_RECOGNIZED", "NO_TIME_SEEN", "SIDES_NOT_RECOGNIZED", "SAME_SIDE_TWICE"]))
        self.assertEqual(len(F.rows([event({}, sport="baseball_mlb")], "x")[2]), 1)

    def test_reads_a_saved_file(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json") as f, redirect_stdout(StringIO()) as s:
            json.dump([board([spread(108, -130)], [spread(-110, -110)])], f); f.flush()
            self.assertEqual(F.main([f.name]), 0)
        self.assertIn("PAPER / 0u", s.getvalue())

    def test_fetch_saves_the_original_and_stays_in_budget(self):
        ev = board([spread(108, -130)], [spread(-110, -110)])
        def fetch(*a, **k):
            return F.fetch(*a, **k, owner_request="run it")

        body, calls = json.dumps([ev]).encode(), []

        def service(remaining=438, used=62, last=3):
            def get(path, params, key):
                calls.append((path, params))
                answer = json.dumps(dict(ev, id="abc123")).encode() if "/events/abc123/" in path else body
                return answer, dict(remaining=remaining, used=used, last=last if params else 0)
            return get
        env = mock.patch.dict(os.environ, {"ODDS_API_KEY": "test-only-key", "GITHUB_ACTIONS": "false"})
        env.start(); self.addCleanup(env.stop)
        with tempfile.TemporaryDirectory() as d, redirect_stdout(StringIO()):
            self.assertEqual(F.main(["--fetch", "CBB", d + "/a", "--owner-says", "run it"], get=service()), 0)
            saved = sorted(n for n in os.listdir(d + "/a") if not n.endswith(".board.json")); self.assertEqual(len(saved), 1)
            self.assertEqual(len(os.listdir(d + "/a")), 2)
            with open(f"{d}/a/{saved[0]}", "rb") as f:
                self.assertEqual(f.read(), body)
            self.assertEqual(os.stat(f"{d}/a/{saved[0]}").st_mode & 0o777, 0o600)
            self.assertEqual((calls[1][0], calls[1][1]["markets"]), ("/sports/basketball_ncaab/odds", "h2h,spreads,totals"))
            self.assertLessEqual(len(calls[1][1]["bookmakers"].split(",")), 10)    # more would double the cost
            for sport, n in (("CFB", 7), ("NFL", 13)):    # no college player props, and no alternates (NO ALTS)
                calls.clear(); fetch(sport, f"{d}/{sport}", "abc123", get=service())
                self.assertEqual((len(calls[1][1]["markets"].split(",")), calls[1][0].endswith("/events/abc123/odds")), (n, True))
            for bad in (dict(remaining=102), dict(used=398), dict(remaining=None)):
                calls.clear()
                with self.assertRaises(F.QuotaStop):
                    fetch("CBB", d + "/b", get=service(**bad))
                self.assertEqual([c[1] for c in calls], [None])    # stopped before the paid call
            with self.assertRaisesRegex(F.QuotaStop, "saved in"):
                fetch("CBB", d + "/c", get=service(last=9))
            calls.clear()
            with self.assertRaisesRegex(ValueError, "OUTSIDE_PUBLIC_REPO"):
                fetch("CBB", os.path.dirname(os.path.abspath(F.__file__)), get=service())
            with self.assertRaisesRegex(ValueError, "GAME_ID"):
                fetch("CBB", d, "../x", get=service())
            self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
