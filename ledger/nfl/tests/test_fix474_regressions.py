"""Regression tests for the four owner findings on PR #474 (issue #57, comment 7472728087).

Each test asserts the CORRECT behavior; on the pre-fix branch head
(a28f95320c59a0774911f078886661111206da3a) every test below fails, reproducing
the claimed defect:

1. freeze() with no start_utc labels the run pregame=True (missing kickoff
   timestamp qualifies as pregame).
2. grade_row() grades any non-"over" pick token as an Under (invalid
   Over/Under selections graded as Unders).
3. load_stats() silently lets a duplicate (player, stat) row overwrite an
   earlier one.
4. settle() grades pick rows whose `game` names a different event than the
   frozen run (event identity never checked per row).
"""
import csv, json, os, sys, tempfile, unittest
from datetime import datetime, timezone

NFL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, NFL)
import freeze, settle  # noqa: E402

FIELDS = ["game", "market", "pick", "player", "line", "price", "model_p", "market_p",
          "blend_p", "ev", "model_ev", "held", "status"]
PICKS = [
    ["CIN@WAS", "spread", "CIN", "", "-2.5", "-110", ".55", ".5", ".53", ".03", ".05", "0", "play"],
    ["CIN@WAS", "total", "over", "", "47.5", "-105", ".56", ".5", ".53", ".06", ".09", "0", "play"],
    ["CIN@WAS", "prop_pass_yds", "over", "Joe Burrow", "265.5", "-115", ".58", ".52", ".55", ".04", ".07", "0", "play"],
]
FINALS = {"away": "CIN", "home": "WAS", "away_score": 27, "home_score": 24,
          "periods": {"1H": [14, 10]}}
NOW = datetime(2026, 11, 23, 22, 0, tzinfo=timezone.utc)


def _w(path, rows, fields):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(fields)
        w.writerows(rows)


class Fix474Base(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()
        self.runs, self.sdir = os.path.join(self.t, "runs"), os.path.join(self.t, "settle")
        self.board = os.path.join(self.t, "board.csv")
        _w(self.board, [["spread", "CIN", "-2.5", "-110"]], ["market", "side", "line", "price"])
        self.proj = os.path.join(self.t, "p.json")
        json.dump({"proj_margin": -1.0, "proj_total": 49.0, "market_margin": -2.5,
                   "market_total": 47.5}, open(self.proj, "w"))
        self.picks = os.path.join(self.t, "picks.csv")
        _w(self.picks, PICKS, FIELDS)
        self.stats = os.path.join(self.t, "stats.csv")
        _w(self.stats, [["CIN@WAS", "Joe Burrow", "pass_yds", "280"]],
           ["game", "player", "stat", "value"])

    def _freeze(self, picks=None, start_utc="2026-11-24T01:15:00Z", runs=None):
        return freeze.freeze("CIN@WAS", self.board, self.proj,
                             {"challenger": picks or self.picks}, {"engine": "abc123"},
                             start_utc, runs_dir=runs or self.runs, now=NOW)


class TestClaim1MissingKickoff(Fix474Base):
    def test_freeze_without_start_utc_is_not_certified_pregame(self):
        rd = self._freeze(start_utc=None)
        m = json.load(open(os.path.join(rd, "manifest.json")))
        self.assertIsNone(m["start_utc"])
        self.assertFalse(m["pregame"],
                         "run with no kickoff timestamp must not be labeled pregame")

    def test_freeze_with_future_start_utc_still_pregame(self):
        rd = self._freeze(start_utc="2026-11-24T01:15:00Z", runs=os.path.join(self.t, "runs_ok"))
        m = json.load(open(os.path.join(rd, "manifest.json")))
        self.assertTrue(m["pregame"])


class TestClaim2InvalidOverUnder(Fix474Base):
    def test_invalid_total_pick_is_ng_not_under(self):
        for bad in ("banana", "", "ovr", "undr", "pass"):
            with self.subTest(pick=bad):
                res, why = settle.grade_row(
                    {"market": "total", "pick": bad, "line": "47.5"}, FINALS, {})
                self.assertEqual(res, "NG", f"pick {bad!r} graded {res} instead of NG")
                self.assertTrue(why)

    def test_invalid_team_total_pick_is_ng_not_under(self):
        res, why = settle.grade_row(
            {"market": "home_tt", "pick": "banana", "line": "20.5"}, FINALS, {})
        self.assertEqual(res, "NG")
        self.assertTrue(why)

    def test_invalid_prop_pick_is_ng_not_under(self):
        stats = {("joe burrow", "pass_yds"): 280.0}
        res, why = settle.grade_row(
            {"market": "prop_pass_yds", "pick": "banana", "player": "Joe Burrow",
             "line": "265.5"}, FINALS, stats)
        self.assertEqual(res, "NG")
        self.assertTrue(why)

    def test_valid_over_under_still_grade(self):
        self.assertEqual(settle.grade_row(
            {"market": "total", "pick": "over", "line": "47.5"}, FINALS, {})[0], "W")
        self.assertEqual(settle.grade_row(
            {"market": "total", "pick": "under", "line": "47.5"}, FINALS, {})[0], "L")


class TestClaim3DuplicateStats(Fix474Base):
    def _dup_stats(self, rows):
        p = os.path.join(self.t, "dup_stats.csv")
        _w(p, rows, ["game", "player", "stat", "value"])
        return p

    def test_load_stats_refuses_duplicate_player_stat(self):
        p = self._dup_stats([["CIN@WAS", "Joe Burrow", "pass_yds", "280"],
                             ["CIN@WAS", "Joe Burrow", "pass_yds", "100"]])
        with self.assertRaises(settle.SettlementError):
            settle.load_stats(p, "CIN@WAS")

    def test_settle_refuses_conflicting_duplicate_stats(self):
        p = self._dup_stats([["CIN@WAS", "Joe Burrow", "pass_yds", "280"],
                             ["CIN@WAS", "joe burrow", "pass_yds", "100"]])
        rd = self._freeze()
        with self.assertRaises(settle.SettlementError):
            settle.settle(rd, FINALS, "synthetic", p, self.sdir, now=NOW)


class TestClaim4EventIdentity(Fix474Base):
    def _picks_with_game(self, game_value, idx=0):
        rows = [list(r) for r in PICKS]
        rows[idx][0] = game_value
        p = os.path.join(self.t, f"picks_{game_value.replace('@', '_at_').replace(' ', '')}.csv")
        _w(p, rows, FIELDS)
        return p

    def test_row_for_another_game_is_refused(self):
        rd = self._freeze(picks=self._picks_with_game("PIT@BAL"))
        with self.assertRaises(settle.SettlementError):
            settle.settle(rd, FINALS, "synthetic", self.stats, self.sdir, now=NOW)

    def test_row_with_swapped_game_is_refused(self):
        rd = self._freeze(picks=self._picks_with_game("WAS@CIN", idx=1),
                          runs=os.path.join(self.t, "runs_swap"))
        with self.assertRaises(settle.SettlementError):
            settle.settle(rd, FINALS, "synthetic", self.stats, self.sdir, now=NOW)

    def test_row_without_game_identity_is_refused(self):
        rows = [r[1:] for r in PICKS]  # drop the game column entirely
        p = os.path.join(self.t, "picks_nogame.csv")
        _w(p, rows, FIELDS[1:])
        rd = self._freeze(picks=p, runs=os.path.join(self.t, "runs_nogame"))
        with self.assertRaises(settle.SettlementError):
            settle.settle(rd, FINALS, "synthetic", self.stats, self.sdir, now=NOW)

    def test_spaced_game_label_still_settles(self):
        # run_nfl runner rows write "CIN @ WAS"; spacing must not false-positive.
        rd = self._freeze(picks=self._picks_with_game("CIN @ WAS"),
                          runs=os.path.join(self.t, "runs_spaced"))
        _, rec = settle.settle(rd, FINALS, "synthetic", self.stats, self.sdir, now=NOW)
        self.assertEqual([g["result"] for g in rec["graded"]], ["W", "W", "W"])


if __name__ == "__main__":
    unittest.main()
