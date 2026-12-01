"""Synthetic checks: PBP aggregation, de-duplication, prior-only forecasts, eligibility."""
import csv, os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fit_cfb_prop_variance as V

COLS = ["game_id", "season", "week", "play_id"] + [f"{r}_{k}" for r in (
    "completion", "incompletion", "interception_thrown", "rush", "reception", "target")
    for k in ("player_id",)] + ["completion_yds", "rush_yds", "reception_yds"]


def csvfile(rows):
    p = os.path.join(tempfile.mkdtemp(), "player_stats_2020.csv")
    with open(p, "w", newline="") as f:
        w = csv.DictWriter(f, COLS); w.writeheader()
        for r in rows:
            w.writerow({**{c: "NA" for c in COLS}, **r})
    return p


def play(pid, week=1, gid="G1", **kw):
    return {"game_id": gid, "season": 2020, "week": week, "play_id": pid, **kw}


class Aggregate(unittest.TestCase):
    def test_pass_rush_rec_totals(self):
        g = V.aggregate(csvfile([
            play("1", completion_player_id="QB", completion_yds=12, reception_player_id="WR", reception_yds=12),
            play("2", incompletion_player_id="QB", target_player_id="WR"),
            play("3", interception_thrown_player_id="QB"),
            play("4", rush_player_id="RB", rush_yds=-3),
        ]))
        qb, wr, rb = g[(2020, 1, "G1", "QB")], g[(2020, 1, "G1", "WR")], g[(2020, 1, "G1", "RB")]
        self.assertEqual((qb["pass_yds"], qb["attempts"]), (12, 3))
        self.assertEqual((wr["rec_yds"], wr["receptions"], wr["targets"]), (12, 1, 2))
        self.assertEqual((rb["rush_yds"], rb["carries"]), (-3, 1))

    def test_duplicate_play_rows_counted_once(self):
        r = play("9", rush_player_id="RB", rush_yds=10)
        g = V.aggregate(csvfile([r, dict(r)]))
        self.assertEqual(g[(2020, 1, "G1", "RB")]["rush_yds"], 10)

    def test_missing_ids_skipped(self):
        g = V.aggregate(csvfile([play("1", rush_player_id="NA", rush_yds=50), {"season": "x"}]))
        self.assertEqual(dict(g), {})


def games(seq, stat="rush_yds", opp="carries", n_opp=8, player="RB"):
    return {(2020, w, f"G{w}", player): {stat: y, opp: n_opp} for w, y in seq}


class Forecast(unittest.TestCase):
    def rush(self, g):
        return [(f, y) for s, st, f, y in V.forecasts(g) if st == "rush_yds"]

    def test_prior_only(self):
        out = self.rush(games([(1, 40), (2, 60), (3, 50), (4, 999)]))
        ew = 40; ew = .35 * 60 + .65 * ew; ew = .35 * 50 + .65 * ew
        self.assertEqual(len(out), 1); self.assertAlmostEqual(out[0][0], ew); self.assertEqual(out[0][1], 999)

    def test_future_games_do_not_change_past_forecast(self):
        a = self.rush(games([(1, 40), (2, 60), (3, 50), (4, 70)]))
        b = self.rush(games([(1, 40), (2, 60), (3, 50), (4, 70), (5, 500)]))
        self.assertEqual(a[0], b[0])

    def test_role_collapse_is_scored_and_updates_next_forecast(self):
        g = games([(1, 40), (2, 60), (3, 50), (5, 70)])
        g[(2020, 4, "G4", "RB")] = {"rush_yds": 2, "carries": 1}
        out = self.rush(g)
        self.assertEqual([y for _, y in out], [2, 70])
        self.assertAlmostEqual(out[1][0], .35 * 2 + .65 * out[0][0])

    def test_current_opportunities_cannot_change_admission(self):
        history = games([(1, 40), (2, 60), (3, 50)])
        low = self.rush({**history, (2020, 4, "G4", "RB"): {"rush_yds": 0, "carries": 0}})
        high = self.rush({**history, (2020, 4, "G4", "RB"): {"rush_yds": 90, "carries": 20}})
        self.assertEqual(len(low), 1)
        self.assertEqual(low[0][0], high[0][0])
        self.assertEqual(low[0][1], 0)

    def test_prior_low_usage_blocks_even_a_high_usage_game(self):
        history = games([(1, 2), (2, 2), (3, 2)], n_opp=1)
        self.assertEqual(self.rush({**history, (2020, 4, "G4", "RB"): {"rush_yds": 90, "carries": 20}}), [])

    def test_two_games_same_week_refused(self):
        g = games([(1, 40), (2, 60), (3, 50), (4, 70)])
        g[(2020, 4, "G4b", "RB")] = {"rush_yds": 30, "carries": 8}
        self.assertEqual(self.rush(g), [])

    def test_pinned_constants_are_cfb_not_refit(self):
        self.assertEqual(V.CFB_PINNED_FRAC, {"rush_yds": 0.45, "rec_yds": 0.50, "pass_yds": 0.28, "receptions": 0.40})


class CommonSupport(unittest.TestCase):
    def test_common_support_preserves_outcomes_and_half_open_bins(self):
        rows = [(4., 0.), (10., 20.), (24., 0.), (25., 30.), (50., 1.)]
        bins = {(10, 25): [0., 1.], (50, 100): [0., 1.]}
        self.assertEqual(V.common_ratio_support(rows, bins), [rows[1], rows[2], rows[4]])

    def test_empty_support_is_explicit(self):
        self.assertEqual(V.common_ratio_support([(40., 0.)], {}), [])

    def test_all_distributions_score_identical_number_of_proxy_lines(self):
        bins = {(10, 25): [0., .5, 1., 2.]}
        shared = V.common_ratio_support([(12., 0.), (18., 20.), (40., 30.)], bins)
        self.assertEqual(V.evaluate(shared, lambda f: .5 * f)["n"],
                         V.evaluate(shared, bins=bins)["n"])


class WeekBootstrap(unittest.TestCase):
    def test_seeded_cluster_intervals_and_common_support(self):
        rows = [(2023, 1, 20., 0.), (2023, 1, 21., 0.),
                (2023, 2, 22., 0.), (2023, 3, 50., 50.)]
        bins = {(10, 25): [0.] * 100}
        first = V.paired_week_bootstrap(rows, bins, .5, draws=200, seed=7)
        second = V.paired_week_bootstrap(rows, bins, .5, draws=200, seed=7)
        self.assertEqual(first, second)
        self.assertEqual(first["clusters"], 2)
        self.assertEqual(first["n"], 15)
        self.assertLess(first["brier"]["ci95"][1], 0)
        self.assertLess(first["logloss"]["ci95"][1], 0)

    def test_single_week_cannot_claim_confidence(self):
        result = V.paired_week_bootstrap([(2023, 1, 20., 0.)],
                                         {(10, 25): [0., 1.]}, .5)
        self.assertEqual(result["state"], "INSUFFICIENT_CLUSTERS")
        self.assertNotIn("brier", result)

    def test_overlapping_training_and_holdout_rejected_before_io(self):
        with self.assertRaises(SystemExit):
            V.main(["unused", "--train", "2020-2023", "--holdout", "2023-2025"])


class SeasonCoverage(unittest.TestCase):
    def test_missing_required_season_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, "player_stats_2020.csv"), "w") as f:
                f.write("season,week,game_id,play_id\n")
            with self.assertRaises(SystemExit) as error:
                V.main([folder, "--train", "2020-2020", "--holdout", "2021-2021"])
            self.assertEqual(error.exception.code, 2)

    def test_empty_required_season_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            for year in (2020, 2021):
                with open(os.path.join(folder, f"player_stats_{year}.csv"), "w") as f:
                    f.write("season,week,game_id,play_id\n")
            with self.assertRaises(SystemExit) as error:
                V.main([folder, "--train", "2020-2020", "--holdout", "2021-2021"])
            self.assertEqual(error.exception.code, 2)

    def test_mislabeled_season_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            for year in (2020, 2021):
                with open(os.path.join(folder, f"player_stats_{year}.csv"), "w", newline="") as f:
                    w = csv.DictWriter(f, COLS)
                    w.writeheader()
                    w.writerow({**{c: "NA" for c in COLS},
                                **play("1", rush_player_id="RB", rush_yds=10),
                                "season": 2019 if year == 2020 else year})
            with self.assertRaises(SystemExit) as error:
                V.main([folder, "--train", "2020-2020", "--holdout", "2021-2021"])
            self.assertEqual(error.exception.code, 2)


class ReviewDiagnostics(unittest.TestCase):
    def test_power_comparison_matches_equivalent_fixed_scale(self):
        rows = [(2023, 1, 20., 0.), (2023, 2, 21., 25.), (2023, 3, 50., 0.)]
        bins = {(10, 25): [0., .5, 1., 2.]}
        fixed = V.paired_week_bootstrap(rows, bins, .5, draws=50)
        power = V.paired_week_bootstrap(rows, bins, .9, draws=50, power=(.5, 1.))
        self.assertEqual(power["direction"], "EMPIRICAL_MINUS_POWER_NORMAL")
        self.assertEqual(fixed["n"], power["n"])
        self.assertEqual(fixed["brier"], power["brier"])
        self.assertEqual(fixed["logloss"], power["logloss"])

    def test_collision_reports_entire_dropped_history(self):
        g = games([(1, 40), (2, 60), (3, 50), (4, 70)])
        g[(2020, 4, "G4b", "RB")] = {"rush_yds": 30, "carries": 8}
        d = {}
        self.assertEqual(V.forecasts(g, diagnostics=d), [])
        self.assertEqual(d["dropped_players"], 1)
        self.assertEqual(d["dropped_player_games"], 5)
        self.assertEqual(d["dropped_player_games_by_season"], {2020: 5})
        self.assertEqual(d["colliding_player_weeks"], {"2020:4": 1})
        self.assertEqual(d["season_type_resolution"], "UNVERIFIED_NO_SCHEDULE_JOIN")


class ScheduleChronology(unittest.TestCase):
    def setUp(self):
        from datetime import datetime, timedelta, timezone
        self.start = datetime(2020, 9, 1, tzinfo=timezone.utc)
        self.delta = timedelta
        self.games = games([(1, 40), (2, 60), (3, 50), (4, 70)])
        self.schedule = {(2020, f"G{i}"): (self.start + timedelta(days=7*i), "regular")
                         for i in range(1, 5)}

    def test_postseason_week_reset_does_not_erase_prior_predictions(self):
        before = V.schedule_forecasts(self.games, self.schedule, {})
        g = dict(self.games)
        g[(2020, 1, "BOWL", "RB")] = {"rush_yds": 99, "carries": 8}
        schedule = dict(self.schedule)
        schedule[(2020, "BOWL")] = (self.start + self.delta(days=120), "postseason")
        d = {}
        after = V.schedule_forecasts(g, schedule, d)
        self.assertEqual(after[:len(before)], before)
        self.assertEqual(d["joined_by_season_type"]["2020:postseason"], 1)
        self.assertEqual(d["truncated_player_games"], 0)
        self.assertEqual(after[-1][3], 99)

    def test_future_short_gap_retains_earlier_forecasts(self):
        before = V.schedule_forecasts(self.games, self.schedule, {})
        g = dict(self.games)
        g[(2020, 5, "G5", "RB")] = {"rush_yds": 500, "carries": 99}
        schedule = dict(self.schedule)
        schedule[(2020, "G5")] = (self.schedule[(2020, "G4")][0] + self.delta(hours=1), "regular")
        d = {}
        self.assertEqual(V.schedule_forecasts(g, schedule, d), before)
        self.assertEqual(d["truncated_player_games"], 1)

    def test_missing_join_fails_closed(self):
        d = {}
        with self.assertRaisesRegex(ValueError, "UNJOINED_PLAYER_GAMES"):
            V.schedule_forecasts(self.games, {}, d)
        self.assertEqual(d["unjoined_player_games"], 4)
        self.assertEqual(len(d["unjoined_games"]), 4)
        self.assertEqual(d["unjoined_games"][0]["reason"], "GAME_ID_ABSENT")
        with self.assertRaisesRegex(ValueError, "UNJOINED_PLAYER_GAMES"):
            V.schedule_forecasts(self.games, {}, d, rejected={(2020, "G1"): "KICKOFF_TBD_OR_UNKNOWN"})
        self.assertEqual(d["unjoined_games"][0]["reason"], "KICKOFF_TBD_OR_UNKNOWN")

    def test_schedule_blob_verification_and_timezone(self):
        import hashlib
        from pathlib import Path
        raw = (b"game_id,season,season_type,start_date,completed,start_time_tbd\n"
               b"G1,2020,regular,2020-09-01T12:00:00-05:00,TRUE,FALSE\n")
        digest = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "cfb_schedules_2020.csv"
            p.write_bytes(raw)
            schedule, hashes = V.load_schedule(folder, [2020], {2020: digest})
            self.assertEqual(schedule[(2020, "G1")][0].hour, 17)
            self.assertEqual(hashes["2020"]["sha256"], hashlib.sha256(raw).hexdigest())
            p.write_bytes(raw + b"\n")
            with self.assertRaisesRegex(ValueError, "SCHEDULE_BLOB_MISMATCH"):
                V.load_schedule(folder, [2020], {2020: digest})


if __name__ == "__main__":
    unittest.main()
