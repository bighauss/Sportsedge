"""CBB-P1 challenger (TEST_PLAN.md). PAPER / 0u.

Synthetic fixtures only: they test arithmetic, time ordering and the screen's verdict rule,
never an edge.
"""
import math, os, sys, unittest
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import p1 as P  # noqa: E402
import screen as S  # noqa: E402

SDS = (14.0, 18.0, 12.0)


def z(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def prior(n, start, poss, step_h=6, captured_lag_h=3):
    t0 = datetime.fromisoformat(start).replace(tzinfo=timezone.utc)
    return [{"possessions": poss, "tipoff_utc": z(t0 + timedelta(hours=step_h * i)),
             "final_captured_utc": z(t0 + timedelta(hours=step_h * i + captured_lag_h))} for i in range(n)]


class RecentPace(unittest.TestCase):
    def test_window_and_threshold(self):
        old = prior(40, "2026-11-01T00:00:00", 74.0)          # outside 14 days
        new = prior(30, "2026-12-10T00:00:00", 69.0)          # inside
        self.assertEqual(P.recent_league_pace(old + new, "2026-12-21T00:00:00Z"), 69.0)
        self.assertIsNone(P.recent_league_pace(new[:29] + old, "2026-12-21T00:00:00Z"))

    def test_future_and_late_captured_finals_excluded(self):
        new = prior(30, "2026-12-10T00:00:00", 69.0)
        future = prior(30, "2026-12-21T01:00:00", 90.0)
        self.assertEqual(P.recent_league_pace(new + future, "2026-12-21T00:00:00Z"), 69.0)
        late = prior(30, "2026-12-20T00:00:00", 90.0, step_h=0, captured_lag_h=48)   # tipped before, final after
        self.assertEqual(P.recent_league_pace(new + late, "2026-12-21T00:00:00Z"), 69.0)


class Rescale(unittest.TestCase):
    proj = {"home_points": 80.0, "away_points": 70.0, "possessions": 70.0, "hca_applied": 4.0}

    def test_identity_when_pace_unchanged(self):
        r = P.rescale(self.proj, 70.0, 70.0)
        self.assertAlmostEqual(r["total"], 150.0); self.assertAlmostEqual(r["margin"], 10.0)

    def test_scales_efficiency_part_keeps_hca(self):
        r = P.rescale(self.proj, 70.0, 63.0)                 # s = 0.9
        self.assertAlmostEqual(r["home_points"], (80 - 2) * 0.9 + 2)
        self.assertAlmostEqual(r["away_points"], (70 + 2) * 0.9 - 2)
        self.assertAlmostEqual(r["margin"], (10 - 4) * 0.9 + 4)
        self.assertAlmostEqual(r["total"], 150 * 0.9)
        self.assertAlmostEqual(r["possessions"], 63.0)

    def test_invalid_pace(self):
        for lp, rp in ((0, 70), (70, None), (70, -1)):
            with self.assertRaises(ValueError):
                P.rescale(self.proj, lp, rp)


class SideProb(unittest.TestCase):
    p1 = {"margin": 3.0, "total": 141.0, "home_points": 72.0, "away_points": 69.0}

    def test_spread_sides_complement_including_push(self):
        for line in (-2.5, -3.0, 4.0):
            wh, ph = P.side_prob(self.p1, "spread", "home", line, SDS)
            wa, pa = P.side_prob(self.p1, "spread", "away", -line, SDS)
            self.assertAlmostEqual(ph, pa); self.assertAlmostEqual(wh + wa + ph, 1.0)
            self.assertEqual(ph > 0, line == math.floor(line))

    def test_total_and_team_totals(self):
        for m, mu in (("total", 141.0), ("team_total_home", 72.0), ("team_total_away", 69.0)):
            wo, pu = P.side_prob(self.p1, m, "over", mu - 0.5, SDS)
            wu, _ = P.side_prob(self.p1, m, "under", mu - 0.5, SDS)
            self.assertGreater(wo, 0.5); self.assertAlmostEqual(wo + wu + pu, 1.0)

    def test_moneyline(self):
        wh, _ = P.side_prob(self.p1, "moneyline", "home", None, SDS)
        wa, _ = P.side_prob(self.p1, "moneyline", "away", None, SDS)
        self.assertAlmostEqual(wh + wa, 1.0); self.assertGreater(wh, 0.5)

    def test_scope_and_unset_sd(self):
        with self.assertRaises(ValueError):
            P.side_prob(self.p1, "1h_total", "over", 70.5, SDS)
        with self.assertRaises(ValueError):
            P.side_prob(self.p1, "total", "over", 140.5, (None, 18.0, 12.0))

    def test_frozen_constants_set(self):
        self.assertTrue(all(isinstance(v, float) for v in (P.SD_MARGIN, P.SD_TOTAL, P.SD_TEAM)))


class Reprice(unittest.TestCase):
    def card(self):
        return {"freeze_utc": "2026-12-21T00:00:00Z", "context": {"league_pace": 70.0},
                "rows": [{"game_id": "1", "projection": {"home_points": 80.0, "away_points": 70.0,
                                                         "possessions": 70.0, "hca_applied": 4.0}},
                         {"game_id": "2", "projection": None}]}

    def ev(self, gid, market="total", side="over", line=148.5):
        return {"game_id": gid, "market": market, "side": side, "line": line,
                "captured_utc": "2026-12-20T18:00:00Z", "model_prob": 0.6, "market_novig": 0.5}

    def test_rows_and_skips(self):
        pg = prior(30, "2026-12-10T00:00:00", 63.0)
        rows, skipped = P.reprice(self.card(), [self.ev("1"), self.ev("2"), self.ev("1", "1h_total")], pg, SDS)
        self.assertEqual(len(rows), 1); self.assertAlmostEqual(rows[0]["p1_total"], 135.0)
        self.assertEqual(sorted(s[-1].split(":")[0] for s in skipped), ["NO_FROZEN_PROJECTION", "NO_MODEL_P1_SCOPE"])

    def test_thin_recent_pace_fails_closed(self):
        rows, skipped = P.reprice(self.card(), [self.ev("1")], prior(5, "2026-12-10T00:00:00", 63.0), SDS)
        self.assertEqual(rows, []); self.assertEqual(skipped[0][-1], "NO_MODEL:RECENT_PACE_THIN")


def box(gid, tid, opp, home, poss, pts, day, neutral=False):
    return {"gameId": gid, "teamId": tid, "isHome": home, "neutralSite": neutral,
            "startDate": day + "T18:00:00.000Z", "teamStats": {"possessions": poss, "points": {"total": pts}}}


class Screen(unittest.TestCase):
    def test_load_games_orientation_dedup_and_dk(self):
        boxes = [box(1, 10, 20, False, 70, 75, "2026-01-01"), box(1, 20, 10, True, 70, 80, "2026-01-01"),
                 box(2, 10, 30, True, 70, 60, "2026-01-02")]                 # game 2 has one box: dropped
        lines = [{"gameId": 1, "homeTeamId": 20, "awayTeamId": 10,
                  "lines": [{"provider": "Draft Kings", "spread": -4.5, "overUnder": 151.5}]}]
        g = S.load_games(boxes, lines)
        self.assertEqual(len(g), 1)
        self.assertEqual((g[0]["h"], g[0]["a"], g[0]["hp"], g[0]["ap"], g[0]["dk"]), (20, 10, 80, 75, (-4.5, 151.5)))

    def test_windows_are_point_in_time(self):
        games, gid = [], 0
        d0 = date(2026, 1, 1)
        for k in range(60):
            for h, a in ((1, 2), (3, 4), (1, 3), (2, 4)):
                gid += 1
                day = (d0 + timedelta(days=k)).isoformat()
                games.append({"id": gid, "tip": day + "T18:00:00Z", "day": day, "h": h, "a": a,
                              "hp": 75, "ap": 70, "poss": 70.0 - k * 0.05, "neutral": False, "dk": None})
        fit, hold = S.run(games, date(2026, 1, 20), date(2026, 2, 10), date(2026, 3, 1))
        self.assertTrue(fit and hold)
        for r in fit + hold:   # every projection's recent pace is below the season mean: falling pace seen
            self.assertLess(r["p1"]["pace_scale"], 1.0)

    def test_verdict_rule(self):
        base = {"poss_bias": -1.2, "total_mae": 14.0}
        self.assertEqual(S.verdict({"base": base, "p1": {"poss_bias": 0.4, "total_mae": 13.9}}), "SURVIVES_TO_FORWARD_WINDOW")
        self.assertEqual(S.verdict({"base": base, "p1": {"poss_bias": 0.6, "total_mae": 13.9}}), "KILLED")
        self.assertEqual(S.verdict({"base": base, "p1": {"poss_bias": 0.1, "total_mae": 14.1}}), "KILLED")


if __name__ == "__main__":
    unittest.main()
