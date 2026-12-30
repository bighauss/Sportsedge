"""Screenshot-board binding fixes (SYNTHETIC fixtures; PAPER / 0u; not predictive validation).

1. bind_screenshot_events: a screenshot board carries no DK event id. A game's rows are bound to one
   audited SCREENSHOT- key only when the board says source=screenshot, gives the tip, has exactly one
   SPREAD, TOTAL, TT_HOME and TT_AWAY for the game, and DK's own team totals agree with DK's spread
   and total. A DK event id is never invented.
2. align_neutral_sides: on a game both providers call neutral, a board whose home/away designation is
   reversed is re-expressed exactly in CBBD orientation (spread sign flips with prices, ML prices swap,
   TT_HOME <-> TT_AWAY). Totals keep the existing align_neutral_totals path.
3. resolve_cbbd_neutral: CBBD's neutral=False is corrected only when ESPN says neutral AND CBBD itself
   marks another game at the same venue on the same Central-time day neutral.
"""
import copy, sys, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parents[1]))
import cbb_run_it as R
import test_cbb_run_it as T
import cbbd_paper_synthetic as S


def row(market, line, pa="-110", pb="-110", home="Synthetic 1", away="Synthetic 2", **kw):
    return {"sport": "CBB", "home": home, "away": away, "period": "FG", "market": market, "line": line,
            "price_a": pa, "price_b": pb, "tip_utc": S.TIP, "source": "screenshot", **kw}


def game(home="Synthetic 1", away="Synthetic 2", spread="-5.5", total="147.5", tth="76.5", tta="71.5", **kw):
    return [row("SPREAD", spread, "-105", "-115", home, away, **kw),
            row("TOTAL", total, "-114", "-106", home, away, **kw),
            row("ML", "", "-222", "+181", home, away, **kw),
            row("TT_HOME", tth, "-115", "-115", home, away, **kw),
            row("TT_AWAY", tta, "-110", "-120", home, away, **kw)]


class ScreenshotBinding(unittest.TestCase):
    def test_consistent_game_gets_one_audited_screenshot_key(self):
        board = game()
        before = copy.deepcopy(board)
        out, audit = R.bind_screenshot_events(board)
        self.assertEqual(board, before)
        keys = {R.board_event_id(b) for b in out}
        self.assertEqual(len(keys), 1)
        self.assertTrue(next(iter(keys)).startswith("SCREENSHOT-"))
        self.assertEqual([a["status"] for a in audit], ["BOUND"])

    def test_team_totals_that_disagree_with_spread_or_total_are_not_bound(self):
        for kw in ({"tth": "80.5"}, {"total": "152.5"}, {"spread": "-12.5"}):
            with self.subTest(**kw):
                out, audit = R.bind_screenshot_events(game(**kw))
                self.assertTrue(all(R.board_event_id(b) is None for b in out))
                self.assertTrue(audit[0]["status"].startswith("NOT_BOUND:TT_INCONSISTENT"))

    def test_missing_or_duplicate_market_is_not_bound(self):
        g = game()
        for board, why in ((g[:4], "MISSING_TT_AWAY"), (g + [dict(g[0])], "DUPLICATE_SPREAD")):
            with self.subTest(why=why):
                out, audit = R.bind_screenshot_events(board)
                self.assertTrue(all(R.board_event_id(b) is None for b in out))
                self.assertEqual(audit[0]["status"], "NOT_BOUND:" + why)

    def test_requires_screenshot_source_and_tip_and_never_overrides_a_real_id(self):
        for board in ([dict(b, source="") for b in game()], [dict(b, tip_utc="") for b in game()]):
            out, _ = R.bind_screenshot_events(board)
            self.assertTrue(all(R.board_event_id(b) is None for b in out))
        real = [dict(b, dk_event_id="35083406") for b in game()]
        self.assertEqual(R.bind_screenshot_events(real)[0], real)

    def test_bound_team_totals_are_priced_end_to_end(self):
        with __import__("tempfile").TemporaryDirectory() as d:
            _, _, extra = T.run(d, board_rows=game(), totals_order_verified=True)
        kinds = sorted(m["kind"] for m in extra["ladders"])
        self.assertEqual(kinds, ["team_total_away", "team_total_home"])
        self.assertEqual(extra["screenshot_bindings"][0]["status"], "BOUND")


class NeutralSides(unittest.TestCase):
    def slate(self):
        return R.slate(T.provider()[0], T.NOW.date(), T.NOW, S.SEASON)

    def test_reversed_designation_on_confirmed_neutral_is_reexpressed_exactly(self):
        s = self.slate()
        reg, _ = R.registry(s, T.espn(), "a" * 64, T.OBS)
        # CBBD: 9002 home Synthetic 3, away Synthetic 4, neutral. Board lists Synthetic 3 as AWAY.
        rev = dict(home="Synthetic 4", away="Synthetic 3", dk_event_id="E1")
        board = [row("SPREAD", "-3.5", "-120", "+100", **rev), row("ML", "", "-160", "+135", **rev),
                 row("TT_HOME", "72.5", "-115", "-105", **rev), row("TT_AWAY", "68.5", "-110", "-110", **rev)]
        before = copy.deepcopy(board)
        out, audit = R.align_neutral_sides(board, s, reg, T.NOW)
        self.assertEqual(board, before)
        sp, ml, th, ta = out
        self.assertEqual((sp["home"], sp["away"], sp["line"], sp["price_a"], sp["price_b"]),
                         ("Synthetic 3", "Synthetic 4", "3.5", "+100", "-120"))
        self.assertEqual((ml["price_a"], ml["price_b"]), ("+135", "-160"))
        self.assertEqual((th["market"], th["line"], th["price_a"]), ("TT_AWAY", "72.5", "-115"))
        self.assertEqual((ta["market"], ta["line"], ta["price_a"]), ("TT_HOME", "68.5", "-110"))
        self.assertEqual({a["game_id"] for a in audit}, {"9002"})
        q, _ = R.board_quotes(out, s, T.OBS)
        self.assertEqual(sorted(x["market"] for x in q), ["moneyline", "spread"])

    def test_non_neutral_or_unidentified_games_are_untouched(self):
        s = self.slate()
        reg, _ = R.registry(s, T.espn(), "a" * 64, T.OBS)
        nonneutral = [row("SPREAD", "-3.5", home="Synthetic 2", away="Synthetic 1", dk_event_id="E1")]
        no_id = [row("SPREAD", "-3.5", home="Synthetic 4", away="Synthetic 3")]
        for board in (nonneutral, no_id):
            out, audit = R.align_neutral_sides(board, s, reg, T.NOW)
            self.assertEqual((out, audit), (board, []))


class NeutralResolution(unittest.TestCase):
    def games(self, other_neutral=True):
        games = copy.deepcopy(T.provider()[0])
        for g in games:
            if g["id"] in (9001, 9002):
                g.update(venue="Arena X", city="Henderson", state="NV")
        next(g for g in games if g["id"] == 9002)["neutralSite"] = other_neutral
        return games

    def test_cbbd_false_flips_only_with_espn_and_same_venue_day_evidence(self):
        games = self.games()
        s = R.slate(games, T.NOW.date(), T.NOW, S.SEASON)
        reg, _ = R.registry(s, T.espn({"9001": "1"}), "a" * 64, T.OBS)
        out, audit = R.resolve_cbbd_neutral(s, games, reg)
        self.assertEqual(next(r for r in out if r["game_id"] == "9001")["neutral"], "1")
        self.assertEqual([a["game_id"] for a in audit], ["9001"])

    def test_no_flip_without_espn_or_without_a_neutral_venue_mate(self):
        for games, espn in ((self.games(), T.espn()), (self.games(other_neutral=False), T.espn({"9001": "1"}))):
            s = R.slate(games, T.NOW.date(), T.NOW, S.SEASON)
            reg, _ = R.registry(s, espn, "a" * 64, T.OBS)
            out, audit = R.resolve_cbbd_neutral(s, games, reg)
            self.assertEqual(next(r for r in out if r["game_id"] == "9001")["neutral"], "0")
            self.assertEqual(audit, [])


class NonfiniteScreenshotLines(unittest.TestCase):
    """Audit #687 comment 8221765031: NaN/inf source lines must not be bound (fail closed)."""
    NONFINITE = ("nan", "NaN", "-nan", "inf", "-inf", "Infinity", float("nan"), float("inf"))

    def test_each_nonfinite_source_line_is_not_bound(self):
        for field in ("spread", "total", "tth", "tta"):
            for bad in self.NONFINITE:
                with self.subTest(field=field, line=bad):
                    board = game(**{field: bad})
                    out, audit = R.bind_screenshot_events(board)
                    self.assertTrue(all(R.board_event_id(b) is None for b in out))
                    self.assertEqual(audit[0]["status"], "NOT_BOUND:LINE_NONFINITE")
                    self.assertIsNone(audit[0]["key"])

    def test_cancelling_infinities_are_not_bound(self):
        for kw in ({ "spread": "inf", "total": "inf", "tth": "inf", "tta": "inf"},
                   {"spread": "-inf", "tth": "inf", "tta": "inf"},
                   {"total": "inf", "tth": "inf", "tta": "inf"}):
            with self.subTest(**kw):
                out, audit = R.bind_screenshot_events(game(**kw))
                self.assertTrue(all(R.board_event_id(b) is None for b in out))
                self.assertEqual(audit[0]["status"], "NOT_BOUND:LINE_NONFINITE")

    def test_finite_controls_still_bind_and_unrelated_valid_game_is_kept(self):
        out, audit = R.bind_screenshot_events(game())
        self.assertEqual(audit[0]["status"], "BOUND")
        bad = game(home="Synthetic 4", away="Synthetic 3", spread="nan")
        good = game()
        out, audit = R.bind_screenshot_events(bad + good)
        status = {a["game"]: a["status"] for a in audit}
        self.assertEqual(status["Synthetic 3 @ Synthetic 4"], "NOT_BOUND:LINE_NONFINITE")
        self.assertEqual(status["Synthetic 2 @ Synthetic 1"], "BOUND")
        for b in out:
            if b["home"] == "Synthetic 1":
                self.assertTrue(R.board_event_id(b).startswith("SCREENSHOT-"))
            else:
                self.assertIsNone(R.board_event_id(b))

    def test_reversed_neutral_game_with_nonfinite_line_does_not_admit_its_ml(self):
        def board(spread):
            rows = game(home="Synthetic 4", away="Synthetic 3", spread=spread)
            for x in rows:
                if x["market"] == "ML":
                    x["price_a"], x["price_b"] = "-150", "+130"
            return rows
        def ml_status(spread):
            with __import__("tempfile").TemporaryDirectory() as d:
                card, _, extra = T.run(d, board_rows=board(spread), totals_order_verified=True)
            g = next(r for r in card["rows"] if r["game_id"] == "9002")
            ml = next(m for m in g["markets"] if m["market"] == "moneyline")
            return extra, ml["status"]
        extra, status = ml_status("-5.5")
        self.assertEqual(extra["screenshot_bindings"][0]["status"], "BOUND")
        self.assertEqual(status, "PRICED_PAPER")          # finite control: reversal admits the ML
        for bad in ("nan", "inf"):
            with self.subTest(line=bad):
                extra, status = ml_status(bad)
                self.assertEqual(extra["screenshot_bindings"][0]["status"], "NOT_BOUND:LINE_NONFINITE")
                self.assertEqual(extra["neutral_side_realignments"], [])
                self.assertNotEqual(status, "PRICED_PAPER")


if __name__ == "__main__":
    unittest.main()
