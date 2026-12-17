"""C431-A follows the preregistration exactly and never sees the future."""
import copy
import datetime as dt
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "models" / "cfb"))

import c431a as C  # noqa: E402
import sportsedge_cfb_model as M  # noqa: E402

UTC = dt.timezone.utc
PRED = dt.datetime(2026, 12, 19, 17, 0, tzinfo=UTC)


def hist(n, season=2026, start=dt.datetime(2026, 9, 1, tzinfo=UTC), err=2.0, cls=("fbs", "fbs")):
    return [{"season": season, "kickoff_utc": (start + dt.timedelta(hours=i)).isoformat(),
             "home_classification": cls[0], "away_classification": cls[1],
             "c1_total": 50.0 + err, "final_total": 50.0} for i in range(n)]


class PitPpg(unittest.TestCase):
    def test_strictly_before_prediction_and_completed_only(self):
        games = [
            {"startDate": "2026-12-01T00:00:00Z", "completed": True, "homePoints": 30, "awayPoints": 20},
            {"startDate": "2026-12-19T17:00:00Z", "completed": True, "homePoints": 90, "awayPoints": 90},  # at cutoff
            {"startDate": "2026-12-20T00:00:00Z", "completed": True, "homePoints": 99, "awayPoints": 99},  # future
            {"startDate": "2026-12-02T00:00:00Z", "completed": False, "homePoints": None, "awayPoints": None},
        ]
        self.assertEqual(C.pit_ppg(games, PRED), 25.0)

    def test_no_prior_games_refuses(self):
        with self.assertRaises(C.C431ARefused):
            C.pit_ppg([], PRED)

    def test_naive_timestamp_refused(self):
        with self.assertRaises(C.C431ARefused):
            C.pit_ppg([{"startDate": "2026-12-01T00:00:00", "completed": True,
                        "homePoints": 1, "awayPoints": 1}], PRED)


class RecentreOffset(unittest.TestCase):
    def test_uses_most_recent_150_same_season(self):
        rows = hist(50, err=100.0) + hist(150, start=dt.datetime(2026, 10, 1, tzinfo=UTC), err=4.0)
        off = C.recentre_offset(rows, PRED, 2026)
        self.assertEqual((off["b"], off["n"], off["season_used"]), (4.0, 150, 2026))

    def test_future_and_fcs_rows_never_count(self):
        rows = (hist(150, err=3.0)
                + hist(40, start=dt.datetime(2026, 12, 20, tzinfo=UTC), err=-50.0)       # after prediction
                + hist(40, start=dt.datetime(2026, 11, 30, tzinfo=UTC), err=-50.0, cls=("fbs", "fcs")))
        self.assertEqual(C.recentre_offset(rows, PRED, 2026)["b"], 3.0)

    def test_previous_season_when_current_is_short(self):
        rows = hist(149, err=9.0) + hist(150, season=2025, start=dt.datetime(2025, 9, 1, tzinfo=UTC), err=1.5)
        off = C.recentre_offset(rows, PRED, 2026)
        self.assertEqual((off["b"], off["season_used"]), (1.5, 2025))

    def test_both_seasons_short_refuses(self):
        rows = hist(149) + hist(149, season=2025, start=dt.datetime(2025, 9, 1, tzinfo=UTC))
        with self.assertRaisesRegex(C.C431ARefused, "C431A_HISTORY_SHORT"):
            C.recentre_offset(rows, PRED, 2026)


class Apply(unittest.TestCase):
    FROZEN = {"total": 60.0, "pts_home": 33.0, "pts_away": 27.0, "margin": 6.0}

    def test_recentred_total_and_scaled_team_totals(self):
        out = C.apply(self.FROZEN, {"total": 58.0}, {"b": 4.0, "n": 150, "season_used": 2026})
        self.assertAlmostEqual(out["total"], 54.0)
        self.assertAlmostEqual(out["scale"], 0.9)
        self.assertAlmostEqual(out["team_total_home"], 29.7)
        self.assertAlmostEqual(out["team_total_away"], 24.3)
        self.assertEqual(out["margin"], 6.0)
        self.assertAlmostEqual(C.scale_first_half_total(30.0, out), 27.0)

    def test_invalid_totals_refuse(self):
        for frozen, c1, b in ((dict(self.FROZEN, total=0.0), 50.0, 0.0),
                              (self.FROZEN, float("nan"), 0.0),
                              (self.FROZEN, 10.0, 20.0)):
            with self.subTest(frozen=frozen["total"], c1=c1, b=b), self.assertRaises(C.C431ARefused):
                C.apply(frozen, {"total": c1}, {"b": b, "n": 150, "season_used": 2026})


class C1Projection(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch
        import test_cfb_run_it as T
        import cfb_run_it as R
        cap = T.fixture()
        now = dt.datetime.fromisoformat("2026-11-21T15:00:00+00:00")
        seen = []
        real = M.run_game

        def spy(game, ctx):
            out = real(game, ctx)
            seen.append((game, ctx, out))
            return out
        with patch.object(R.M, "run_game", side_effect=spy):
            R.run(copy.deepcopy(T.INTAKE), cap, now, lambda *_: cap["_weather"])
        self.game, self.ctx, self.frozen = seen[0]

    def test_ppg_28_matches_frozen_and_global_restored(self):
        same = C.c1_project(self.game, self.ctx, M.LG_PPG)
        self.assertAlmostEqual(same["total"], self.frozen["total"])
        lower = C.c1_project(self.game, self.ctx, 24.0)
        self.assertLess(lower["total"], same["total"])
        self.assertEqual(M.LG_PPG, 28.0)

    def test_global_restored_after_model_error(self):
        with self.assertRaises(Exception):
            C.c1_project({}, {}, 20.0)
        self.assertEqual(M.LG_PPG, 28.0)


class BacktestRows(unittest.TestCase):
    def test_rows_without_time_or_classification_are_unusable(self):
        full = {"season": 2026, "kickoff_utc": "2026-11-01T17:00:00Z", "home_classification": "fbs",
                "away_classification": "fbs", "cand_total": 55.0, "act_h": 30, "act_a": 21}
        old = {k: v for k, v in full.items() if k != "kickoff_utc"}
        out = C.history_rows_from_backtest([full, old])
        self.assertEqual(out, [{"season": 2026, "kickoff_utc": "2026-11-01T17:00:00Z",
                                "home_classification": "fbs", "away_classification": "fbs",
                                "c1_total": 55.0, "final_total": 51}])


if __name__ == "__main__":
    unittest.main()
