"""Hostile inputs for the CFB RUN IT runner and the CFB paper-card pricer: duplicate games, future
timestamps, NaN/Infinity, stale capture, conflicting lines. Every case must fail closed, never
crash and never depend on input order. SYNTHETIC fixtures only."""
import copy, datetime as dt, json, os, sys, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cfb_paper_card as P          # noqa: E402
import cfb_run_it as R              # noqa: E402
import test_cfb_run_it as F         # noqa: E402  (fixture capture + intake)

NOW = dt.datetime(2026, 11, 21, 17, tzinfo=dt.timezone.utc)
UTC = dt.timezone.utc


def go(intake, now="2026-11-21T17:00:00+00:00", cap=None):
    cap = cap or F.fixture()
    return R.run(intake, cap, dt.datetime.fromisoformat(now), lambda *_: cap["_weather"])


class NonFinitePrices(unittest.TestCase):
    def test_infinite_price_is_refused_not_a_crash(self):
        """Regression: json.loads accepts Infinity; int(inf) raised OverflowError out of quote_sanity."""
        for v in (float("inf"), float("-inf"), float("nan")):
            self.assertEqual(R.quote_sanity(v, -110), "INVALID_PRICE: quote price not valid American odds")
            self.assertEqual(R.quote_sanity(-110, v), "INVALID_PRICE: quote price not valid American odds")

    def test_intake_with_json_infinity_withholds_that_market_only(self):
        intake = json.loads(json.dumps(F.INTAKE).replace('"spreadHomeOdds": -110', '"spreadHomeOdds": Infinity'))
        card, _, withheld, _ = go(intake)
        reasons = " | ".join(f"{a}: {b}" for a, b in withheld)
        self.assertIn("INVALID_PRICE", reasons)
        self.assertFalse([r for r in card if "Spread" in r["market"] and r["game"].startswith("UCLA")])

    def test_nan_line_is_not_a_quote(self):
        row = {"cfbd_game_id": 1, "market": "TOTAL", "book": "DraftKings", "over_price": -110, "under_price": -110,
               "line": float("nan"), "captured_utc": "2026-11-21T15:00:00Z"}
        with self.assertRaises(P.QuoteRefused):
            P._quote(row, source="op", source_sha256="0" * 64)


class DuplicateGames(unittest.TestCase):
    def g(self, i, h, a, d="2026-09-20T19:00:00Z"):
        return {"id": i, "homeTeam": h, "awayTeam": a, "completed": True, "startDate": d}

    def test_one_game_under_two_ids_withholds_both_teams(self):
        """Regression: the same A-B game under two ids counted 2 games for each team in the runner."""
        base = [self.g(10, "A", "C", "2026-09-06T19:00:00Z"), self.g(11, "B", "D", "2026-09-06T19:00:00Z")]
        for twin in (self.g(2, "A", "B"), self.g(2, "B", "A")):
            self.assertEqual(R.duplicate_matchup_teams(base + [self.g(1, "A", "B"), twin], NOW), {"A", "B"})
        self.assertEqual(R.duplicate_matchup_teams(base + [self.g(1, "A", "B"), self.g(1, "A", "B")], NOW), set())

    def test_runner_withholds_a_team_with_a_twin_final(self):
        cap = F.fixture()
        twin = next(g for g in cap["games"] if g.get("completed") and g["homeTeam"] == "UCLA")
        cap["games"].append(dict(twin, id=777))
        _, projs, withheld, _ = go(F.INTAKE, cap=cap)
        self.assertEqual(projs, [])
        self.assertTrue(any("UCLA: games played unknown" in b for _, b in withheld))

    def test_rematch_weeks_apart_still_counts(self):
        games = [self.g(1, "A", "B"), self.g(2, "B", "A", "2026-11-28T19:00:00Z")]
        now = dt.datetime(2026, 12, 1, tzinfo=UTC)
        self.assertEqual(R.duplicate_matchup_teams(games, now), set())
        self.assertEqual(R.games_played(games, now), {"A": 2, "B": 2})

    def test_duplicate_intake_line_for_one_game_withholds_it(self):
        intake = copy.deepcopy(F.INTAKE); intake["lines"].append(dict(intake["lines"][0], spread=7.5))
        card, _, withheld, _ = go(intake)
        self.assertTrue(any("DUPLICATE_INTAKE_GAME" in b for _, b in withheld))
        self.assertFalse([r for r in card if r["game"].startswith("UCLA")])


class FutureAndStale(unittest.TestCase):
    def test_completed_game_after_run_time_refuses_the_capture(self):
        cap = F.fixture()
        cap["games"].append({"id": 999, "homeTeam": "UCLA", "awayTeam": "Filler", "completed": True,
                             "startDate": "2026-11-22T18:00:00Z"})
        with self.assertRaises(R.Fail):
            go(F.INTAKE, cap=cap)

    def test_quote_after_freeze_or_kickoff_is_not_eligible(self):
        q = lambda cap: {"cfbd_game_id": 1, "book": "DraftKings", "market": "TOTAL", "line": 45.5, "price_a": -110,
                         "price_b": -110, "captured_utc": cap}
        fz, ko = dt.datetime(2026, 11, 21, 16, tzinfo=UTC), dt.datetime(2026, 11, 21, 20, tzinfo=UTC)
        self.assertEqual(P.eligible_quotes([q("2026-11-21T16:00:01Z")], 1, ko, fz), [])
        self.assertEqual(P.eligible_quotes([q("2026-11-21T15:00:00Z")], 1, dt.datetime(2026, 11, 21, 15, tzinfo=UTC),
                                           fz), [])

    def test_capture_fetched_at_or_after_cutoff_is_post_cutoff(self):
        self.assertEqual(R._capture_vintage("2026-11-21T17:00:00Z", NOW)[0], "POST_CUTOFF")
        self.assertEqual(R._capture_vintage("2026-11-21T16:59:00Z", NOW)[0], "OK")


class ConflictingLines(unittest.TestCase):
    fz, ko = dt.datetime(2026, 11, 21, 16, tzinfo=UTC), dt.datetime(2026, 11, 21, 20, tzinfo=UTC)

    def q(self, line, cap="2026-11-21T15:00:00Z", pa=-110):
        return {"cfbd_game_id": 1, "book": "DraftKings", "market": "TOTAL", "line": line, "price_a": pa,
                "price_b": -110, "captured_utc": cap}

    def test_two_quotes_at_one_instant_withhold_the_slot_in_any_order(self):
        """Regression: the first of two same-instant conflicting quotes used to win (order dependent)."""
        for rows in ([self.q(45.5), self.q(52.5)], [self.q(52.5), self.q(45.5)], [self.q(45.5), self.q(45.5, pa=-130)]):
            self.assertEqual(P.eligible_quotes(rows, 1, self.ko, self.fz), [])

    def test_identical_copies_and_later_updates_still_price(self):
        self.assertEqual(len(P.eligible_quotes([self.q(45.5), self.q(45.5)], 1, self.ko, self.fz)), 1)
        later = P.eligible_quotes([self.q(45.5), self.q(52.5), self.q(47.5, cap="2026-11-21T15:30:00Z")], 1, self.ko, self.fz)
        self.assertEqual([x["line"] for x in later], [47.5])


if __name__ == "__main__":
    unittest.main()
