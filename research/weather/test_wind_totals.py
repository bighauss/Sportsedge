"""Synthetic tests only: no live API call, no real game outcome."""
import csv, json, os, sys, tempfile, unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(__file__))
import wind_totals as W


def prev_response(times, wind, n=1, offset=0):
    h = {"time": times}
    for v in W.VARS:
        h[f"{v}_previous_day{n}"] = list(wind) if v != "precipitation" else [0.0] * len(times)
    return json.dumps({"utc_offset_seconds": offset, "hourly": h}).encode()


def game(gid, season="2024", week="1", sid="BOS00", roof="outdoors", day="2024-12-01",
         t="13:00", hs="20", aw="17", total="40.5"):
    return dict(game_id=gid, season=season, week=week, gameday=day, gametime=t, stadium_id=sid,
                roof=roof, home_score=hs, away_score=aw, total_line=total)


class Time(unittest.TestCase):
    def test_kickoff_eastern_to_utc_across_dst(self):
        self.assertEqual(W.kickoff_utc("2024-12-01", "13:00"), datetime(2024, 12, 1, 18, tzinfo=timezone.utc))
        self.assertEqual(W.kickoff_utc("2024-09-08", "13:00"), datetime(2024, 9, 8, 17, tzinfo=timezone.utc))

    def test_lead_days_rule(self):
        k = datetime(2024, 12, 1, 18, tzinfo=timezone.utc)
        self.assertEqual(W.lead_days(k, k), 1)
        self.assertEqual(W.lead_days(k, datetime(2024, 11, 30, 17, tzinfo=timezone.utc)), 2)
        self.assertIsNone(W.lead_days(k, datetime(2024, 11, 20, tzinfo=timezone.utc)))

    def test_window_is_kickoff_hour_plus_three(self):
        k = datetime(2024, 12, 1, 18, 25, tzinfo=timezone.utc)
        self.assertEqual(W.window(k), ["2024-12-01T18:00", "2024-12-01T19:00",
                                       "2024-12-01T20:00", "2024-12-01T21:00"])


class Parse(unittest.TestCase):
    T = ["2024-12-01T%02d:00" % h for h in range(16, 24)]

    def test_extracts_window_mean(self):
        s = W.parse_previous(prev_response(self.T, [0, 0, 10, 12, 14, 16, 0, 0]), 1)
        w = W.game_weather(s, datetime(2024, 12, 1, 18, tzinfo=timezone.utc))
        self.assertAlmostEqual(w["wind_mean_mph"], 13.0)
        self.assertEqual(w["gust_max_mph"], 16)

    def test_missing_hour_is_no_data(self):
        s = W.parse_previous(prev_response(self.T, [0, 0, 10, None, 14, 16, 0, 0]), 1)
        self.assertIsNone(W.game_weather(s, datetime(2024, 12, 1, 18, tzinfo=timezone.utc)))

    def test_rejects_non_gmt_nan_duplicates_ragged(self):
        with self.assertRaises(ValueError):
            W.parse_previous(prev_response(self.T, [1] * 8, offset=3600), 1)
        with self.assertRaises(ValueError):
            W.parse_previous(b'{"utc_offset_seconds":0,"hourly":{"time":["a"],"x":NaN}}', 1)
        with self.assertRaises(ValueError):
            W.parse_previous(prev_response(["a", "a"], [1, 1]), 1)
        raw = json.loads(prev_response(self.T, [1] * 8))
        raw["hourly"]["wind_speed_10m_previous_day1"].pop()
        with self.assertRaises(ValueError):
            W.parse_previous(json.dumps(raw).encode(), 1)


class Backfill(unittest.TestCase):
    def test_refuses_unconfirmed_venues_and_stores_raw_create_only(self):
        with tempfile.TemporaryDirectory() as d:
            vp = os.path.join(d, "v.csv")
            with open(vp, "w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=W.VENUE_FIELDS)
                w.writeheader()
                w.writerow(dict(venue_id="BOS00", latitude="42.07", longitude="-71.25", status="CONFIRMED"))
                w.writerow(dict(venue_id="BUF00", latitude="42.77", longitude="-78.79", status="CANDIDATE"))
            venues = W.confirmed_venues(vp)
            self.assertEqual(set(venues), {"BOS00"})
            calls = []
            T = ["2024-12-01T%02d:00" % h for h in range(24)]

            def get(url):
                calls.append(url)
                return prev_response(T, [8.0] * 24)
            gs = [game("g1"), game("g2", sid="BUF00")]
            rows, man = W.backfill(gs, venues, d, get=get, pause=0)
            self.assertEqual(len(calls), 1)
            self.assertIn("previous_day1", calls[0])
            by = {r["game_id"]: r for r in rows}
            self.assertEqual(by["g1"]["status"], "OK")
            self.assertEqual(by["g1"]["label"], W.LABEL)
            self.assertEqual(by["g2"]["status"], "NO_DATA_VENUE_NOT_CONFIRMED")
            with open(os.path.join(d, man[0]["file"]), "rb") as fh:
                raw = fh.read()
            self.assertEqual(W.sha256(raw), man[0]["sha256"])
            with self.assertRaises(FileExistsError):
                W.write_create_only(os.path.join(d, man[0]["file"]), b"x")

    def test_backfill_never_sees_outcomes(self):
        # the CLI strips scores and totals before backfill; backfill must not need them
        g = {k: v for k, v in game("g1").items() if k not in ("home_score", "away_score", "total_line")}
        T = ["2024-12-01T%02d:00" % h for h in range(24)]
        with tempfile.TemporaryDirectory() as d:
            rows, _ = W.backfill([g], {"BOS00": (42.0, -71.0)}, d,
                                 get=lambda u: prev_response(T, [5.0] * 24), pause=0)
        self.assertEqual(rows[0]["status"], "OK")

    def test_candidates_require_unique_admin1_match(self):
        res = {"results": [{"name": "Foxborough", "admin1": "Massachusetts", "latitude": 42.06, "longitude": -71.24,
                            "feature_code": "PPL", "population": 5000, "id": 1},
                           {"name": "Foxborough", "admin1": "Massachusetts", "latitude": 42.0, "longitude": -71.0,
                            "feature_code": "ADM3", "population": 9000, "id": 2},
                           {"name": "Foxborough", "admin1": "Ohio", "latitude": 41.5, "longitude": -83.6,
                            "feature_code": "PPL", "population": 99999, "id": 3}]}
        rows = W.candidates([game("g1"), game("g2", sid="ZZZ00")], get=lambda u: json.dumps(res).encode(), pause=0)
        self.assertEqual(rows[0]["status"], "CANDIDATE")
        self.assertEqual(rows[0]["latitude"], 42.06)
        self.assertEqual(rows[1]["status"], "NO_DATA")


class NeutralSite(unittest.TestCase):
    def test_neutral_games_excluded_from_backfill_and_samples(self):
        T = ["2024-12-01T%02d:00" % h for h in range(24)]
        g1, g2 = game("g1"), game("g2")
        g2["location"] = "Neutral"
        with tempfile.TemporaryDirectory() as d:
            rows, _ = W.backfill([g1, g2], {"BOS00": (42.0, -71.0)}, d,
                                 get=lambda u: prev_response(T, [5.0] * 24), pause=0)
        self.assertEqual([r["game_id"] for r in rows], ["g1"])
        weather = [dict(game_id="g1", status="OK", wind_mean_mph="5"),
                   dict(game_id="g2", status="OK", wind_mean_mph="5")]
        used, elig, miss = W.sample([g1, g2], weather, {"outdoors"}, "2024")
        self.assertEqual((len(used), elig, miss), (1, 1, 0))


class Stats(unittest.TestCase):
    def test_t_p_value_known(self):
        self.assertAlmostEqual(W.t_two_sided_p(2.0, 10), 0.07339, places=4)
        self.assertAlmostEqual(W.t_two_sided_p(2.228, 10), 0.05, places=3)
        self.assertAlmostEqual(W.t_quantile(0.025, 10), 2.228, places=3)

    def test_ols_slope_and_cluster_se_matches_hand_computation(self):
        y, x, c = [1.0, 2.0, 2.5, 4.0], [0.0, 1.0, 2.0, 3.0], ["a", "a", "b", "b"]
        f = W.ols_cluster(y, x, c)
        self.assertAlmostEqual(f["slope"], 0.95)
        self.assertAlmostEqual(f["intercept"], 0.95)
        self.assertEqual(f["df"], 1)
        # residuals: 0.05, 0.1, -0.35, 0.2 ; cluster scores a=(0.15, 0.1) b=(-0.15, -0.1)
        # (X'X)^-1 = [[0.7,-0.3],[-0.3,0.2]] ; CR1 adj = 2/1 * 3/2 = 3
        meat = [[0.045, 0.03], [0.03, 0.02]]
        inv = [[0.7, -0.3], [-0.3, 0.2]]
        vb = 3 * sum(inv[1][i] * meat[i][j] * inv[j][1] for i in range(2) for j in range(2))
        self.assertAlmostEqual(f["se"], vb ** 0.5)

    def test_degenerate_inputs_return_none(self):
        self.assertIsNone(W.ols_cluster([1, 2, 3], [1, 1, 1], ["a", "b", "c"]))
        self.assertIsNone(W.ols_cluster([1, 2, 3], [1, 2, 3], ["a", "a", "a"]))


class Verdict(unittest.TestCase):
    def build(self, slope_out, slope_dome, seasons=("2024", "2025"), weeks=12, drop=0):
        import random
        rnd = random.Random(7)
        games, weather, k = [], [], 0
        for s in seasons:
            for wk in range(1, weeks + 1):
                for j in range(8):
                    roof = "outdoors" if j < 6 else "dome"
                    wind = rnd.uniform(0, 25)
                    slope = slope_out if roof == "outdoors" else slope_dome
                    y = slope * wind + rnd.gauss(0, 3)
                    gid = f"g{k}"
                    k += 1
                    games.append(game(gid, season=s, week=str(wk), roof=roof,
                                      hs=str(40.5 + y), aw="0", total="40.5"))
                    status = "OK" if k > drop else "NO_DATA_HOURS_MISSING"
                    weather.append(dict(game_id=gid, status=status, wind_mean_mph=str(wind)))
        return games, weather

    def test_effect_detected_and_labelled(self):
        g, w = self.build(-0.6, 0.0)
        r = W.analyze(g, w)
        self.assertEqual(r["verdict"], "WIND_EFFECT_NOT_PRICED_NEGATIVE")
        self.assertEqual(r["market"], "NFLVERSE_TOTAL_LINE_NOT_DRAFTKINGS")

    def test_null_is_no_evidence(self):
        g, w = self.build(0.0, 0.0)
        self.assertEqual(W.analyze(g, w)["verdict"], "NO_EVIDENCE_MARKET_UNDERADJUSTS")

    def test_placebo_effect_confounds(self):
        g, w = self.build(-0.6, -0.6)
        self.assertEqual(W.analyze(g, w)["verdict"], "CONFOUNDED_PLACEBO")

    def test_missing_weather_over_ten_percent_is_inconclusive(self):
        g, w = self.build(-0.6, 0.0, seasons=("2025",), drop=40)
        self.assertEqual(W.analyze(g, w)["verdict"], "INCONCLUSIVE_COVERAGE")


if __name__ == "__main__":
    unittest.main()
