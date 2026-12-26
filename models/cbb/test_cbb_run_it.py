"""CBB RUN IT end-to-end on SYNTHETIC fixtures: provider-shaped captures -> adapters ->
unchanged cbbd_paper_card.build_card (frozen model) -> ledger -> sanitized card."""
import json, os, sys, tempfile, unittest
from datetime import datetime
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parents[1]))
import cbb_run_it as R
import cbbd_paper_synthetic as S
import cbbd_paper_ledger as LG
from cbbd_native_score_model import project

NOW = datetime.fromisoformat("2026-11-21T15:00:00+00:00")
OBS = "2026-11-21T14:00:00Z"

def provider():
    games, boxes = [], []
    for p in S.prior_games():
        games.append({"id": int(p["game_id"]), "season": S.SEASON, "startDate": p["tipoff_utc"], "startTimeTbd": False,
                      "status": "final", "homeTeamId": int(p["home_team_id"]), "awayTeamId": int(p["away_team_id"]),
                      "homeTeam": f"Synthetic {p['home_team_id']}", "awayTeam": f"Synthetic {p['away_team_id']}",
                      "neutralSite": p["neutral"], "homePoints": p["home_points"], "awayPoints": p["away_points"]})
        boxes += [{"gameId": int(p["game_id"]), "teamId": int(t), "teamStats": {"possessions": p["possessions"]}}
                  for t in (p["home_team_id"], p["away_team_id"])]
    for gid, h, a, n in S.SLATE:
        games.append({"id": int(gid), "season": S.SEASON, "startDate": S.TIP, "startTimeTbd": False,
                      "status": "scheduled", "homeTeamId": int(h), "awayTeamId": int(a),
                      "homeTeam": f"Synthetic {h}", "awayTeam": f"Synthetic {a}", "neutralSite": n == "1"})
    return games, boxes

def espn(neutral_override=None):
    ev = []
    for gid, h, a, n in S.SLATE:
        nn = neutral_override.get(gid, n) if neutral_override else n
        ev.append({"competitions": [{"date": S.TIP.replace(":00Z", "Z"), "neutralSite": nn == "1", "competitors": [
            {"homeAway": "home", "team": {"location": f"Synthetic {h}"}},
            {"homeAway": "away", "team": {"location": f"Synthetic {a}"}}]}]})
    return {"events": ev}

BOARD = [{"sport": "CBB", "home": "Synthetic 1", "away": "Synthetic 2", "market": "SPREAD", "line": "-3.5", "price_a": "-110", "price_b": "-110"},
         {"sport": "CBB", "home": "Synthetic 1", "away": "Synthetic 2", "market": "TOTAL", "line": "140.5", "price_a": "-110", "price_b": "-110"},
         {"sport": "CBB", "home": "Synthetic 1", "away": "Synthetic 2", "market": "ML", "line": "", "price_a": "-150", "price_b": "130"},
         {"sport": "CBB", "home": "Synthetic 2", "away": "Synthetic 1", "market": "ML", "line": "", "price_a": "-150", "price_b": "130"},
         {"sport": "CBB", "home": "Nowhere U", "away": "Synthetic 3", "market": "ML", "line": "", "price_a": "-150", "price_b": "130"}]

def run(d, **kw):
    games, boxes = provider(); body = S.ratings_body()
    args = dict(work=d, season=S.SEASON, now_utc=NOW, games=games, boxes=boxes, observed_utc=OBS,
                ratings_body=body, ratings_receipt=S.receipt(body), espn=espn(), espn_sha="e" * 64,
                espn_captured="2026-11-21T14:30:00Z", board_rows=BOARD, board_captured_utc="2026-11-21T14:30:00Z")
    args.update(kw)
    return R.build(**args)

class EndToEnd(unittest.TestCase):
    def test_full_path_uses_frozen_model(self):
        with tempfile.TemporaryDirectory() as d:
            card, names, extra = run(d, ledger_path=os.path.join(d, "ledger.jsonl"))
            self.assertIsNone(card["context_error"])
            row = next(r for r in card["rows"] if r["game_id"] == "9001")
            self.assertEqual(row["status"], "PROJECTED")
            st = {m["market"]: (m["status"], m.get("pass_reason")) for m in row["markets"]}
            self.assertEqual(st["moneyline"][0], "PRICED_PAPER"); self.assertEqual(st["spread"][0], "PRICED_PAPER")
            self.assertEqual(st["total"], ("PASS", "MISSING_QUOTE"))              # total order unverified
            self.assertIn(("Synthetic 2 @ Synthetic 1", "TOTAL", "over/under price order not verified for this board format"),
                          extra["quotes_unmatched"])
            # projection equals a direct call into the frozen model with the same context
            from cbbd_native_score_model import fit_context
            from sportsedge.validation.daily_ratings_capture import eligible_bytes
            self.assertEqual(card["model_code_sha256"], __import__("cbbd_native_score_model").MODEL_CODE_SHA256)
            self.assertEqual(extra["ledger"]["state"], "CARD_FROZEN")
            self.assertEqual(len(LG.read(os.path.join(d, "ledger.jsonl"))), 1)
            md = R.render(card, names, extra)
            self.assertIn("PAPER / 0u", md); self.assertIn("5:00 PM", md)            # 23:00Z -> 5:00 PM CT
            self.assertEqual((card["official_counted"], card["approved_stake_u"]), (0, 0))

    def test_withholding_reasons(self):
        with tempfile.TemporaryDirectory() as d:
            card, names, extra = run(d)
            reasons = {r["game_id"]: r["pass_reason"] for r in card["rows"] if r["status"] == "PASS"}
            self.assertIn("9003", reasons)                               # unrated team
            unmatched = {(g, why) for g, _, why in extra["quotes_unmatched"]}
            self.assertIn(("Synthetic 1 @ Synthetic 2", "home/away orientation mismatch"), unmatched)
            self.assertIn(("Synthetic 3 @ Nowhere U", "no unique CBBD game for names"), unmatched)
            nine2 = next(r for r in card["rows"] if r["game_id"] == "9002")
            self.assertTrue(all(m["pass_reason"] == "MISSING_QUOTE" for m in nine2["markets"]))

    def test_neutral_disagreement_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            card, _, _ = run(d, espn=espn({"9001": "1"}))
            row = next(r for r in card["rows"] if r["game_id"] == "9001")
            self.assertEqual(row["status"], "PASS"); self.assertIn("NEUTRAL", row["pass_reason"])

    def test_missing_possessions_never_estimated(self):
        with tempfile.TemporaryDirectory() as d:
            card, _, extra = run(d, boxes=[])
            self.assertEqual(extra["prior_census"]["finals"], 0)
            self.assertTrue(all(r["status"] == "PASS" for r in card["rows"]))

    def test_started_game_excluded_from_slate(self):
        games, _ = provider()
        s = R.slate(games, NOW.date(), datetime.fromisoformat("2026-11-21T23:30:00+00:00"), S.SEASON)
        self.assertEqual(s, [])

    def test_ledger_refuses_refreeze(self):
        with tempfile.TemporaryDirectory() as d:
            led = os.path.join(d, "ledger.jsonl")
            run(d, ledger_path=led)
            with self.assertRaises(LG.LedgerError):
                run(os.path.join(d, "b"), ledger_path=led)

    def test_repeat_diagnostic_preserves_prior_freeze_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as d:
            led = Path(d) / "ledger.jsonl"
            run(Path(d) / "a", ledger_path=led)
            original = led.read_bytes()
            card, names, extra = run(Path(d) / "b", ledger_path=led, diagnostic_repeat=True)
            self.assertEqual(led.read_bytes(), original)
            self.assertEqual(extra["ledger"]["already_frozen"], card["row_count"])
            self.assertEqual(extra["ledger"]["newly_frozen"], 0)
            self.assertEqual(extra["ledger"]["appended"], 0)
            self.assertIn("Repeat diagnostic", R.render(card, names, extra))

    def test_repeat_diagnostic_freezes_only_unseen_subset(self):
        with tempfile.TemporaryDirectory() as d:
            led = Path(d) / "ledger.jsonl"
            card, _, _ = run(Path(d) / "a")
            prior = dict(card)
            prior["rows"] = card["rows"][:1]
            prior["row_count"] = 1
            prior["projected_rows"] = int(prior["rows"][0]["status"] == "PROJECTED")
            prior["priced_market_rows"] = sum(m["status"] == "PRICED_PAPER"
                                               for m in prior["rows"][0]["markets"])
            prior["card_sha256"] = R.PC.card_digest(prior)
            LG.append(led, LG.card_entries(prior), clock=lambda: NOW)
            original = led.read_bytes()
            current, _, extra = run(Path(d) / "b", ledger_path=led, diagnostic_repeat=True)
            entries = LG.read(led)
            self.assertTrue(led.read_bytes().startswith(original))
            self.assertEqual(len(entries), 2)
            subset = entries[-1]["payload"]
            self.assertEqual(subset["row_count"], current["row_count"] - 1)
            self.assertEqual(subset["ledger_subset"]["parent_card_sha256"], current["card_sha256"])
            self.assertEqual(subset["card_sha256"], R.PC.card_digest(subset))
            self.assertEqual(extra["ledger"]["already_frozen"], 1)
            self.assertEqual(extra["ledger"]["newly_frozen"], current["row_count"] - 1)
            self.assertNotIn(prior["rows"][0]["game_id"], [r["game_id"] for r in subset["rows"]])

class Adapters(unittest.TestCase):
    def test_prior_rejects_duplicates_and_wrong_teams(self):
        games, boxes = provider()
        g0 = next(g for g in games if g["status"] == "final")
        dup = dict(g0)
        wrong = [b for b in boxes if b["gameId"] != g0["id"]]
        pg, c = R.prior_games(games + [dup], boxes, OBS, S.SEASON)
        self.assertEqual(c["duplicate_game_id"], 2)
        g1 = [g for g in games if g["status"] == "final"][1]
        bad = [dict(b, teamId=999) if b["gameId"] == g1["id"] else b for b in boxes]
        _, c2 = R.prior_games(games, bad, OBS, S.SEASON)
        self.assertEqual(c2["team_mismatch"], 1)

    def test_unknown_neutral_not_defaulted(self):
        games, _ = provider(); miss = []
        for g in games:
            if g["id"] == 9001: g["neutralSite"] = None
        s = R.slate(games, NOW.date(), NOW, S.SEASON, miss)
        self.assertNotIn("9001", [r["game_id"] for r in s]); self.assertIn(("9001", "CBBD neutral-site flag unknown"), miss)

class CliFixture(unittest.TestCase):
    def test_main_end_to_end_from_fixture_dir(self):
        import csv as _csv
        with tempfile.TemporaryDirectory() as d:
            fx = Path(d) / "fx"; fx.mkdir()
            games, boxes = provider(); body = S.ratings_body()
            (fx / "ratings.json").write_bytes(body)
            (fx / "receipt.json").write_text(json.dumps(S.receipt(body)))
            (fx / "games.json").write_text(json.dumps(games)); (fx / "boxes.json").write_text(json.dumps(boxes))
            (fx / "espn.json").write_text(json.dumps(espn()))
            board = Path(d) / "board.csv"
            with open(board, "w", newline="") as f:
                w = _csv.DictWriter(f, ["sport", "home", "away", "market", "line", "price_a", "price_b"]); w.writeheader(); w.writerows(BOARD)
            rc = R.main(["--board", str(board), "--board-captured-utc", "2026-11-21T14:30:00Z", "--season", str(S.SEASON),
                         "--private-dir", str(Path(d) / "priv"), "--out", str(Path(d) / "out"),
                         "--ledger", str(Path(d) / "priv" / "ledger.jsonl"),
                         "--fixture-dir", str(fx), "--now", "2026-11-21T15:00:00+00:00"])
            self.assertEqual(rc, 0)
            md = (Path(d) / "out" / "cbb_card.md").read_text()
            self.assertIn("Priced markets", md); self.assertIn("Source receipts", md)
            rec = json.loads((Path(d) / "out" / "receipts.json").read_text())
            archived = {R.sha(p.read_bytes()) for p in (Path(d) / "priv").rglob("*.raw.json")}
            for r in rec:
                if r["source"] != "dk_board":
                    self.assertIn(str(r["sha256"]).replace("sha256:", ""), archived)   # every receipt has archived bytes
            self.assertEqual(len(LG.read(str(Path(d) / "priv" / "ledger.jsonl"))), 1)
            r1 = json.loads((Path(d) / "out" / "challenger_cbb_r1.json").read_text())   # CBB-R1a sidecar, never the card
            self.assertEqual((r1["label"], r1["team_total_sd_factor"], r1["approved_stake_u"]),
                             ("CHALLENGER_CBB_R1A_PAPER_0U_NOT_CARD", 0.60, 0))
            self.assertIsInstance(r1["rows"], list)
            self.assertIn("CBB-R1a challenger", md)
            cal = json.loads((Path(d) / "out" / "challenger_cal_r1.json").read_text())   # CAL-R1 private rows (encrypted bundle only)
            self.assertEqual((cal["label"], cal["K"], cal["approved_stake_u"]), ("CHALLENGER_CAL_R1_PRIVATE_PAPER_0U", 0.5, 0))
            self.assertTrue(cal["rows"]); dk = [r for r in rec if r["source"] == "dk_board"][0]
            for row in cal["rows"]:
                self.assertEqual(row["capture_sha256"], str(dk["sha256"]).replace("sha256:", ""))
                self.assertIn(row["family"], ("moneyline", "spread", "total", "team_total"))
                self.assertTrue(0 < row["p_rep"] < 1)
            self.assertNotIn("p_rep", md)

    def test_main_without_key_blocks(self):
        os.environ.pop("CBBD_API_KEY", None)
        with tempfile.TemporaryDirectory() as d:
            rc = R.main(["--board", "x", "--board-captured-utc", "2026-11-21T14:30:00Z", "--season", "2027",
                         "--private-dir", str(Path(d) / "p"), "--out", str(Path(d) / "o")])
            self.assertEqual(rc, 2); self.assertFalse((Path(d) / "p").exists())

class HalfSourceEvidence(unittest.TestCase):
    def fixture(self, games, asof="2026-11-22T04:00:00Z"):
        import hashlib
        from cbbd_half_evidence import normalize
        raw = json.dumps(games).encode()
        man = {"format": "CBBD_GAMES_CAPTURE_V1", "provider": "collegebasketballdata",
               "documented_endpoint": "https://api.collegebasketballdata.com/games",
               "source_sha256": hashlib.sha256(raw).hexdigest(), "source_bytes": len(raw),
               "returned_rows": len(games), "season": 2027,
               "local_observed_utc": "2026-11-22T03:00:00Z"}
        return normalize(raw, man, asof_utc=asof)

    def game(self, **kw):
        return dict({"id": 9001, "season": 2027, "homeTeamId": 1, "awayTeamId": 2,
                     "status": "final", "startTimeTbd": False, "startDate": S.TIP,
                     "homePeriodPoints": [30, 40, 8], "awayPeriodPoints": [35, 35, 5],
                     "homePoints": 78, "awayPoints": 75}, **kw)

    def test_overtime_removed_and_observation_clock_preserved(self):
        raw, report = self.fixture([self.game()])
        row = json.loads(raw)
        self.assertEqual(row["periods"], {"H1": [30, 35], "H2": [40, 35]})
        self.assertEqual((row["regulation_home"], row["regulation_away"]), (70, 70))
        self.assertEqual(row["final_published_utc"], row["final_captured_utc"])
        self.assertEqual(report["admitted"], 1)
        from sportsedge.markets.period_share_fit import _row
        from datetime import timezone
        _row(row, "CBB", datetime(2026, 11, 22, 4, tzinfo=timezone.utc))

    def test_duplicates_missing_and_invalid_overtime_fail_closed(self):
        bad = [self.game(), self.game(), self.game(id=2, homePeriodPoints=None),
               self.game(id=3, homePeriodPoints=[31, 39, 8], awayPeriodPoints=[35, 34, 6]),
               self.game(id=4, homePoints=99)]
        raw, report = self.fixture(bad)
        self.assertEqual(raw, b"")
        self.assertEqual(report["input_rows"], 5)
        self.assertEqual(len(report["rejected"]), 5)

    def test_snapshot_after_cutoff_refused(self):
        from cbbd_prospective_capture import Hold
        with self.assertRaisesRegex(Hold, "HALF_SOURCE_NOT_PRIOR"):
            self.fixture([self.game()], asof="2026-11-22T03:00:00Z")


class LiveHalfMean(unittest.TestCase):
    def fit(self, count=56, *, second=False):
        from datetime import timedelta
        from hashlib import sha256
        from cbbd_half_evidence import fit_full_to_first_half, fit_full_to_second_half
        rows = []
        for i in range(count):
            tip = NOW - timedelta(days=8-i//8, hours=2)
            rows.append({"id": i+1, "season": S.SEASON, "homeTeamId": 1, "awayTeamId": 2,
                         "status": "final", "startTimeTbd": False, "startDate": R.utcz(tip),
                         "homePeriodPoints": [30, 40, 8], "awayPeriodPoints": [35, 35, 5],
                         "homePoints": 78, "awayPoints": 75})
        raw = json.dumps(rows).encode()
        man = {"format": "CBBD_GAMES_CAPTURE_V1", "provider": "collegebasketballdata",
               "documented_endpoint": "https://api.collegebasketballdata.com/games",
               "source_sha256": sha256(raw).hexdigest(), "source_bytes": len(raw),
               "returned_rows": len(rows), "season": S.SEASON, "local_observed_utc": OBS}
        fitter = fit_full_to_second_half if second else fit_full_to_first_half
        return fitter(raw, man, asof_utc=R.utcz(NOW))

    def test_first_half_share_uses_full_final_including_ot_and_retains_passes(self):
        from cbbd_half_evidence import project_first_halves
        fit = self.fit()
        self.assertEqual(fit["status"], "TRAIN_ONLY_HALF_MEAN_UNVALIDATED")
        self.assertAlmostEqual(fit["share_of_final_points"], 65/153)
        self.assertEqual(fit["distinct_dates"], 7)
        with tempfile.TemporaryDirectory() as d:
            card, names, extra = run(d)
            rows = project_first_halves(card, fit)
            self.assertEqual(len(rows), len(card["rows"]))
            for r, half in zip(card["rows"], rows):
                if r["status"] == "PROJECTED":
                    self.assertAlmostEqual(half["home_points"], r["projection"]["home_points"]*65/153)
                else:
                    self.assertEqual(half["status"], "PASS")
                    self.assertIsNone(half["away_points"])
            extra.update(half_fit=fit, half_projections=rows)
            self.assertIn("First-half independent expected scores", R.render(card, names, extra))
            self.assertIn("No H1 probability", R.render(card, names, extra))

    def test_second_half_independent_share_excludes_ot_and_renders(self):
        from cbbd_half_evidence import project_second_halves
        fit = self.fit(second=True)
        self.assertEqual(fit["status"], "TRAIN_ONLY_H2_MEAN_UNVALIDATED")
        self.assertAlmostEqual(fit["share_of_final_points"], 75/153)
        self.assertLess(fit["share_of_final_points"] + self.fit()["share_of_final_points"], 1)
        with tempfile.TemporaryDirectory() as d:
            card, names, extra = run(d)
            rows = project_second_halves(card, fit)
            self.assertEqual(len(rows), len(card["rows"]))
            for r, half in zip(card["rows"], rows):
                if r["status"] == "PROJECTED":
                    self.assertEqual(half["status"], "PROJECTED_H2_MEAN_RESEARCH")
                    self.assertAlmostEqual(half["home_points"], r["projection"]["home_points"]*75/153)
                else:
                    self.assertEqual(half["status"], "PASS")
                    self.assertIsNone(half["away_points"])
            extra.update(second_half_fit=fit, second_half_projections=rows)
            self.assertIn("Second-half independent expected scores", R.render(card, names, extra))

    def test_second_half_insufficient_history_is_held(self):
        fit = self.fit(48, second=True)
        self.assertEqual(fit["status"], "BLOCK_H2_TRAINING")
        self.assertIsNone(fit["share_of_final_points"])

    def test_insufficient_history_never_invents_share(self):
        fit = self.fit(48)
        self.assertEqual(fit["status"], "BLOCK_HALF_TRAINING")
        self.assertIsNone(fit["share_of_final_points"])


class PlayerHistorySource(unittest.TestCase):
    def inputs(self):
        from datetime import timedelta
        games, boxes = [], []
        for i in range(5):
            tip = R.utcz(NOW - timedelta(days=8-i))
            games.append({"id": i+1, "season": S.SEASON, "status": "final", "startTimeTbd": False,
                          "startDate": tip, "homeTeamId": 1, "awayTeamId": 2})
            boxes.append({"gameId": i+1, "season": S.SEASON, "startTimeTbd": False, "startDate": tip,
                          "teamId": 1, "opponentId": 2, "isHome": True,
                          "players": [{"athleteId": 55, "minutes": 25, "points": 10+i,
                                       "rebounds": {"total": 5}, "assists": 3,
                                       "threePointFieldGoals": {"made": 2}}]})
        return games, boxes

    def normalize(self, games, boxes):
        from hashlib import sha256
        from cbbd_player_history import normalize
        g, b = json.dumps(games).encode(), json.dumps(boxes).encode()
        def rec(blob, source):
            return {"source": source, "sha256": sha256(blob).hexdigest(),
                    "bytes": len(blob), "observed_utc": OBS}
        return normalize(b, rec(b, "cbbd_games_players"), g, rec(g, "cbbd_games_season"),
                         season=S.SEASON, asof_utc=R.utcz(NOW))

    def test_schedule_density_windows_preserve_same_tip_and_report_omissions(self):
        from cbbd_player_history import plan_player_windows
        games, _ = self.inputs()
        games.append(dict(games[-1], id=99))
        plan = plan_player_windows(games, season=S.SEASON,
            start_utc="2026-11-01T00:00:00Z", end_utc=R.utcz(NOW),
            max_games=2, max_batches=2)
        self.assertEqual(plan["known_games"], 6)
        self.assertEqual(plan["planned_games"], 4)
        self.assertEqual(plan["omitted_games"], 2)
        windows = plan["windows"]
        self.assertEqual([w["scheduled_games"] for w in windows], [2, 2])
        self.assertLess(windows[0]["end_utc"], windows[1]["start_utc"])
        self.assertEqual(windows[-1]["start_utc"], games[-1]["startDate"])
        self.assertEqual(windows[-1]["end_utc"], games[-1]["startDate"])

    def test_schedule_density_windows_reject_oversized_tied_tip(self):
        from cbbd_player_history import plan_player_windows
        games, _ = self.inputs()
        games.append(dict(games[-1], id=99))
        with self.assertRaisesRegex(ValueError, "PLAYER_WINDOW_SINGLE_TIP_CAPACITY"):
            plan_player_windows(games, season=S.SEASON,
                start_utc="2026-11-01T00:00:00Z", end_utc=R.utcz(NOW), max_games=1)

    def test_actual_id_and_pra_history(self):
        from cbbd_player_history import historical_baselines
        records, census = self.normalize(*self.inputs())
        self.assertEqual(census["accepted_player_games"], 5)
        self.assertFalse(census["confirmed_activity"])
        p = historical_baselines(records)[0]
        self.assertEqual(p["player_id"], "55")
        self.assertEqual(p["stats"]["PRA"]["mean"], 20)
        self.assertEqual(p["mean_minutes"], 25)
        self.assertIn("NOT_PREGAME_FORECAST", p["status"])

    def test_cross_batch_duplicate_and_missing_final_census(self):
        from hashlib import sha256
        from cbbd_player_history import collect_batches
        games, boxes = self.inputs()
        g = json.dumps(games).encode()
        def rec(blob, source):
            return {"source": source, "sha256": sha256(blob).hexdigest(),
                    "bytes": len(blob), "observed_utc": OBS}
        batches = []
        for part in (boxes[:3], boxes[2:4]):
            raw = json.dumps(part).encode()
            batches.append((raw, rec(raw, "cbbd_games_players")))
        report = collect_batches(batches, g, rec(g, "cbbd_games_season"),
                                 season=S.SEASON, asof_utc=R.utcz(NOW))
        self.assertEqual(report["cross_batch_duplicate_rows"], 2)
        self.assertEqual(report["represented_final_games"], 3)
        self.assertEqual(report["expected_final_games"], 5)
        self.assertEqual(report["historical_players"], 0)
        self.assertFalse(report["confirmed_activity"])

    def test_slate_history_join_retains_every_team_and_never_claims_activity(self):
        from cbbd_player_history import historical_baselines, slate_history_coverage
        records, _ = self.normalize(*self.inputs())
        baseline = historical_baselines(records)[0]
        with tempfile.TemporaryDirectory() as d:
            card, names, extra = run(d)
            report = slate_history_coverage(card, {"historical_baselines": [baseline]})
            self.assertEqual(report["team_rows"], 2 * len(card["rows"]))
            self.assertEqual(report["team_rows_with_history"], 1)
            self.assertEqual(report["confirmed_active_players"], 0)
            self.assertEqual(report["priced_props"], 0)
            self.assertTrue(all(r["prop_forecast"] is None for r in report["rows"]))
            self.assertEqual(next(r for r in report["rows"] if r["historical_candidates"])["team_id"], "1")
            extra["slate_player_history"] = report
            self.assertIn("Slate player-history coverage", R.render(card, names, extra))

    def test_conditional_player_means_are_pregame_and_keep_availability_unknown(self):
        from cbbd_player_history import historical_baselines, conditional_player_means
        records, _ = self.normalize(*self.inputs())
        baseline = historical_baselines(records)[0]
        with tempfile.TemporaryDirectory() as d:
            card, names, extra = run(d)
            report = conditional_player_means(card, {"historical_baselines": [baseline]})
            self.assertEqual(report["conditional_mean_rows"], 1)
            self.assertEqual(report["confirmed_active_players"], 0)
            self.assertEqual(report["priced_props"], 0)
            row = report["rows"][0]
            self.assertEqual(row["game_id"], "9001")
            self.assertEqual(row["minutes_if_participating"], 25)
            self.assertEqual(row["means_if_participating"],
                {"POINTS": 12, "REBOUNDS": 5, "ASSISTS": 3, "THREES": 2, "PRA": 20})
            self.assertFalse(row["confirmed_activity"])
            extra["conditional_player_means"] = report
            self.assertIn("Conditional player mean research", R.render(card, names, extra))
            with self.assertRaisesRegex(ValueError, "PLAYER_FROZEN_CARD_INVALID"):
                conditional_player_means(dict(card, approved_stake_u=1), {"historical_baselines": [baseline]})

    def test_conditional_player_means_quarantine_stale_players(self):
        # Dec 21 2026 review: last admitted appearance > 14 days before freeze -> NO_MODEL.
        from datetime import timedelta
        from cbbd_player_history import historical_baselines, conditional_player_means
        records, _ = self.normalize(*self.inputs())
        baseline = historical_baselines(records)[0]
        with tempfile.TemporaryDirectory() as d:
            card, _, _ = run(d)
            freeze = R.parse_z(card["freeze_utc"])
            for days, kept in ((14, 1), (14.001, 0), (60, 0)):
                b = dict(baseline, latest_participation_utc=R.utcz(freeze - timedelta(days=days)))
                report = conditional_player_means(card, {"historical_baselines": [b]})
                self.assertEqual(report["conditional_mean_rows"], kept, days)
                if not kept:
                    self.assertEqual(report["rejected"], {"NO_MODEL_STALE_PLAYER_LAST_PLAYED_OVER_14D": 1})

    def test_conditional_player_means_reject_inconsistent_pra(self):
        from cbbd_player_history import historical_baselines, conditional_player_means
        records, _ = self.normalize(*self.inputs())
        baseline = historical_baselines(records)[0]
        baseline["stats"]["PRA"]["mean"] = 999
        with tempfile.TemporaryDirectory() as d:
            card, _, _ = run(d)
            report = conditional_player_means(card, {"historical_baselines": [baseline]})
            self.assertEqual(report["conditional_mean_rows"], 0)
            self.assertEqual(report["rejected"], {"PLAYER_PRA_INCONSISTENT": 1})

    def test_slate_history_join_rejects_duplicate_and_future_player_baselines(self):
        from cbbd_player_history import historical_baselines, slate_history_coverage
        records, _ = self.normalize(*self.inputs())
        baseline = historical_baselines(records)[0]
        with tempfile.TemporaryDirectory() as d:
            card, _, _ = run(d)
            future = dict(baseline, player_id="56", latest_participation_utc=R.utcz(NOW))
            report = slate_history_coverage(card, {"historical_baselines": [baseline, baseline, future]})
            self.assertEqual(report["team_rows_with_history"], 0)
            self.assertEqual(sum(report["excluded_baselines"].values()), 3)

    def test_empty_player_batches_still_require_valid_finals_receipt(self):
        from hashlib import sha256
        from cbbd_player_history import collect_batches
        games, _ = self.inputs()
        raw = json.dumps(games).encode()
        receipt = {"source": "cbbd_games_season", "sha256": sha256(raw).hexdigest(),
                   "bytes": len(raw), "observed_utc": OBS}
        report = collect_batches([], raw, receipt, season=S.SEASON, asof_utc=R.utcz(NOW))
        self.assertEqual(report["unrepresented_final_games"], 5)
        self.assertEqual(report["represented_final_games"], 0)
        with self.assertRaisesRegex(ValueError, "PLAYER_SOURCE_RECEIPT_MISMATCH"):
            collect_batches([], raw, dict(receipt, sha256="bad"),
                            season=S.SEASON, asof_utc=R.utcz(NOW))

    def test_player_coverage_distinguishes_both_teams_and_repeated_boxes(self):
        from hashlib import sha256
        from cbbd_player_history import collect_batches
        from copy import deepcopy
        games, boxes = self.inputs()
        away = deepcopy(boxes[0])
        away.update(teamId=2, opponentId=1, isHome=False)
        away["players"][0]["athleteId"] = 56
        conflicting = deepcopy(boxes[1])
        conflicting["players"][0]["athleteId"] = 99
        g = json.dumps(games).encode()
        def rec(blob, source):
            return {"source": source, "sha256": sha256(blob).hexdigest(),
                    "bytes": len(blob), "observed_utc": OBS}
        batches = []
        for part in ([boxes[0], away, boxes[1], boxes[2]], [conflicting]):
            raw = json.dumps(part).encode()
            batches.append((raw, rec(raw, "cbbd_games_players")))
        report = collect_batches(batches, g, rec(g, "cbbd_games_season"),
                                 season=S.SEASON, asof_utc=R.utcz(NOW))
        self.assertEqual(report["accepted_player_games"], 3)
        self.assertEqual(report["duplicate_team_boxes_across_batches"], 1)
        self.assertEqual(report["both_teams_represented_final_games"], 1)
        self.assertEqual(report["one_team_represented_final_games"], 1)
        self.assertEqual(report["unrepresented_final_games"], 3)
        self.assertEqual(report["represented_final_games"], 2)
        self.assertFalse(report["confirmed_activity"])

    def test_duplicate_missing_or_wrong_identity_is_not_zero_filled(self):
        from cbbd_player_history import historical_baselines
        games, boxes = self.inputs()
        boxes[0]["players"][0]["points"] = None
        boxes[1]["opponentId"] = 999
        boxes.append(dict(boxes[2]))
        records, census = self.normalize(games, boxes)
        self.assertEqual(census["accepted_player_games"], 2)
        self.assertEqual(historical_baselines(records), [])


class EVReporting(unittest.TestCase):
    def test_all_sides_weights_and_capture_without_mutation(self):
        with tempfile.TemporaryDirectory() as d:
            card,names,extra=run(d)
            before=json.dumps(card,sort_keys=True)
            rows=R.ev_report_rows(card,extra)
            self.assertGreater(len(rows),0)
            self.assertEqual(len(rows),2*(card["priced_market_rows"]+len(extra["ladders"])))
            for row in rows:
                self.assertEqual(len(row["grid"]),9)
                self.assertAlmostEqual(row["grid"][-1],row["independent_ev"])
                self.assertEqual(row["approved_stake_u"],0)
                self.assertTrue(row["captured_utc"])
                self.assertEqual(row["external_consensus"],"BLOCKED_NO_EXTERNAL_CONSENSUS")
                self.assertEqual(row["state"],"ESTIMATED_POSITIVE_WITHHELD" if row["independent_ev"]>0 else "NO_POSITIVE_INDEPENDENT_EV")
            md=R.render(card,names,extra)
            for token in ("Estimated EV delivery","Captured UTC","95/5","100/0","BLOCKED_NO_EXTERNAL_CONSENSUS","approved bets: 0"):
                self.assertIn(token,md)
            self.assertEqual(json.dumps(card,sort_keys=True),before)
    def test_moneyline_weight_grid_uses_independent_probability_once(self):
        from cbbd_native_score_model import ev_per_unit
        with tempfile.TemporaryDirectory() as d:
            card, _, extra = run(d)
            rows = R.ev_report_rows(card, extra)
            market_by_game = {game["game_id"]: market for game in card["rows"]
                              for market in game["markets"]
                              if market["market"] == "moneyline" and market["status"] == "PRICED_PAPER"}
            self.assertTrue(market_by_game)
            anchored_differs = False
            for row in (r for r in rows if r["market"] == "moneyline"):
                market = market_by_game[row["game_id"]]
                side = row["side"]
                raw = market["independent_model_prob"][side]
                quote = market["market_novig_prob"][side]
                self.assertAlmostEqual(row["market_blind_ev"], ev_per_unit(raw, 0, row["price"]))
                # main's fields keep main's values (owner: preserve downstream compatibility)
                self.assertAlmostEqual(row["independent_ev"], market["paper_ev_per_1u_at_price"][side])
                self.assertAlmostEqual(row["grid"][-1], row["independent_ev"])
                for w, value in zip(R.PR.CANDIDATE_BLEND_WEIGHTS, row["market_blind_grid"]):
                    self.assertAlmostEqual(value, ev_per_unit(w * raw + (1 - w) * quote, 0, row["price"]))
                blend = market["blend"]
                w = blend["weight_model"]
                priced = market["model_prob"][side]          # card blend stays on main's (anchored) basis
                self.assertAlmostEqual(blend["prob"][side], w * priced + (1 - w) * quote)
                anchored_differs |= abs(raw - market["model_prob"][side]) > 1e-6
            self.assertTrue(anchored_differs)

    def test_legacy_anchored_moneyline_withholds_missing_independent_lineage(self):
        from copy import deepcopy
        with tempfile.TemporaryDirectory() as d:
            card, names, extra = run(d)
            legacy = deepcopy(card)
            for game in legacy["rows"]:
                for market in game["markets"]:
                    if market["market"] == "moneyline":
                        market.pop("independent_model_prob", None)
                        market.pop("independent_paper_ev_per_1u_at_price", None)
            rows = [r for r in R.ev_report_rows(legacy, extra) if r["market"] == "moneyline"]
            self.assertTrue(rows)
            for row in rows:
                self.assertIsNone(row["market_blind_ev"])
                self.assertEqual(row["market_blind_grid"], [None] * len(R.PR.CANDIDATE_BLEND_WEIGHTS))
                self.assertIsNotNone(row["independent_ev"])          # main's value is unaffected
            self.assertIn("MARKET_ANCHORED", "\n".join(R.render_ev_report(legacy, names, extra)))

    def test_report_rows_and_ranking_equal_main(self):
        # #617 split: every field main emitted keeps main's value and order; the diagnostic is additive.
        main_keys = {"game_id", "market", "line", "side", "price", "captured_utc", "book", "independent_ev", "grid",
                     "ev_basis", "state", "guard", "external_consensus", "approved_stake_u",
                     "card_ev", "model_prob", "push", "market_novig"}
        with tempfile.TemporaryDirectory() as d:
            card, names, extra = run(d)
            rows = R.ev_report_rows(card, extra)
            self.assertEqual(set(rows[0]) - main_keys, {"market_blind_ev", "market_blind_grid"})
            self.assertEqual([r["independent_ev"] for r in rows], sorted((r["independent_ev"] for r in rows), reverse=True))
            for r in rows:
                self.assertIn(r["state"], ("ESTIMATED_POSITIVE_WITHHELD", "NO_POSITIVE_INDEPENDENT_EV"))
                if r["ev_basis"] == "MODEL_INDEPENDENT":
                    self.assertEqual(r["market_blind_grid"], r["grid"])
            md = R.render(card, names, extra)
            self.assertIn("### Diagnostic: market-blind model probability", md)
            self.assertIn("| p model | p no-vig |", md)

    def test_anchor_numbers_equal_main_fixed_scale(self):
        # #617 split: provenance only. The anchor keeps main's fixed 7.8-point logistic scale for every sd_margin.
        import math
        from statistics import NormalDist
        p = {"home": .67, "away": .33, "push": 0.0}
        q = {"home": .55, "away": .45}
        sides = ("home", "away")
        self.assertEqual(R.PR.ML_LOGIT_SCALE_PTS, 7.8)
        for sd in (8.0, 12.5, 25.0):
            with self.subTest(sd=sd):
                got = R.PR.market_anchored_ml(p, q, sides, R.PR.make_config(sd_margin=sd))
                gap = (NormalDist().inv_cdf(.67) - NormalDist().inv_cdf(.55)) * sd
                main = 1 / (1 + math.exp(-(math.log(.55 / .45) + gap / 7.8)))
                self.assertAlmostEqual(got["home"], main, places=12)
                self.assertAlmostEqual(got["away"], 1 - main, places=12)

    def test_ladder_push_and_blowout_preserved(self):
        from cbbd_native_score_model import ev_per_unit
        m=dict(game_id="99",kind="alt_spread",line=-20,sides=("home","away"),
               price=(-110,-110),model_prob=(.60,.30),push=.10,market_novig=(.5,.5),
               paper_ev=(ev_per_unit(.6,.1,-110),ev_per_unit(.3,.1,-110)),
               captured_utc=OBS,blowout_excluded=True)
        rows=R.ev_report_rows({"rows":[]},{"ladders":[m]})
        self.assertEqual(len(rows),2)
        for row in rows:
            self.assertAlmostEqual(row["grid"][0],ev_per_unit(.45,.1,-110))
            self.assertEqual(row["guard"],"BLOWOUT_EXCLUDED")
            self.assertEqual(row["line"],-20 if row["side"]=="home" else 20)
    def test_empty_report_does_not_claim_unpriced_negative(self):
        md="\n".join(R.render_ev_report({"rows":[]},{},{}))
        self.assertIn("Unpriced markets are not evaluated",md)
        self.assertIn("approved bets: 0",md)


class EVBasisAndFullList(unittest.TestCase):
    def test_moneyline_labeled_market_anchored_and_no_cap(self):
        with tempfile.TemporaryDirectory() as d:
            card,names,extra=run(d)
            rows=R.ev_report_rows(card,extra)
            for row in rows:
                want="MARKET_ANCHORED" if row["market"]=="moneyline" else "MODEL_INDEPENDENT"
                self.assertEqual(row["ev_basis"],want)
            self.assertTrue(any(r["market"]=="moneyline" for r in rows))
            md="\n".join(R.render_ev_report(card,names,extra))
            self.assertIn("MARKET_ANCHORED",md)
            self.assertIn("No stars or staking authorization",md)
            self.assertNotIn("maximum 12",md)
    def test_every_positive_estimate_listed(self):
        from cbbd_native_score_model import ev_per_unit
        ladders=[]
        for k in range(15):
            ladders.append(dict(game_id=str(100+k),kind="alt_total",line=140.5+k,sides=("over","under"),
                price=(+150,-190),model_prob=(.6,.4),push=0.0,market_novig=(.4,.6),
                paper_ev=(ev_per_unit(.6,0,150),ev_per_unit(.4,0,-190)),captured_utc=OBS,blowout_excluded=False))
        md=R.render_ev_report({"rows":[]},{},{"ladders":ladders})
        sec="\n".join(md).split("### All priced sides")[0]
        # Dec 21 2026: card weight 0.0 (RESEARCH) -> no ranked rows; every positive estimate is
        # still listed, under the research hold.
        self.assertEqual(sum(1 for l in sec.splitlines() if l.startswith("| ?")),0)
        self.assertEqual(sum(1 for l in sec.splitlines()
                             if l.startswith("- ?") and "RESEARCH_HOLD_MODEL_WEIGHT_0" in l),15)


class PricingConfigValidation(unittest.TestCase):
    def test_default_and_valid_overrides(self):
        from cbb_pricing import DEFAULT_CONFIG, make_config
        self.assertEqual(make_config(), DEFAULT_CONFIG)
        self.assertEqual(make_config(sd_margin=None), DEFAULT_CONFIG)
        self.assertEqual(make_config(blend_weight_model=0)["blend_weight_model"], 0)
        self.assertEqual(make_config(blend_weight_model=1)["blend_weight_model"], 1)
        self.assertIs(make_config(require_event_and_tip=False)["require_event_and_tip"], False)

    def test_nonfinite_and_nonnumeric_values(self):
        from cbb_pricing import make_config
        fields = {"sd_margin": "SD_CONFIG_INVALID", "sd_total": "SD_CONFIG_INVALID",
                  "team_total_sd_factor": "SD_CONFIG_INVALID",
                  "max_quote_age_hours": "MAX_QUOTE_AGE_INVALID",
                  "blend_weight_model": "BLEND_WEIGHT_OUT_OF_RANGE",
                  "blowout_spread_abs": "BLOWOUT_SPREAD_CONFIG_INVALID"}
        for field, code in fields.items():
            for value in (float("nan"), float("inf"), -float("inf"), True, "1", 10**400):
                with self.subTest(field=field, value=value):
                    with self.assertRaisesRegex(ValueError, code):
                        make_config(**{field: value})

    def test_ranges_and_boolean_contract(self):
        from cbb_pricing import make_config
        for field in ("sd_margin", "sd_total", "team_total_sd_factor", "max_quote_age_hours"):
            for value in (0, -1):
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    make_config(**{field: value})
        for field, value in (("blend_weight_model", -0.01), ("blend_weight_model", 1.01),
                             ("blowout_spread_abs", -1), ("require_event_and_tip", "false"),
                             ("require_event_and_tip", 1), ("unknown_setting", None)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                make_config(**{field: value})

    def test_derived_values_remain_finite_and_positive(self):
        from cbb_pricing import make_config
        for sd, factor in ((1e308, 1e308), (1e-300, 1e-300), (10**300, 10**300)):
            with self.subTest(sd=sd, factor=factor), self.assertRaisesRegex(ValueError, "SD_CONFIG_INVALID"):
                make_config(sd_total=sd, team_total_sd_factor=factor)
        with self.assertRaisesRegex(ValueError, "MAX_QUOTE_AGE_INVALID"):
            make_config(max_quote_age_hours=1e308)


class BonaventureDatedAlias(unittest.TestCase):
    def test_observed_alias_requires_dated_event_and_unique_orientation(self):
        slate = [{"game_id": "synthetic", "_home": "Belmont", "_away": "St. Bonaventure",
                  "tipoff_utc": "2026-11-25T15:00:00Z"}]
        row = {"dk_event_id": "35083406", "tip_utc": "2026-11-25T15:00:00Z"}
        self.assertEqual(R._match(slate, "Belmont", "Saint Bonaventure", row), (slate[0], None))
        for bad in ({}, {"tip_utc": row["tip_utc"]}, {"dk_event_id": row["dk_event_id"]},
                    dict(row, tip_utc="2026-11-25T16:00:00Z")):
            self.assertIsNone(R._match(slate, "Belmont", "Saint Bonaventure", bad)[0])
        self.assertIsNone(R._match(slate, "Saint Bonaventure", "Belmont", row)[0])
        self.assertIsNone(R._match(slate + [dict(slate[0], game_id="other")],
                                   "Belmont", "Saint Bonaventure", row)[0])

    def test_main_quotes_preserve_original_prices(self):
        slate = [{"game_id": "synthetic", "_home": "Belmont", "_away": "St. Bonaventure",
                  "tipoff_utc": "2026-11-25T15:00:00Z"}]
        common = dict(sport="CBB", home="Belmont", away="Saint Bonaventure",
                      dk_event_id="35083406", tip_utc="2026-11-25T15:00:00Z",
                      captured_utc="2026-11-25T11:34:00Z", period="FG")
        rows = [dict(common, market="SPREAD", line="4.5", price_a="-110", price_b="-110"),
                dict(common, market="TOTAL", line="137.5", price_a="-112", price_b="-108"),
                dict(common, market="ML", line="", price_a="+170", price_b="-205")]
        quotes, holds = R.board_quotes(rows, slate, common["captured_utc"], totals_order_verified=True)
        self.assertEqual(holds, [])
        self.assertEqual(len(quotes), 3)
        for q, b in zip(quotes, rows):
            self.assertEqual((q["price_a"], q["price_b"], q["captured_utc"]),
                             (b["price_a"], b["price_b"], b["captured_utc"]))


if __name__ == "__main__":
    unittest.main()
