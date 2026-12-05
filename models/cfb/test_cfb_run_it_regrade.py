"""Offline regressions for CFB RUN IT grading (synthetic data; not model validation).

Ungraded rows are re-gradable, evaluation uses the latest entry per row, a malformed row does not
block the run, pick/line identity is enforced and an unsupported prop market gets its own reason.
"""
import datetime as dt, os, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from models.cfb import cfb_ledger as ledger
from models.cfb import cfb_run_it_grade as G
from models.cfb.test_cfb_run_it_grade import seed, ROWS, FINALS, PLAYERS, NOW


def graded(p, market=None):
    return [e for e in ledger.verify(p)
            if e["type"] == "GAME_GRADED" and (market is None or e["market"] == market)]


class Regrade(unittest.TestCase):
    def test_prop_without_game_box_stays_pending_then_grades_when_box_arrives(self):
        """Combined #633 + cfaa9cd: no box for the game -> nothing written (pending); box later -> graded."""
        with tempfile.TemporaryDirectory() as d:
            p = seed(d)
            first = G.grade(p, FINALS, [], [], now=NOW)          # no player payload this run
            self.assertEqual(first["graded"], 5)
            self.assertEqual(first["pending_no_player_box"], 1)
            self.assertEqual(graded(p, "Prop rush_yds"), [])
            second = G.grade(p, FINALS, PLAYERS, [], now=NOW + dt.timedelta(minutes=1))
            self.assertEqual(second["graded"], 1)
            self.assertEqual(second["already_graded"], 5)
            self.assertEqual([e["result"] for e in graded(p, "Prop rush_yds")], ["W"])
            rep = G.evaluate(p)
            self.assertEqual(rep["graded_rows"], 6)
            self.assertEqual(rep["ungraded"], {})

    def test_player_absent_from_present_box_is_ungraded_once_then_superseded(self):
        other = [{"id": 1, "teams": [{"categories": [{"name": "rushing", "types": [{"name": "YDS", "athletes": [{"id": 78, "stat": "5"}]}]}]}]}]
        with tempfile.TemporaryDirectory() as d:
            p = seed(d)
            first = G.grade(p, FINALS, other, [], now=NOW)
            self.assertEqual(first["ungraded:PROP_PLAYER_NO_GAME_STATS"], 1)
            again = G.grade(p, FINALS, other, [], now=NOW + dt.timedelta(minutes=1))
            self.assertEqual(again["still_ungraded:PROP_PLAYER_NO_GAME_STATS"], 1)
            self.assertEqual(len(graded(p, "Prop rush_yds")), 1)
            fixed = G.grade(p, FINALS, PLAYERS, [], now=NOW + dt.timedelta(minutes=2))  # corrected box
            self.assertEqual(fixed["graded"], 1)
            self.assertEqual([e["result"] for e in graded(p, "Prop rush_yds")], [None, "W"])  # original kept

    def test_delayed_half_scores_regrade_instead_of_burning_the_row(self):
        """#57 c7443642933 reproduction: missing 1H line scores must not permanently block the 1H grade."""
        no_halves = [dict(FINALS[0], homeLineScores=[], awayLineScores=[]), FINALS[1]]
        with tempfile.TemporaryDirectory() as d:
            p = seed(d)
            G.grade(p, no_halves, PLAYERS, [], now=NOW)
            self.assertEqual([(e["result"], e["ungraded_reason"]) for e in graded(p, "1H Total")], [(None, "NO_HALF_SCORES")])
            later = G.grade(p, FINALS, PLAYERS, [], now=NOW + dt.timedelta(minutes=1))
            self.assertEqual(later["graded"], 1)
            self.assertEqual([e["result"] for e in graded(p, "1H Total")], [None, "W"])  # 1H 0+3 + 7+7 = 17 < 17.5

    def test_nonfinite_values_never_grade(self):
        nan_stat = [{"id": 1, "teams": [{"categories": [{"name": "rushing", "types": [{"name": "YDS", "athletes": [{"id": 77, "stat": "nan"}]}]}]}]}]
        nan_final = [dict(FINALS[0], homePoints=float("nan")), FINALS[1]]
        with tempfile.TemporaryDirectory() as d:
            p = seed(d)
            G.grade(p, FINALS, nan_stat, [], now=NOW)
            self.assertEqual([(e["result"], e["ungraded_reason"]) for e in graded(p, "Prop rush_yds")], [(None, "PROP_STAT_MISSING")])
        with tempfile.TemporaryDirectory() as d:
            p = seed(d)
            res = G.grade(p, nan_final, PLAYERS, [], now=NOW)
            self.assertEqual(graded(p), [])                      # NaN final points: pending, nothing written
            self.assertEqual(res["pending_no_final"], 7)            # 6 NaN-final rows + 1 unfinished game

    def test_malformed_row_does_not_block_other_rows(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "priv", "ledger.jsonl")
            bad = dict(ROWS[0], pick="UCLA -x")                  # float('-x') raises ValueError
            ledger.append(p, {"type": "CARD_FROZEN", "source": "cfb_run_it", "card_sha256": "d" * 64,
                              "game_ids": ["1"], "rows": [bad, ROWS[1]]},
                          now=NOW - dt.timedelta(hours=30))
            c = G.grade(p, FINALS, PLAYERS, [], now=NOW)
            self.assertEqual(c["graded"], 1)
            self.assertEqual(c["ungraded:ROW_MALFORMED:ValueError"], 1)

    def test_pick_line_mismatch_is_not_graded(self):
        g = FINALS[0]                                              # total points = 34
        row = dict(ROWS[1], pick="Over 45.5", line=36.5)
        self.assertEqual(G.result(row, g, {}), (None, "PICK_LINE_MISMATCH"))
        self.assertEqual(G.result(dict(ROWS[1], pick="Under 36.5"), g, {}), ("W", None))

    def test_spread_pick_line_must_match_frozen_line(self):
        for market in ("Spread", "1H Spread"):
            with self.subTest(market=market):
                row = dict(ROWS[0], market=market, line=-14.5)
                self.assertEqual(G.result(row, FINALS[0], {}), (None, "PICK_LINE_MISMATCH"))

    def test_malformed_odds_and_missing_pick_do_not_block_valid_rows(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "priv", "ledger.jsonl")
            missing_pick = {k: v for k, v in ROWS[0].items() if k != "pick"}
            ledger.append(p, {"type": "CARD_FROZEN", "source": "cfb_run_it", "card_sha256": "e" * 64,
                              "rows": [dict(ROWS[0], odds=0), missing_pick, ROWS[1]]},
                          now=NOW - dt.timedelta(hours=30))
            self.assertEqual(G.grade(p, FINALS, PLAYERS, [], now=NOW),
                             {"ungraded:ROW_MALFORMED:ValueError": 1,
                              "ungraded:ROW_MALFORMED:KeyError": 1, "graded": 1})
            self.assertEqual([e["result"] for e in graded(p)], [None, None, "W"])

    def test_unrecognized_moneyline_team_does_not_settle(self):
        row = dict(ROWS[2], pick="Other")
        self.assertEqual(G.result(row, FINALS[0], {}), (None, "PICK_TEAM_UNMATCHED"))

    def test_explicit_zero_and_missing_or_nonfinite_player_stat(self):
        row = dict(ROWS[4], pick="Anthony Woods Under 29.5")
        for stat, expected in (("0", ("W", None)), ("NaN", (None, "PROP_STAT_MISSING"))):
            with self.subTest(stat=stat):
                payload = [{"id": 1, "teams": [{"categories": [{"name": "rushing", "types": [
                    {"name": "YDS", "athletes": [{"id": 77, "stat": stat}]},
                ]}]}]}]
                self.assertEqual(G.result(row, FINALS[0], G.player_stats(payload)), expected)
        self.assertEqual(G.result(row, FINALS[0], {}), (None, "PROP_PLAYER_NO_GAME_STATS"))

    def test_unsupported_prop_market_has_its_own_reason(self):
        row = dict(ROWS[4], market="Prop pass_tds")
        self.assertEqual(G.result(row, FINALS[0], G.player_stats(PLAYERS)),
                         (None, "MARKET_UNSUPPORTED"))


if __name__ == "__main__":
    unittest.main()
