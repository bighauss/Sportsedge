"""F1-F3 regression tests for engine/nfl_build_board.py (PR #473).

F1 (point-in-time): inputs must carry provenance stamps (projections
asof_ts/producer/model/game_date; lines game_start/capture_time_ct) and are
validated against a forecast cutoff and the game's kickoff. The poison
cases are the acceptance test: a game's final score substituted as its
projection, or timestamps forged/backdated, must be rejected with the
reason recorded -- never silently change the board.
F2 (lineage): every emitted row carries event_id, game_date, player_id,
forecast_created_at, runner_id/version, git_sha, model_pin,
feature_snapshot_id, feature_asof_timestamp, line_capture_time_ct,
schema_version and run_id, plus a run manifest. Rows whose lineage cannot
be completed do not emit.
F3 (join-native emission): the runner also writes a picks CSV in the
Phase 0 close-joiner's vocabulary. The join test runs the real joiner
against a verbatim excerpt of the Dec 6, 2026 SNF closing capture
(tests/fixtures/nfl_close_20261206_hou_pit.csv -- the full HOU Texans @
PIT Steelers subset of captures_20261206/nfl_props_20261206_night_wave2.csv,
SHA-256 9eaac573457aba62b5abe70569dea3a6ff65ae0c885cdf00323be3825c5a1394)
and requires zero UNPARSEABLE rows. It skips when the Phase 0 joiner
(workspace audit_reconciliation_20261206/phase0) is not present.

Run: python -m unittest tests.test_nfl_build_board -v
"""
import csv, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "engine" / "nfl_build_board.py"
FIXTURE_CLOSE = ROOT / "tests" / "fixtures" / "nfl_close_20261206_hou_pit.csv"
CUTOFF = "2026-12-06T19:00:00-06:00"
KICKOFF = "2026-12-06T19:20:00-06:00"
CAPTURE = "2026-12-06T18:52:00-06:00"
ASOF = "2026-12-06T17:00:00-06:00"

PROJ_HEAD = ["home", "away", "home_proj", "away_proj",
             "game_date", "asof_ts", "producer", "model"]
LINE_HEAD = ["home", "away", "market", "line", "price_a", "price_b",
             "player", "team", "proj", "sgp", "side",
             "game_start", "capture_time_ct", "book"]

PROJ_G1 = ["PIT Steelers", "HOU Texans", "22.8", "18.6",
           "2026-12-06", ASOF, "test_builder", "test_model_v1"]
PROJ_G2 = ["MIA Dolphins", "BUF Bills", "20.0", "24.0",
           "2026-12-07", ASOF, "test_builder", "test_model_v1"]


def line(home, away, market, line_, pa, pb, player="", team="", proj="",
         start=KICKOFF, capture=CAPTURE):
    return [home, away, market, line_, pa, pb, player, team, proj, "", "",
            start, capture, "DraftKings"]


SPREAD_G1 = line("PIT Steelers", "HOU Texans", "SPREAD", "-2.5", "-110", "-110")
TOTAL_G1 = line("PIT Steelers", "HOU Texans", "TOTAL", "36.5", "-111", "-108")
PROP_G1 = line("PIT Steelers", "HOU Texans", "PASS_YDS", "219.5", "-112", "-112",
               "C.J. Stroud", "HOU Texans", "224.0")
SPREAD_G2 = line("MIA Dolphins", "BUF Bills", "SPREAD", "3.5", "-110", "-110",
                 start="2026-12-07T19:15:00-06:00", capture=CAPTURE)


def run_board(proj_rows, line_rows, cutoff=CUTOFF, proj_head=PROJ_HEAD,
              line_head=LINE_HEAD):
    d = tempfile.mkdtemp()
    pp, lp, out = (os.path.join(d, n) for n in ("p.csv", "l.csv", "b.csv"))
    with open(pp, "w", newline="") as f:
        w = csv.writer(f); w.writerow(proj_head); w.writerows(proj_rows)
    with open(lp, "w", newline="") as f:
        w = csv.writer(f); w.writerow(line_head); w.writerows(line_rows)
    cmd = [sys.executable, str(SCRIPT), pp, lp, out]
    if cutoff is not None:
        cmd += ["--cutoff", cutoff]
    r = subprocess.run(cmd, capture_output=True, text=True)
    def read_csv(path):
        if not os.path.exists(path):
            return []
        with open(path, newline="") as fh:
            return list(csv.DictReader(fh))
    board = read_csv(out)
    picks = read_csv(out[:-4] + ".picks.csv")
    man_path = out[:-4] + ".manifest.json"
    manifest = {}
    if os.path.exists(man_path):
        with open(man_path) as fh:
            manifest = json.load(fh)
    return board, picks, manifest, r.stdout + r.stderr


class LineageTests(unittest.TestCase):
    def test_clean_board_rows_carry_full_lineage_and_manifest(self):
        board, picks, manifest, log = run_board(
            [PROJ_G1, PROJ_G2], [SPREAD_G1, TOTAL_G1, PROP_G1, SPREAD_G2])
        self.assertEqual(len(board), 4, log)
        self.assertEqual(manifest["counts"]["rejected"], 0, log)
        for row in board:
            for f in ("event_id", "game_date", "forecast_created_at",
                      "runner_id", "runner_version", "model_pin",
                      "feature_snapshot_id", "feature_asof_timestamp",
                      "line_capture_time_ct", "schema_version", "run_id"):
                self.assertTrue(row[f], f"{f} empty on {row}")
            self.assertEqual(row["schema_version"], "2")
            self.assertEqual(row["model_pin"], "test_builder/test_model_v1")
            self.assertEqual(row["forecast_created_at"], CUTOFF)
            self.assertEqual(row["run_id"], manifest["run_id"])
        g1 = [r for r in board if r["home"] == "PIT Steelers"]
        self.assertTrue(all(r["event_id"] ==
                            "NFL_20261206_hou-texans_at_pit-steelers"
                            for r in g1))
        prop = [r for r in board if r["player"] == "C.J. Stroud"][0]
        self.assertEqual(prop["player_id"], "c-j-stroud")
        self.assertEqual(manifest["outputs"]["board"]["rows"], 4)
        for kind in ("board", "picks"):
            with open(manifest["outputs"][kind]["path"], newline="") as fh:
                header = next(csv.reader(fh))
            self.assertEqual(len(header), len(set(header)),
                             f"duplicate columns in {kind} header: {header}")
        import hashlib
        with open(manifest["outputs"]["board"]["path"], "rb") as fh:
            board_bytes = fh.read()
        self.assertEqual(manifest["outputs"]["board"]["sha256"],
                         hashlib.sha256(board_bytes).hexdigest())

    def test_missing_provenance_never_emits(self):
        # Projections without the provenance columns at all (the pre-fix schema).
        board, _, manifest, log = run_board(
            [["PIT Steelers", "HOU Texans", "22.8", "18.6"]],
            [SPREAD_G1], proj_head=["home", "away", "home_proj", "away_proj"])
        self.assertEqual(board, [], log)
        self.assertIn("projections missing provenance",
                      manifest["rejected"][0]["reason"])
        # Projections stamped but missing `model`: model_pin cannot be formed.
        board, _, manifest, log = run_board(
            [PROJ_G1[:7] + [""]], [SPREAD_G1],
            proj_head=PROJ_HEAD)
        self.assertEqual(board, [], log)
        self.assertIn("model", manifest["rejected"][0]["reason"])
        # One lines row missing its capture stamp: only that row is rejected.
        bad_total = line("PIT Steelers", "HOU Texans", "TOTAL", "36.5",
                         "-111", "-108", capture="")
        board, _, manifest, log = run_board(
            [PROJ_G1], [SPREAD_G1, bad_total])
        self.assertEqual(len(board), 1, log)
        self.assertIn("capture_time_ct", manifest["rejected"][0]["reason"])


class PoisonTests(unittest.TestCase):
    def test_final_score_projection_stamped_after_kickoff_rejected(self):
        # The audit's poison: the game's final score (HOU 10, PIT 13) as the
        # projection, stamped truthfully after the game.
        poison = ["PIT Steelers", "HOU Texans", "13", "10",
                  "2026-12-06", "2026-12-06T23:30:00-06:00",
                  "test_builder", "test_model_v1"]
        board, _, manifest, log = run_board([poison], [SPREAD_G1, PROP_G1])
        self.assertEqual(board, [], log)
        self.assertTrue(all("at or after kickoff" in r["reason"]
                            for r in manifest["rejected"]))

    def test_forged_pregame_stamp_cannot_rebuild_a_started_game(self):
        # Final score as projection with a FORGED pre-kickoff as-of stamp,
        # built with the default cutoff (build time, after the game).
        forged = ["KC Chiefs", "DEN Broncos", "24", "17",
                  "2025-12-07", "2025-12-07T17:00:00-06:00",
                  "test_builder", "test_model_v1"]
        old_line = line("KC Chiefs", "DEN Broncos", "SPREAD", "-3.5",
                        "-110", "-110", start="2025-12-07T19:20:00-06:00",
                        capture="2025-12-07T18:52:00-06:00")
        board, _, manifest, log = run_board([forged], [old_line], cutoff=None)
        self.assertEqual(board, [], log)
        self.assertIn("forecast cutoff", manifest["rejected"][0]["reason"])

    def test_line_captured_after_kickoff_rejected(self):
        late = line("PIT Steelers", "HOU Texans", "TOTAL", "36.5",
                    "-111", "-108", capture="2026-12-06T20:00:00-06:00")
        board, _, manifest, log = run_board([PROJ_G1], [SPREAD_G1, late])
        self.assertEqual(len(board), 1, log)
        self.assertIn("at or after kickoff", manifest["rejected"][0]["reason"])

    def test_line_captured_after_cutoff_rejected(self):
        early = line("PIT Steelers", "HOU Texans", "SPREAD", "-2.5",
                     "-110", "-110", capture="2026-12-06T17:30:00-06:00")
        late = line("PIT Steelers", "HOU Texans", "TOTAL", "36.5",
                    "-111", "-108", capture="2026-12-06T18:30:00-06:00")
        board, _, manifest, log = run_board(
            [PROJ_G1], [early, late], cutoff="2026-12-06T18:00:00-06:00")
        self.assertEqual(len(board), 1, log)
        self.assertIn("after forecast cutoff", manifest["rejected"][0]["reason"])

    def test_projection_asof_after_cutoff_rejected(self):
        future = ["PIT Steelers", "HOU Texans", "22.8", "18.6",
                  "2026-12-06", "2026-12-06T19:05:00-06:00",
                  "test_builder", "test_model_v1"]
        board, _, manifest, log = run_board([future], [SPREAD_G1])
        self.assertEqual(board, [], log)
        self.assertIn("after forecast cutoff", manifest["rejected"][0]["reason"])


class MarketVocabularyTests(unittest.TestCase):
    def test_variants_normalize_and_unknown_rejected(self):
        rows = [
            line("PIT Steelers", "HOU Texans", "Pass Yds", "219.5",
                 "-112", "-112", "C.J. Stroud", "HOU Texans", "224.0"),
            line("PIT Steelers", "HOU Texans", "Passing Yards", "219.5",
                 "-112", "-112", "C.J. Stroud", "HOU Texans", "224.0"),
            line("PIT Steelers", "HOU Texans", "RUSH + REC YDS", "45.5",
                 "-110", "-110", "Jaylen Warren", "PIT Steelers", "47.0"),
            line("PIT Steelers", "HOU Texans", "TEAM TOTAL", "16.5",
                 "-135", "+105", team="PIT Steelers"),
            line("PIT Steelers", "HOU Texans", "GARBAGE MARKET", "1.5",
                 "-110", "-110", "C.J. Stroud", "HOU Texans", "2.0"),
        ]
        board, _, manifest, log = run_board([PROJ_G1], rows)
        self.assertEqual([r["market"] for r in board],
                         ["PASS_YDS", "PASS_YDS", "RUSH_REC_YDS", "HOME_TT"],
                         log)
        self.assertEqual(len(manifest["rejected"]), 1)
        self.assertIn("unknown market", manifest["rejected"][0]["reason"])

    def test_existing_validations_preserved(self):
        cases = [
            ("nonfinite projection",
             ["PIT Steelers", "HOU Texans", "NaN", "18.6",
              "2026-12-06", ASOF, "test_builder", "test_model_v1"],
             [SPREAD_G1]),
            ("malformed price", PROJ_G1,
             [line("PIT Steelers", "HOU Texans", "SPREAD", "-2.5",
                   "abc", "-110")]),
            ("invalid odds band +50/-50", PROJ_G1,
             [line("PIT Steelers", "HOU Texans", "PASS_YDS", "219.5",
                   "+50", "-50", "C.J. Stroud", "HOU Texans", "224.0")]),
            ("yardage line < 1.5", PROJ_G1,
             [line("PIT Steelers", "HOU Texans", "PASS_YDS", "1.0",
                   "-110", "-110", "C.J. Stroud", "HOU Texans", "224.0")]),
            ("prop team not in game", PROJ_G1,
             [line("PIT Steelers", "HOU Texans", "PASS_YDS", "219.5",
                   "-110", "-110", "C.J. Stroud", "KC Chiefs", "224.0")]),
            ("nonfinite line", PROJ_G1,
             [line("PIT Steelers", "HOU Texans", "SPREAD", "NaN",
                   "-110", "-110")]),
        ]
        for name, proj, rows in cases:
            with self.subTest(name=name):
                board, _, manifest, log = run_board([proj], rows)
                self.assertEqual(board, [], f"{name}: {log}")
                self.assertTrue(manifest["rejected"], name)


class PicksJoinTests(unittest.TestCase):
    def test_picks_join_real_close_with_zero_unparseable(self):
        phase0 = os.environ.get("SPORTSEDGE_PHASE0") or str(
            ROOT.parent / "audit_reconciliation_20261206" / "phase0")
        if not os.path.exists(os.path.join(phase0, "close_join.py")):
            self.skipTest(f"Phase 0 close-joiner not present at {phase0}")
        sys.path.insert(0, phase0)
        import close_join
        board, picks, manifest, log = run_board(
            [PROJ_G1, PROJ_G2], [SPREAD_G1, TOTAL_G1, PROP_G1, SPREAD_G2])
        self.assertEqual(len(board), 4, log)
        # Both sides of each two-sided row: 2 (spread) + 2 (total)
        # + 2 (prop) + 2 (game-2 spread) = 8 picks rows.
        self.assertEqual(len(picks), 8, log)
        self.assertIn("C.J. Stroud Over 219.5 Pass Yds",
                      [p["pick"] for p in picks])
        close_rows = close_join.read_capture(str(FIXTURE_CLOSE))
        joined, counts, _ = close_join.join_rows(picks, close_rows)
        self.assertEqual(counts["UNPARSEABLE"], 0, dict(counts))
        by_pick = {r["pick"]: r["join_status"] for r in joined}
        for pick in ("PIT Steelers -2.5", "HOU Texans +2.5",
                     "Over 36.5", "Under 36.5",
                     "C.J. Stroud Over 219.5 Pass Yds",
                     "C.J. Stroud Under 219.5 Pass Yds"):
            self.assertEqual(by_pick[pick], "JOINED", by_pick)
        # Game 2 is absent from the closing capture: NO_CLOSE_POSTED,
        # reported, never folded into UNPARSEABLE.
        for pick in ("MIA Dolphins +3.5", "BUF Bills -3.5"):
            self.assertEqual(by_pick[pick], "NO_CLOSE_POSTED", by_pick)


if __name__ == "__main__":
    unittest.main()
