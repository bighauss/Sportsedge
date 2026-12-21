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


def games(n, season=2026, start=dt.datetime(2026, 9, 1, tzinfo=UTC), first_id=1, cls=("fbs", "fbs"),
          season_type="regular"):
    return [{"id": first_id + i, "season": season, "seasonType": season_type, "completed": True,
             "startDate": (start + dt.timedelta(hours=i)).isoformat(), "homePoints": 30, "awayPoints": 20,
             "homeClassification": cls[0], "awayClassification": cls[1]} for i in range(n)]


def c1(gs, err=2.0):
    return [{"game_id": g["id"], "c1_total": 50.0 + err} for g in gs]


class PitPpg(unittest.TestCase):
    def test_strictly_before_prediction_and_completed_only(self):
        games = [
            {"startDate": "2026-12-01T00:00:00Z", "completed": True, "homePoints": 30, "awayPoints": 20},
            {"startDate": "2026-12-19T06:00:00Z", "completed": True, "homePoints": 90, "awayPoints": 90},  # same CT date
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
    def refuses(self, code, rows, gs, season=2026):
        with self.assertRaisesRegex(C.C431ARefused, code):
            C.recentre_offset(rows, gs, PRED, season)

    def test_uses_most_recent_150_same_season(self):
        old, new = games(50), games(150, start=dt.datetime(2026, 10, 1, tzinfo=UTC), first_id=500)
        off = C.recentre_offset(c1(old, 100.0) + c1(new, 4.0), old + new, PRED, 2026)
        self.assertEqual((off["b"], off["n"], off["season_used"]), (4.0, 150, 2026))

    def test_future_fcs_and_unfinished_games_never_count(self):
        ok = games(150)
        late = games(40, start=dt.datetime(2026, 12, 20, tzinfo=UTC), first_id=500)
        fcs = games(40, start=dt.datetime(2026, 11, 30, tzinfo=UTC), first_id=600, cls=("fbs", "fcs"))
        live = [dict(g, completed=False) for g in games(5, start=dt.datetime(2026, 12, 1, tzinfo=UTC), first_id=700)]
        rows = c1(ok, 3.0) + c1(late + fcs + live, -50.0)
        self.assertEqual(C.recentre_offset(rows, ok + late + fcs + live, PRED, 2026)["b"], 3.0)

    def test_duplicate_stale_and_partial_histories_refuse_by_name(self):
        gs = games(150)
        self.refuses("C431A_HISTORY_DUPLICATE_GAME", c1(gs[:1]) * 150, gs)
        newer = games(1, start=dt.datetime(2026, 12, 18, tzinfo=UTC), first_id=900)
        self.refuses("C431A_HISTORY_MISSING_GAMES: 1 of", c1(gs), gs + newer)
        self.refuses("C431A_HISTORY_MISSING_GAMES: 1 of", c1(gs[1:]), gs)
        self.refuses("C431A_HISTORY_ROW_INVALID", [{"game_id": 1, "c1_total": None}], gs)
        self.refuses("C431A_GAME_ID_MISSING_OR_DUPLICATE", c1(gs), gs + gs[:1])
        self.refuses("C431A_COMPLETED_GAME_WITHOUT_SCORE", c1(gs), [dict(gs[0], homePoints=None)] + gs[1:])

    def test_previous_season_when_current_is_short(self):
        cur = games(149)
        old = games(150, season=2025, start=dt.datetime(2025, 9, 1, tzinfo=UTC), first_id=2000)
        self.refuses("C431A_PREVIOUS_SEASON_INCOMPLETE", c1(old), cur + old)
        rows = c1(cur, 9.0) + c1(old, 1.5)
        with self.assertRaisesRegex(C.C431ARefused, "C431A_PREVIOUS_SEASON_INCOMPLETE"):
            C.recentre_offset(rows, cur + old, PRED, 2026, "2025-12-21T22:00:00Z")   # bowls still to play
        off = C.recentre_offset(rows, cur + old, PRED, 2026, "2026-02-01T00:00:00Z")
        self.assertEqual((off["b"], off["season_used"]), (1.5, 2025))

    def test_both_seasons_short_refuses(self):
        self.refuses("C431A_HISTORY_SHORT", [], games(149))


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


class HistoryBuild(unittest.TestCase):
    def setUp(self):
        import c431a_history as H
        import test_cfb_run_it as T
        self.H = H
        self.adv = T.fixture()["advanced"]
        a, h = self.adv[0]["team"], self.adv[1]["team"]
        self.games = [dict(g, homeTeam=h, awayTeam=a, week=(4 if i < 5 else 5 + i // 100), neutralSite=False)
                      for i, g in enumerate(games(160))]

    def test_every_window_game_is_projected_from_earlier_weeks_only(self):
        asked = []

        def advanced(week):
            asked.append(week)
            return self.adv
        doc = self.H.build(self.games, 2026, PRED, advanced)
        self.assertEqual(asked, [4, 5])
        self.assertEqual([r["game_id"] for r in doc["rows"]], list(range(11, 161)))
        self.assertEqual(C.recentre_offset(doc["rows"], doc["games"], PRED, 2026)["n"], 150)

    def test_postponed_earlier_week_game_stops_the_build(self):
        self.games[20]["startDate"] = "2026-12-12T18:00:00+00:00"
        with self.assertRaisesRegex(C.C431ARefused, "C431A_HISTORY_WEEK_OUT_OF_ORDER"):
            self.H.build(self.games, 2026, PRED, lambda week: self.adv)

    def test_a_game_that_cannot_be_projected_stops_the_build(self):
        with self.assertRaisesRegex(C.C431ARefused, "C431A_HISTORY_INPUT_MISSING"):
            self.H.build(self.games, 2026, PRED, lambda week: self.adv[1:])


if __name__ == "__main__":
    unittest.main()
