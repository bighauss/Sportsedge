"""Hostile inputs for the CBB RUN IT runner and card pricer: duplicate games, future timestamps,
NaN, stale ratings, conflicting lines. Every case must fail closed. SYNTHETIC fixtures only."""
import copy, sys, tempfile, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parents[1]))
import cbb_run_it as R                     # noqa: E402
import cbbd_paper_card as PC               # noqa: E402
import cbbd_paper_synthetic as S           # noqa: E402
import test_cbb_run_it as T                # noqa: E402  (synthetic provider fixtures)
from cbbd_native_score_model import utc    # noqa: E402

FREEZE = utc("2026-11-21T15:00:00Z", "f")
Q = {"game_id": "9001", "market": "total", "book": "DraftKings", "line": 140.5, "price_a": -110,
     "price_b": -110, "captured_utc": "2026-11-21T14:30:00Z"}


class DuplicateGames(unittest.TestCase):
    def test_same_final_under_two_ids_is_quarantined(self):
        """Regression: one game recorded under two CBBD ids used to count twice in pace/HCA/SD."""
        games, boxes = T.provider()
        g0 = next(g for g in games if g["status"] == "final")
        twin = dict(g0, id=8_000_001)
        twin_boxes = [dict(b, gameId=twin["id"]) for b in boxes if b["gameId"] == g0["id"]]
        pg, c = R.prior_games(games + [twin], boxes + twin_boxes, T.OBS, S.SEASON)
        self.assertEqual(c["duplicate_matchup"], 2)
        self.assertNotIn(str(g0["id"]), {r["game_id"] for r in pg})
        self.assertNotIn(str(twin["id"]), {r["game_id"] for r in pg})
        # home/away swapped under the second id is the same game too
        swapped = dict(twin, homeTeamId=g0["awayTeamId"], awayTeamId=g0["homeTeamId"])
        _, c2 = R.prior_games(games + [swapped], boxes + twin_boxes, T.OBS, S.SEASON)
        self.assertEqual(c2["duplicate_matchup"], 2)

    def test_rematch_days_apart_is_not_a_duplicate(self):
        games, boxes = T.provider()
        g0 = next(g for g in games if g["status"] == "final")
        tip = R.parse_z(g0["startDate"])
        later = R.utcz(tip.replace(day=tip.day + 2)) if tip.day < 27 else R.utcz(tip.replace(day=tip.day - 2))
        rematch = dict(g0, id=8_000_002, startDate=later)
        rb = [dict(b, gameId=rematch["id"]) for b in boxes if b["gameId"] == g0["id"]]
        pg, c = R.prior_games(games + [rematch], boxes + rb, T.OBS, S.SEASON)
        self.assertEqual(c["duplicate_matchup"], 0)
        self.assertIn(str(rematch["id"]), {r["game_id"] for r in pg})

    def test_duplicate_id_quarantines_every_copy(self):
        games, boxes = T.provider()
        g0 = next(g for g in games if g["status"] == "final")
        pg, c = R.prior_games(games + [dict(g0)], boxes, T.OBS, S.SEASON)
        self.assertEqual(c["duplicate_game_id"], 2)
        self.assertNotIn(str(g0["id"]), {r["game_id"] for r in pg})


class FutureTimestamps(unittest.TestCase):
    def test_final_tipping_after_observation_is_not_prior(self):
        games, boxes = T.provider()
        g0 = next(g for g in games if g["status"] == "final")
        g0["startDate"] = "2026-11-21T14:30:00Z"            # after OBS 14:00Z
        pg, _ = R.prior_games(games, boxes, T.OBS, S.SEASON)
        self.assertNotIn(str(g0["id"]), {r["game_id"] for r in pg})

    def test_quote_captured_after_freeze_rejected(self):
        _, census = PC.select_quotes([(dict(Q, captured_utc="2026-11-21T15:00:01Z"), "OP")], FREEZE, max_age_hours=24)
        self.assertEqual(census, {"rejected:QUOTE_CAPTURED_AFTER_FREEZE": 1})


class NonFinite(unittest.TestCase):
    def test_nan_possessions_never_reach_the_model(self):
        games, boxes = T.provider()
        g0 = next(g for g in games if g["status"] == "final")
        bad = [dict(b, teamStats={"possessions": float("nan")}) if b["gameId"] == g0["id"] else b for b in boxes]
        with tempfile.TemporaryDirectory() as d:
            card, _, _ = T.run(d, boxes=bad)
        self.assertEqual(card["context"]["prior_game_census"].get("rejected:POSSESSIONS_INVALID"), 1)

    def test_nan_or_inf_line_and_price_rejected(self):
        for change in ({"line": float("nan")}, {"line": float("inf")}, {"price_a": float("nan")}, {"price_b": True}):
            chosen, census = PC.select_quotes([(dict(Q, **change), "OP")], FREEZE, max_age_hours=24)
            self.assertEqual(chosen, {}, change)
            self.assertNotIn("eligible", census)

    def test_nan_score_final_rejected(self):
        games, boxes = T.provider()
        g0 = next(g for g in games if g["status"] == "final")
        g0["homePoints"] = float("nan")
        with tempfile.TemporaryDirectory() as d:
            card, _, _ = T.run(d, games=games, boxes=boxes)
        self.assertEqual(card["context"]["prior_game_census"].get("rejected:FINAL_SCORE_INVALID"), 1)


class StaleRatings(unittest.TestCase):
    def test_ratings_observed_too_long_before_freeze_withhold_the_card(self):
        body = S.ratings_body()
        old = S.receipt(body, observed="2026-11-19T00:00:00Z")    # > 36 h before the 15:00Z freeze
        with tempfile.TemporaryDirectory() as d:
            card, _, _ = T.run(d, ratings_body=body, ratings_receipt=old)
        self.assertIn("RATINGS_OR_CONTEXT_NOT_ELIGIBLE_AT_FREEZE", card["context_error"] or "")
        self.assertFalse([m for r in card["rows"] for m in r.get("markets", []) if m["status"] == "PRICED_PAPER"])

    def test_stale_quote_rejected(self):
        _, census = PC.select_quotes([(dict(Q, captured_utc="2026-11-20T14:00:00Z"), "OP")], FREEZE, max_age_hours=24)
        self.assertEqual(census, {"rejected:QUOTE_STALE": 1})


class ConflictingLines(unittest.TestCase):
    def test_two_different_lines_same_book_same_time_quarantine_both(self):
        chosen, census = PC.select_quotes([(Q, "OP"), (dict(Q, line=150.5), "OP")], FREEZE, max_age_hours=24)
        self.assertEqual(chosen, {})
        self.assertEqual(census["rejected:CONFLICTING_DUPLICATE_QUOTE_ALL_COPIES"], 2)

    def test_two_board_rows_for_one_main_slot_withhold_all_copies(self):
        board = copy.deepcopy(T.BOARD) + [dict(T.BOARD[0], line="-6.5")]
        with tempfile.TemporaryDirectory() as d:
            card, _, extra = T.run(d, board_rows=board)
        row = next(r for r in card["rows"] if r["game_id"] == "9001")
        self.assertEqual({m["market"]: m["pass_reason"] for m in row["markets"]}["spread"], "MISSING_QUOTE")
        self.assertTrue(any("DUPLICATE_FG_SPREAD_SLOT" in why for _, _, why in extra["quotes_unmatched"]))


if __name__ == "__main__":
    unittest.main()
