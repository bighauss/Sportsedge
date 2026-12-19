"""Audit follow-on fixes F1-F3 for cfb_run_it (CFB_662_AUDIT_REPORT.md).

F1: aggregate-vintage channel -- a capture whose content postdates its clock
    is refused whole; an advanced row whose own games claim diverges from the
    point-in-time schedule count withholds its games (and stays out of the
    league means) instead of silently repricing them.
F2: lineage -- runner_id / runner_version / git_sha / run_id /
    forecast_created_at stamped on both doc blocks and every emitted record;
    a record missing any required field does not emit.
F3: card -> picks adapter -- every card market is expressed in the Phase 0
    joiner's vocabulary (the ML pick gains its market marker), with unmapped
    rows reported, never dropped.
"""
import datetime as dt, json, os, subprocess, sys, tempfile, unittest
from unittest.mock import patch
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cfb_run_it as R
import cfb_run_it_picks as P
from test_cfb_run_it import fixture, INTAKE

NOW = dt.datetime.fromisoformat("2026-11-21T17:00:00+00:00")
RECEIPTS = [{"source": "fixture", "bytes": 0, "sha256": "0" * 64, "observed_utc": NOW.isoformat()}]


def go(cap, intake=INTAKE, now=NOW):
    return R.run(intake, cap, now, lambda *_: cap["_weather"])


def digest(card, projs):
    # Provenance stamps/hashes (vintage_status, input_sha256, ctx_inputs_sha256)
    # legitimately differ when a row's vintage classification differs; this
    # digest compares the emitted projection/card CONTENT only. The hash
    # bindings themselves are asserted by the dedicated F1c/F2c tests.
    prov = ("vintage_status", "input_sha256", "ctx_inputs_sha256")
    strip = lambda rows: [{k: v for k, v in r.items() if k not in prov} for r in rows]
    blob = json.dumps({"card": strip(card),
                       "projs": [{k: v for k, v in p.items() if k != "game" and k not in prov}
                                 for p in projs]},
                      sort_keys=True, default=str)
    import hashlib
    return hashlib.sha256(blob.encode()).hexdigest()


class F1AggregateVintage(unittest.TestCase):
    def test_completed_game_at_or_after_run_time_refused(self):
        cap = fixture()
        cap["games"].append({"id": 777, "season": 2026, "week": 13, "homeTeam": "Michigan",
                             "awayTeam": "Filler", "neutralSite": False, "venueId": 10,
                             "startDate": "2026-11-21T20:30:00Z", "completed": True,
                             "homePoints": 40, "awayPoints": 3})
        with self.assertRaises(R.Fail) as cm:
            go(cap)
        self.assertIn("CAPTURE_VINTAGE_POST_CUTOFF", str(cm.exception))

    def test_completed_game_without_parseable_kickoff_refused(self):
        cap = fixture()
        cap["games"].append({"id": 778, "homeTeam": "Michigan", "awayTeam": "Filler",
                             "completed": True})
        with self.assertRaises(R.Fail) as cm:
            go(cap)
        self.assertIn("CAPTURE_VINTAGE_UNVERIFIABLE", str(cm.exception))

    def test_aggregate_vintage_poison_withholds_and_changes_nothing_emitted(self):
        # The audit's poison scenario in its faithful form: Michigan's advanced
        # row rewritten as if the not-yet-played target game were already inside
        # the season aggregate -- rates moved AND the games claim incremented.
        gp = R.games_played(fixture()["games"], NOW)
        cap = fixture()
        for r in cap["advanced"]:
            r["games"] = gp[r["team"]]
            if r["team"] == "Michigan":
                r["offense"]["ppa"] = 0.45
                r["defense"]["ppa"] = -0.20
                r["games"] = gp["Michigan"] + 1
        card, projs, wh, ctx = go(cap)
        self.assertEqual(projs, [])
        self.assertEqual(card, [])
        reasons = " | ".join(f"{a}: {b}" for a, b in wh)
        self.assertIn("UCLA @ Michigan: AGGREGATE_VINTAGE_UNVERIFIABLE", reasons)
        self.assertIn("Michigan", ctx["aggregate_vintage_withheld"])

    def test_clean_games_claims_do_not_disturb_baseline(self):
        base_card, base_projs, _, _ = go(fixture())
        gp = R.games_played(fixture()["games"], NOW)
        cap = fixture()
        for r in cap["advanced"]:
            r["games"] = gp[r["team"]]
        card, projs, _, ctx = go(cap)
        self.assertEqual(ctx["aggregate_vintage_withheld"], {})
        self.assertEqual(digest(card, projs), digest(base_card, base_projs))

    def test_claim_for_team_with_no_countable_games_withholds(self):
        cap = fixture()
        for r in cap["advanced"]:
            if r["team"] == "Michigan":
                r["games"] = 3  # schedule counts 10 -> divergence, withheld either way
        card, projs, wh, ctx = go(cap)
        self.assertEqual(projs, [])
        self.assertIn("Michigan", ctx["aggregate_vintage_withheld"])

    def test_cli_fixture_refuses_postdated_capture(self):
        cap = fixture()
        cap["games"].append({"id": 779, "season": 2026, "week": 13, "homeTeam": "Michigan",
                             "awayTeam": "Filler", "neutralSite": False, "venueId": 10,
                             "startDate": "2026-11-21T20:30:00Z", "completed": True,
                             "homePoints": 40, "awayPoints": 3})
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "i.json"); json.dump(INTAKE, open(f, "w"))
            fx = os.path.join(d, "fx.json"); json.dump(cap, open(fx, "w"))
            r = subprocess.run([sys.executable, os.path.join(HERE, "cfb_run_it.py"), f,
                                "--season", "2026", "--out", d, "--fixture", fx,
                                "--now", "2026-11-21T17:00:00+00:00"],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 2, r.stderr)
            self.assertIn("CAPTURE_VINTAGE_POST_CUTOFF", r.stderr)


class F2Lineage(unittest.TestCase):
    def doc(self):
        card, projs, wh, ctx = go(fixture())
        return R.to_doc(card, projs, wh, INTAKE, NOW, RECEIPTS,
                        prop_coverage=ctx["prop_coverage"])

    def test_lineage_stamped_on_blocks_rows_games_and_coverage(self):
        doc = self.doc()
        lin = doc["card"]["lineage"]
        self.assertEqual(lin, doc["model_projections"]["lineage"])
        self.assertEqual(lin["runner_id"], R.RUNNER_ID)
        self.assertTrue(lin["runner_version"])
        self.assertEqual(len(lin["git_sha"]), 40)
        int(lin["git_sha"], 16)  # hex
        self.assertTrue(lin["run_id"])
        self.assertEqual(lin["forecast_created_at"], doc["card"]["run_utc"])
        records = (doc["card"]["rows"] + doc["model_projections"]["games"]
                   + doc["card"]["prop_coverage"])
        self.assertTrue(records)
        per_row = ("input_sha256", "ctx_inputs_sha256")
        shared = [k for k in R.LINEAGE_FIELDS if k not in per_row]
        for rec in records:
            for k in shared:
                self.assertEqual(rec[k], lin[k], f"{k} missing/divergent on {rec.get('game')}")
            # per-row fields: present and well-formed on every record (C2 follow-up)
            for k in per_row:
                self.assertEqual(len(rec[k]), 64)
                int(rec[k], 16)

    def test_missing_lineage_field_blocks_emission(self):
        card, projs, wh, ctx = go(fixture())
        with patch.object(R, "RUNNER_ID", ""):
            with self.assertRaises(R.Fail) as cm:
                R.to_doc(card, projs, wh, INTAKE, NOW, RECEIPTS,
                         prop_coverage=ctx["prop_coverage"])
        self.assertIn("LINEAGE_MISSING:runner_id", str(cm.exception))

    def test_require_lineage_unit(self):
        with self.assertRaises(R.Fail):
            R.require_lineage({})
        # Round 4: require_lineage also validates the lineage it stamps
        # (parseable, ordered timestamps; a complete, self-consistent code
        # graph), so the "full" record is a real lineage, not placeholder
        # strings.
        full = {**R.run_lineage(NOW), "input_sha256": "a" * 64, "ctx_inputs_sha256": "b" * 64}
        self.assertIs(R.require_lineage(full), full)

    def test_unavailable_git_sha_blocks_emission(self):
        card, projs, wh, ctx = go(fixture())
        with patch.object(R, "_git_sha", return_value=None):
            with self.assertRaises(R.Fail) as cm:
                R.to_doc(card, projs, wh, INTAKE, NOW, RECEIPTS,
                         prop_coverage=ctx["prop_coverage"])
        self.assertIn("LINEAGE_GIT_SHA_UNAVAILABLE", str(cm.exception))


class F3PicksAdapter(unittest.TestCase):
    GAME = "UCLA @ Michigan"
    LIN = {"run_id": "r1", "git_sha": "a" * 40}

    def row(self, market, pick, **kw):
        return {"game": self.GAME, "market": market, "pick": pick,
                "odds": -110, "p_model": 0.55, "gameId": 1, **kw}

    def test_every_card_market_maps_to_joiner_vocabulary(self):
        cases = [
            (self.row("ML", "Michigan"), "Michigan ML", "ML"),
            (self.row("ML", "UCLA"), "UCLA ML", "ML"),
            (self.row("Spread", "Michigan +3.5"), "Michigan +3.5", "SPREAD"),
            (self.row("Total", "Over 36.5"), "Over 36.5", "TOTAL"),
            (self.row("Michigan TT", "Over 24.5"), "Michigan Over 24.5", "HOME_TT"),
            (self.row("UCLA TT", "Under 13.5"), "UCLA Under 13.5", "AWAY_TT"),
            (self.row("1H Total", "Over 17.5"), "Over 17.5", "1H_TOTAL"),
            (self.row("1H Spread", "Michigan -1.5"), "Michigan -1.5", "1H_SPREAD"),
        ]
        for row, want_pick, want_bt in cases:
            out = P.convert_row(row, "CFB", self.LIN)
            self.assertEqual(out["pick"], want_pick)
            self.assertEqual(out["bet_type"], want_bt)
            self.assertEqual(out["player"], "")
            self.assertEqual(out["cfbd_game_id"], "1")
            self.assertEqual(out["run_id"], "r1")

    def test_unmapped_rows_are_reported_never_dropped(self):
        doc = {"card": {"lineage": self.LIN, "rows": [
            self.row("ML", "Michigan"),
            self.row("Prop rush_yds", "Wayne Knight Over 69.5"),
            self.row("Michigan TT", "Over 24.5"),
        ]}}
        mapped, unmapped = P.adapt_doc(doc)
        self.assertEqual(len(mapped), 2)
        self.assertEqual(len(unmapped), 1)
        self.assertEqual(unmapped[0]["market"], "Prop rush_yds")
        self.assertIn("no picks-CSV representation", unmapped[0]["reason"])

    def test_adapter_on_real_runner_doc(self):
        card, projs, wh, ctx = go(fixture())
        doc = R.to_doc(card, projs, wh, INTAKE, NOW, RECEIPTS,
                       prop_coverage=ctx["prop_coverage"])
        mapped, unmapped = P.adapt_doc(doc)
        self.assertEqual(unmapped, [])
        self.assertEqual(len(mapped), len(doc["card"]["rows"]))
        ml = [m for m in mapped if m["runner_market"] == "ML"]
        self.assertTrue(ml)
        for m in ml:
            self.assertTrue(m["pick"].endswith(" ML"))  # was the bare team name (UNPARSEABLE)
            self.assertEqual(m["git_sha"], doc["card"]["lineage"]["git_sha"])


class F1bVintageTimestamps(unittest.TestCase):
    """C1 follow-up: the count proxy alone cannot see a later-vintage aggregate
    with an identical games count. Any vintage/timestamp field a row carries is
    checked against the forecast cutoff; a row carrying no evidence at all is
    stamped UNVERIFIED_VINTAGE and surfaced, never silently passed."""

    def cap_with(self, team, **row_kw):
        gp = R.games_played(fixture()["games"], NOW)
        cap = fixture()
        for r in cap["advanced"]:
            r["games"] = gp[r["team"]]
            if r["team"] == team:
                r.update(row_kw)
        return cap

    def test_post_cutoff_timestamp_withholds_despite_matching_claim(self):
        later = (NOW + dt.timedelta(hours=1)).isoformat()
        cap = self.cap_with("Michigan", captured_at=later)
        card, projs, wh, ctx = go(cap)
        self.assertEqual(projs, [])
        self.assertIn("Michigan", ctx["aggregate_vintage_withheld"])
        self.assertIn("AGGREGATE_VINTAGE_UNVERIFIABLE", " | ".join(b for _, b in wh))

    def test_unparseable_timestamp_withholds(self):
        cap = self.cap_with("Michigan", captured_at="not-a-timestamp")
        card, projs, wh, ctx = go(cap)
        self.assertEqual(projs, [])
        self.assertIn("Michigan", ctx["aggregate_vintage_withheld"])

    def test_pre_cutoff_timestamp_with_wrong_claim_still_withholds(self):
        earlier = (NOW - dt.timedelta(hours=1)).isoformat()
        cap = self.cap_with("Michigan", captured_at=earlier)
        for r in cap["advanced"]:
            if r["team"] == "Michigan":
                r["games"] += 5
        card, projs, wh, ctx = go(cap)
        self.assertEqual(projs, [])
        self.assertIn("Michigan", ctx["aggregate_vintage_withheld"])

    def test_pre_cutoff_timestamp_without_claim_is_verified(self):
        earlier = (NOW - dt.timedelta(hours=1)).isoformat()
        cap = fixture()
        for r in cap["advanced"]:
            if r["team"] == "Michigan":
                r["captured_at"] = earlier  # no games claim at all
        card, projs, wh, ctx = go(cap)
        self.assertTrue(projs)
        self.assertNotIn("Michigan", ctx["aggregate_vintage_unverified"])
        self.assertEqual(ctx["adv"]["Michigan"]["vintage_status"], "VERIFIED")

    def test_no_evidence_rows_stamped_unverified_and_surfaced(self):
        card, projs, wh, ctx = go(fixture())
        self.assertTrue(projs)  # schedule-derived count governs; not a silent pass
        self.assertIn("Michigan", ctx["aggregate_vintage_unverified"])
        self.assertEqual(ctx["adv"]["Michigan"]["vintage_status"], "UNVERIFIED_VINTAGE")
        doc = R.to_doc(card, projs, wh, INTAKE, NOW, RECEIPTS,
                       prop_coverage=ctx["prop_coverage"],
                       aggregate_vintage_unverified=ctx["aggregate_vintage_unverified"])
        self.assertTrue(any("AGGREGATE_VINTAGE_UNVERIFIED" in r
                            for r in doc["card"]["eligibility"]["reasons"]))


class F2bLineageFollowup(unittest.TestCase):
    """C2 follow-up: model pin + forecast cutoff on every row, per-row input
    hashes, and no silently env-settable git_sha."""

    def doc(self):
        card, projs, wh, ctx = go(fixture())
        return R.to_doc(card, projs, wh, INTAKE, NOW, RECEIPTS,
                        prop_coverage=ctx["prop_coverage"])

    def test_model_pin_and_cutoff_on_every_record(self):
        doc = self.doc()
        lin = doc["card"]["lineage"]
        self.assertEqual(lin["model_file_sha256"], doc["model_projections"]["model_file_sha256"])
        self.assertEqual(lin["forecast_cutoff_utc"], NOW.isoformat())
        records = (doc["card"]["rows"] + doc["model_projections"]["games"]
                   + doc["card"]["prop_coverage"])
        for rec in records:
            self.assertEqual(rec["model_file_sha256"], lin["model_file_sha256"])
            self.assertEqual(rec["forecast_cutoff_utc"], lin["forecast_cutoff_utc"])

    def test_input_hash_binds_game_inputs_and_is_shared_by_its_rows(self):
        doc = self.doc()
        games = {g["game"]: g["input_sha256"] for g in doc["model_projections"]["games"]}
        self.assertTrue(games)
        for row in doc["card"]["rows"]:
            self.assertEqual(row["input_sha256"], games[row["game"]])
        # tamper: change one aggregate value -> the game's input hash changes
        cap = fixture()
        for r in cap["advanced"]:
            if r["team"] == "Michigan":
                r["offense"]["ppa"] = 0.99
        card2, projs2, wh2, ctx2 = go(cap)
        doc2 = R.to_doc(card2, projs2, wh2, INTAKE, NOW, RECEIPTS,
                        prop_coverage=ctx2["prop_coverage"])
        games2 = {g["game"]: g["input_sha256"] for g in doc2["model_projections"]["games"]}
        self.assertNotEqual(games, games2)

    def test_env_git_sha_rejected_without_repo_corroboration(self):
        fake = "f" * 40
        with patch.dict(os.environ, {"SPORTSEDGE_GIT_SHA": fake}):
            with patch("subprocess.run") as m:
                m.return_value.stdout = "a" * 40 + "\n"  # repo HEAD disagrees
                self.assertIsNone(R._git_sha())
            with patch("subprocess.run", side_effect=OSError("no git")):
                self.assertIsNone(R._git_sha())  # env alone never suffices

    def test_env_git_sha_matching_repo_head_accepted(self):
        head = R._git_sha()
        self.assertTrue(head)
        with patch.dict(os.environ, {"SPORTSEDGE_GIT_SHA": head}):
            self.assertEqual(R._git_sha(), head)

class F1cVintageClosure(unittest.TestCase):
    """C1 closure (Claude re-audit work order on head 97b2ac16):
    (a) EVERY present stamp field is evaluated; the LATEST governs.
    (b) Datelike keys outside the named allowlist are stamps too (pattern).
    (c) vintage_status travels: raw rows, card rows, picks output, input hash.
    (d) Capture-level fetch time is vintage evidence for stamp-less rows.
    (e) The legacy bypass still stamps every emission."""

    def cap_with(self, team, **row_kw):
        gp = R.games_played(fixture()["games"], NOW)
        cap = fixture()
        for r in cap["advanced"]:
            r["games"] = gp[r["team"]]
            if r["team"] == team:
                r.update(row_kw)
        return cap

    def test_latest_of_multiple_stamps_governs(self):
        # Claude's proof: captured_at past + updated_at future -> projected.
        past = (NOW - dt.timedelta(hours=1)).isoformat()
        future = (NOW + dt.timedelta(hours=1)).isoformat()
        cap = self.cap_with("Michigan", captured_at=past, updated_at=future)
        card, projs, wh, ctx = go(cap)
        self.assertEqual(projs, [])
        self.assertIn("Michigan", ctx["aggregate_vintage_withheld"])
        self.assertIn("updated_at", ctx["aggregate_vintage_withheld"]["Michigan"])

    def test_future_stamp_withholds_even_when_another_stamp_is_past(self):
        past = (NOW - dt.timedelta(hours=1)).isoformat()
        future = (NOW + dt.timedelta(hours=1)).isoformat()
        cap = self.cap_with("Michigan", captured_at=future, as_of=past)
        card, projs, wh, ctx = go(cap)
        self.assertEqual(projs, [])
        self.assertIn("Michigan", ctx["aggregate_vintage_withheld"])

    def test_all_stamps_past_passes(self):
        past = (NOW - dt.timedelta(hours=1)).isoformat()
        older = (NOW - dt.timedelta(hours=3)).isoformat()
        cap = self.cap_with("Michigan", captured_at=past, updated_at=older)
        card, projs, wh, ctx = go(cap)
        self.assertTrue(projs)
        self.assertNotIn("Michigan", ctx["aggregate_vintage_withheld"])
        self.assertEqual(ctx["adv"]["Michigan"]["vintage_status"], "VERIFIED")

    def test_unlisted_datelike_key_is_checked(self):
        future = (NOW + dt.timedelta(hours=1)).isoformat()
        cap = self.cap_with("Michigan", lastUpdated=future)
        card, projs, wh, ctx = go(cap)
        self.assertEqual(projs, [])
        self.assertIn("Michigan", ctx["aggregate_vintage_withheld"])
        self.assertIn("lastUpdated", ctx["aggregate_vintage_withheld"]["Michigan"])

    def test_unlisted_datelike_key_in_past_is_evidence(self):
        past = (NOW - dt.timedelta(hours=1)).isoformat()
        cap = fixture()
        for r in cap["advanced"]:
            if r["team"] == "Michigan":
                r["lastUpdated"] = past  # no games claim; the stamp alone is evidence
        card, projs, wh, ctx = go(cap)
        self.assertTrue(projs)
        self.assertNotIn("Michigan", ctx["aggregate_vintage_unverified"])
        self.assertEqual(ctx["adv"]["Michigan"]["vintage_status"], "VERIFIED")

    def test_vintage_status_travels_to_raw_card_and_picks(self):
        card, projs, wh, ctx = go(fixture())
        doc = R.to_doc(card, projs, wh, INTAKE, NOW, RECEIPTS,
                       prop_coverage=ctx["prop_coverage"],
                       aggregate_vintage_unverified=ctx["aggregate_vintage_unverified"])
        for g in doc["model_projections"]["games"]:
            self.assertEqual(g["vintage_status"]["Michigan"], "UNVERIFIED_VINTAGE")
            self.assertEqual(g["vintage_status"]["UCLA"], "UNVERIFIED_VINTAGE")
        for row in doc["card"]["rows"]:
            self.assertEqual(row["vintage_status"]["Michigan"], "UNVERIFIED_VINTAGE")
        mapped, unmapped = P.adapt_doc(doc)
        self.assertEqual(unmapped, [])
        self.assertTrue(mapped)
        for m in mapped:
            self.assertIn("Michigan=UNVERIFIED_VINTAGE", m["vintage_status"])
            self.assertIn("UCLA=UNVERIFIED_VINTAGE", m["vintage_status"])

    def test_vintage_status_is_inside_input_hash(self):
        # After shaping, a VERIFIED row (reconciling games claim) and an
        # UNVERIFIED_VINTAGE row (no claim, no stamp) are byte-identical
        # except for vintage_status -- so the input hash may differ only
        # if the status is inside it. The projection must NOT differ:
        # the status is provenance, not model input.
        gp = R.games_played(fixture()["games"], NOW)
        cap_a = fixture()
        for r in cap_a["advanced"]:
            r["games"] = gp[r["team"]]
        _, projs_a, _, _ = go(cap_a)
        _, projs_b, _, _ = go(fixture())
        self.assertEqual(projs_a[0]["total"], projs_b[0]["total"])
        self.assertNotEqual(projs_a[0]["input_sha256"], projs_b[0]["input_sha256"])

    def test_capture_level_evidence_stamps_stampless_rows(self):
        cap = fixture()
        card, projs, wh, ctx = R.run(INTAKE, cap, NOW, lambda *_: cap["_weather"],
                                     capture_observed_utc=(NOW - dt.timedelta(minutes=30)).isoformat())
        self.assertTrue(projs)
        self.assertEqual(ctx["adv"]["Michigan"]["vintage_status"], "CAPTURE_VERIFIED")
        self.assertEqual(ctx["aggregate_vintage_unverified"], {})

    def test_post_cutoff_capture_time_withholds_stampless_rows(self):
        cap = fixture()
        card, projs, wh, ctx = R.run(INTAKE, cap, NOW, lambda *_: cap["_weather"],
                                     capture_observed_utc=(NOW + dt.timedelta(minutes=30)).isoformat())
        self.assertEqual(projs, [])
        self.assertIn("Michigan", ctx["aggregate_vintage_withheld"])

    def test_legacy_bypass_still_stamps_everywhere(self):
        cap = fixture()
        card, projs, wh, ctx = R.run(INTAKE, cap, NOW, lambda *_: cap["_weather"],
                                     legacy_inputs=True)
        self.assertTrue(projs)
        self.assertTrue(all(R.LEGACY_INPUT_STAMP in p["notes"] for p in projs))
        self.assertTrue(card)
        self.assertTrue(all(r.get("input_integrity") == R.LEGACY_INPUT_STAMP for r in card))
        self.assertTrue(all(rec.get("input_integrity") == R.LEGACY_INPUT_STAMP
                            for rec in ctx["prop_coverage"]))


class F2cLineageClosure(unittest.TestCase):
    """C2 closure (Claude re-audit work order on head 97b2ac16):
    (a) ctx_inputs_sha256 covers every ctx input the model reads.
    (b) forecast_cutoff_utc is the latest input observation time, with a
        cutoff_source saying when it is only the creation time.
    (c) runner_sha256 + picks_adapter_sha256 bind emissions to code bytes."""

    def build(self, cap=None, receipts=RECEIPTS):
        card, projs, wh, ctx = go(cap or fixture())
        doc = R.to_doc(card, projs, wh, INTAKE, NOW, receipts,
                       prop_coverage=ctx["prop_coverage"])
        return doc, projs

    def game_ctx_hash(self, doc):
        return {g["game"]: g["ctx_inputs_sha256"] for g in doc["model_projections"]["games"]}

    def test_ctx_hash_covers_talent(self):
        # The talent/returning prior fades to exactly 0 by week 6 in the
        # frozen model, so at the fixture's week 13 talent is read but has
        # no effect. Run both builds at week 1, where the prior is live.
        def week1(cap):
            for g in cap["games"]:
                if g["id"] == 1:
                    g["week"] = 1
            return cap
        doc1, projs1 = self.build(week1(fixture()))
        cap = week1(fixture())
        for r in cap["talent"]:
            if r["team"] == "Michigan":
                r["talent"] = 1400  # z-score moves -> prior_shift moves the projection
        doc2, projs2 = self.build(cap)
        # The prior is a zero-sum z-score across teams, so it moves the
        # MARGIN (here by ~2 pts) while the total cancels out.
        self.assertNotEqual(projs1[0]["margin"], projs2[0]["margin"])
        self.assertNotEqual(self.game_ctx_hash(doc1), self.game_ctx_hash(doc2))

    def test_ctx_hash_covers_ratings(self):
        doc1, projs1 = self.build()
        cap = fixture()
        for r in cap["ratings"]:
            if r["team"] == "Michigan":
                r["offense"]["rating"] = 45
        doc2, projs2 = self.build(cap)
        self.assertNotEqual(projs1[0]["total"], projs2[0]["total"])
        self.assertNotEqual(self.game_ctx_hash(doc1), self.game_ctx_hash(doc2))

    def test_ctx_hash_covers_third_team_aggregate(self):
        # Claude's proof: LSU is not in the UCLA @ Michigan game, but league
        # means are computed over every team, so its aggregate moves the
        # total -- while the per-row input_sha256 (game + line + the two
        # teams' rows) stays identical. ctx_inputs_sha256 must move.
        doc1, projs1 = self.build()
        cap = fixture()
        for r in cap["advanced"]:
            if r["team"] == "LSU":
                r["offense"]["ppa"] = 0.6
        doc2, projs2 = self.build(cap)
        self.assertNotEqual(projs1[0]["total"], projs2[0]["total"])
        self.assertEqual(projs1[0]["input_sha256"], projs2[0]["input_sha256"])
        self.assertNotEqual(self.game_ctx_hash(doc1), self.game_ctx_hash(doc2))

    def test_ctx_hash_covers_team_volume_and_player_table(self):
        # Prop forecasts derive from team volume + player season stats;
        # both are forecast-affecting inputs and must move the hash.
        doc1, _ = self.build()
        cap = fixture()
        for r in cap["team_stats"]:
            if r["team"] == "Michigan" and r["statName"] == "rushingAttempts":
                r["statValue"] = 500
        doc2, _ = self.build(cap)
        self.assertNotEqual(self.game_ctx_hash(doc1), self.game_ctx_hash(doc2))
        cap = fixture()
        for r in cap["player_rushing"]:
            if r["statType"] == "CAR":
                r["stat"] = 200
        doc3, _ = self.build(cap)
        self.assertNotEqual(self.game_ctx_hash(doc1), self.game_ctx_hash(doc3))

    def test_cutoff_uses_latest_observed_time(self):
        older = (NOW - dt.timedelta(hours=2)).isoformat()
        receipts = [{"source": "fixture", "bytes": 0, "sha256": "0" * 64,
                     "observed_utc": older}]
        doc, _ = self.build(receipts=receipts)
        lin = doc["card"]["lineage"]
        self.assertEqual(lin["forecast_created_at"], NOW.isoformat())
        self.assertEqual(lin["forecast_cutoff_utc"], older)
        self.assertEqual(lin["cutoff_source"], "OBSERVED_MAX")

    def test_cutoff_falls_back_to_creation_time_without_observations(self):
        receipts = [{"source": "fixture", "bytes": 0, "sha256": "0" * 64}]
        doc, _ = self.build(receipts=receipts)
        lin = doc["card"]["lineage"]
        self.assertEqual(lin["cutoff_source"], "CREATED_FALLBACK")
        self.assertEqual(lin["forecast_cutoff_utc"], lin["forecast_created_at"])

    def test_runner_and_adapter_hashes_stamped_and_track_bytes(self):
        import hashlib
        doc, _ = self.build()
        lin = doc["card"]["lineage"]
        self.assertEqual(lin["runner_sha256"],
                         hashlib.sha256(open(R.__file__, "rb").read()).hexdigest())
        picks_path = os.path.join(HERE, "cfb_run_it_picks.py")
        self.assertEqual(lin["picks_adapter_sha256"],
                         hashlib.sha256(open(picks_path, "rb").read()).hexdigest())
        with tempfile.TemporaryDirectory() as d:
            mutant = os.path.join(d, "cfb_run_it.py")
            open(mutant, "wb").write(open(R.__file__, "rb").read() + b"\n# mutant\n")
            with patch.object(R, "RUNNER_FILE", mutant):
                lin2 = R.run_lineage(NOW)
            self.assertEqual(lin2["runner_sha256"],
                             hashlib.sha256(open(mutant, "rb").read()).hexdigest())
            self.assertNotEqual(lin2["runner_sha256"], lin["runner_sha256"])
        mapped, unmapped = P.adapt_doc(doc)
        self.assertEqual(unmapped, [])
        for m in mapped:
            self.assertEqual(m["runner_sha256"], lin["runner_sha256"])
            self.assertEqual(m["picks_adapter_sha256"], lin["picks_adapter_sha256"])

    def test_new_fields_on_every_record(self):
        doc, _ = self.build()
        records = (doc["card"]["rows"] + doc["model_projections"]["games"]
                   + doc["card"]["prop_coverage"])
        self.assertTrue(records)
        for rec in records:
            self.assertEqual(len(rec["ctx_inputs_sha256"]), 64)
            int(rec["ctx_inputs_sha256"], 16)
            self.assertTrue(rec["runner_sha256"])
            self.assertTrue(rec["picks_adapter_sha256"])
            self.assertIn(rec["cutoff_source"], ("OBSERVED_MAX", "CREATED_FALLBACK"))


class F1dVintageRound4(unittest.TestCase):
    """Round 4 C1 (Claude re-audit on ec3c9b89 + owner architecture audit):
    (1) stamp detection is key-style-proof -- keys are normalized (camelCase
        split, lowercased, tokenized) and matched on WHOLE tokens over the
        expanded token set, so fetchedDate / retrievedAt / lastModified /
        createdOn / published / ... are stamps; an unclassifiable datelike
        key can never become a false CAPTURE_VERIFIED;
    (2) the gate is uniform over every statistical channel the model reads
        (ratings, talent, returning, team_stats, player tables, injuries,
        lines, prop offers), not just the advanced table;
    (3) the scan is recursive (nested meta.captured_at is found) and the
        matching is anchored (pass_attempts is a stat, not a stamp)."""

    FUTURE = (NOW + dt.timedelta(hours=1)).isoformat()
    PAST = (NOW - dt.timedelta(hours=1)).isoformat()
    CAPTURE_OK = (NOW - dt.timedelta(minutes=30)).isoformat()

    def cap_with(self, team, **row_kw):
        gp = R.games_played(fixture()["games"], NOW)
        cap = fixture()
        for r in cap["advanced"]:
            r["games"] = gp[r["team"]]
            if r["team"] == team:
                r.update(row_kw)
        return cap

    def run_capture(self, cap, intake=INTAKE):
        return R.run(intake, cap, NOW, lambda *_: cap["_weather"],
                     capture_observed_utc=self.CAPTURE_OK)

    def test_missed_key_styles_withhold_and_never_capture_verify(self):
        keys = ["fetchedDate", "date", "retrievedAt", "fetchedAt", "generatedAt",
                "modifiedAt", "lastModified", "createdOn", "published",
                "refreshedAt", "snapshotDate", "vintageTime"]
        for key in keys:
            with self.subTest(key=key):
                cap = self.cap_with("Michigan", **{key: self.FUTURE})
                card, projs, wh, ctx = self.run_capture(cap)
                self.assertEqual(projs, [])
                self.assertIn("Michigan", ctx["aggregate_vintage_withheld"])
                self.assertNotEqual(ctx["adv"]["Michigan"].get("vintage_status"),
                                    "CAPTURE_VERIFIED")

    def test_missed_key_styles_in_past_are_evidence(self):
        for key in ["fetchedDate", "retrievedAt", "lastModified", "published"]:
            with self.subTest(key=key):
                cap = fixture()
                for r in cap["advanced"]:
                    if r["team"] == "Michigan":
                        r[key] = self.PAST  # no games claim: the stamp alone is evidence
                card, projs, wh, ctx = self.run_capture(cap)
                self.assertTrue(projs)
                self.assertEqual(ctx["adv"]["Michigan"]["vintage_status"], "VERIFIED")

    def test_unparseable_datelike_key_blocks_capture_verified(self):
        cap = self.cap_with("Michigan", fetchedDate="not-a-date")
        card, projs, wh, ctx = self.run_capture(cap)
        self.assertEqual(projs, [])
        self.assertIn("Michigan", ctx["aggregate_vintage_withheld"])

    def test_value_shaped_stamp_under_innocent_key_is_evidence(self):
        cap = self.cap_with("Michigan", note=self.FUTURE)
        card, projs, wh, ctx = go(cap)
        self.assertEqual(projs, [])
        self.assertIn("Michigan", ctx["aggregate_vintage_withheld"])

    def test_nested_stamp_is_found(self):
        cap = self.cap_with("Michigan", meta={"captured_at": self.FUTURE})
        card, projs, wh, ctx = go(cap)
        self.assertEqual(projs, [])
        self.assertIn("Michigan", ctx["aggregate_vintage_withheld"])

    def test_stamp_nested_in_list_is_found(self):
        cap = self.cap_with("Michigan", history=[{"updated_at": self.FUTURE}])
        card, projs, wh, ctx = go(cap)
        self.assertEqual(projs, [])
        self.assertIn("Michigan", ctx["aggregate_vintage_withheld"])

    def test_stat_keys_are_not_stamps(self):
        # Round 4's guarantee was whole-token anchoring: a stat key whose
        # tokens merely brush a stamp token is not a stamp key. That unit
        # property is unchanged. The round-4 end-to-end half used synthetic
        # keys (pass_attempts, a meta wrapper) as welcome guests; round 6
        # schema closure revokes that contract -- a key outside the schema
        # vocabulary withholds the row whatever it carries (see
        # R6StampSchemaClosure) -- so the end-to-end half now runs through
        # real schema keys: a passAttempts stat, named as a VALUE under the
        # team_stats schema, creates no stamp evidence and withholds nothing.
        self.assertFalse(R._is_stamp_key("pass_attempts"))
        self.assertFalse(R._is_stamp_key("attempts"))
        self.assertFalse(R._is_stamp_key("statValue"))
        gp = R.games_played(fixture()["games"], NOW)
        cap = fixture()
        for r in cap["advanced"]:
            r["games"] = gp[r["team"]]
        cap["team_stats"].append({"team": "Michigan", "statName": "passAttempts",
                                   "statValue": 350})
        card, projs, wh, ctx = go(cap)
        self.assertTrue(projs)
        self.assertEqual(ctx["aggregate_vintage_withheld"], {})
        self.assertEqual(ctx["adv"]["Michigan"]["vintage_status"], "VERIFIED")

    # ---- the uniform gate: every statistical channel, not just advanced

    def test_ratings_channel_gated(self):
        cap = fixture()
        for r in cap["ratings"]:
            if r["team"] == "Michigan":
                r["captured_at"] = self.FUTURE
        card, projs, wh, ctx = go(cap)
        self.assertEqual(projs, [])
        self.assertIn("Michigan", ctx["aggregate_vintage_withheld"])

    def test_talent_channel_gated(self):
        cap = fixture()
        for r in cap["talent"]:
            if r["team"] == "Michigan":
                r["captured_at"] = self.FUTURE
        card, projs, wh, ctx = go(cap)
        self.assertEqual(projs, [])
        self.assertIn("Michigan", ctx["aggregate_vintage_withheld"])

    def test_returning_channel_gated(self):
        cap = fixture()
        cap["returning"] = [{"team": "Michigan", "percentPPA": 0.8,
                             "captured_at": self.FUTURE}]
        card, projs, wh, ctx = go(cap)
        self.assertEqual(projs, [])
        self.assertIn("Michigan", ctx["aggregate_vintage_withheld"])

    def test_team_stats_channel_gated(self):
        cap = fixture()
        for r in cap["team_stats"]:
            if r["team"] == "Michigan":
                r["captured_at"] = self.FUTURE
        card, projs, wh, ctx = go(cap)
        self.assertEqual(projs, [])
        self.assertIn("Michigan", ctx["aggregate_vintage_withheld"])

    def test_player_channel_gated(self):
        cap = fixture()
        for r in cap["player_rushing"]:
            r["captured_at"] = self.FUTURE
        card, projs, wh, ctx = go(cap)
        self.assertEqual(projs, [])
        self.assertIn("Michigan", ctx["aggregate_vintage_withheld"])
        rec = [c for c in ctx["prop_coverage"] if c.get("player") == "Wayne Knight"][0]
        self.assertNotIn("model_mean", rec)

    def test_player_channel_past_stamp_keeps_prop(self):
        cap = fixture()
        for r in cap["player_rushing"]:
            r["captured_at"] = self.PAST
        card, projs, wh, ctx = go(cap)
        self.assertTrue(projs)
        rec = [c for c in ctx["prop_coverage"] if c.get("player") == "Wayne Knight"][0]
        self.assertIn("model_mean", rec)

    def test_injury_channel_gated(self):
        intake = json.loads(json.dumps(INTAKE))
        intake["injuries"] = [{"team": "Michigan", "player": "QB One", "role": "QB",
                               "status": "OUT", "captured_at": self.FUTURE}]
        cap = fixture()
        card, projs, wh, ctx = R.run(intake, cap, NOW, lambda *_: cap["_weather"])
        self.assertEqual(projs, [])
        self.assertIn("Michigan", ctx["aggregate_vintage_withheld"])

    def test_intake_capture_clock_post_cutoff_refused(self):
        intake = json.loads(json.dumps(INTAKE))
        intake["captured"] = self.FUTURE
        with self.assertRaises(R.Fail) as cm:
            R.run(intake, fixture(), NOW, lambda *_: fixture()["_weather"])
        self.assertIn("INTAKE_CAPTURE_POST_CUTOFF", str(cm.exception))

    def test_line_row_stamp_gated(self):
        intake = json.loads(json.dumps(INTAKE))
        intake["lines"][0]["fetchedAt"] = self.FUTURE
        cap = fixture()
        card, projs, wh, ctx = R.run(intake, cap, NOW, lambda *_: cap["_weather"])
        self.assertEqual(projs, [])
        self.assertIn("LINE_VINTAGE_UNVERIFIABLE", " | ".join(b for _, b in wh))

    def test_prop_offer_stamp_gated(self):
        intake = json.loads(json.dumps(INTAKE))
        intake["props"][0]["fetchedAt"] = self.FUTURE
        cap = fixture()
        card, projs, wh, ctx = R.run(intake, cap, NOW, lambda *_: cap["_weather"])
        rec = ctx["prop_coverage"][0]
        self.assertEqual(rec["reason"], "VINTAGE_UNVERIFIABLE")
        self.assertNotIn("model_mean", rec)


class F2dLineageRound4(unittest.TestCase):
    """Round 4 C2 (Claude re-audit on ec3c9b89 + owner architecture audit):
    (1) forecast_cutoff_utc can never exceed forecast_created_at -- creation
        is taken at emission time and require_lineage enforces the ordering
        on every record;
    (2) every code dependency on the emission path is hash-bound: named
        hashes for the challenger and the injury intake, plus a code graph
        over the runner's whole local import closure, derived from the AST
        import graph rather than hand-listed;
    (3) provenance and hashes ride on every emission path, the picks CSV
        included."""

    def build(self, cap=None, receipts=RECEIPTS):
        card, projs, wh, ctx = go(cap or fixture())
        return R.to_doc(card, projs, wh, INTAKE, NOW, receipts,
                        prop_coverage=ctx["prop_coverage"])

    def test_cutoff_never_exceeds_creation(self):
        # Round 5 (C2-2): the round-4 behaviour asserted below originally --
        # creation dragged to a receipt observed 40 days after the run --
        # is the defect. A far-future observation is now REFUSED at lineage
        # time (see R5CreationClock); within the bounded fetch window,
        # cutoff <= created still holds by construction.
        soon = (NOW + dt.timedelta(minutes=30)).isoformat()
        receipts = [{"source": "fixture", "bytes": 0, "sha256": "0" * 64,
                     "observed_utc": soon}]
        doc = self.build(receipts=receipts)
        lin = doc["card"]["lineage"]
        self.assertLessEqual(lin["forecast_cutoff_utc"], lin["forecast_created_at"])
        self.assertEqual(lin["forecast_created_at"], soon)  # emission-time creation
        self.assertEqual(lin["forecast_cutoff_utc"], soon)
        self.assertEqual(lin["cutoff_source"], "OBSERVED_MAX")

    def test_require_lineage_rejects_cutoff_after_creation(self):
        lin = R.run_lineage(NOW)
        rec = {**lin, "input_sha256": "a" * 64, "ctx_inputs_sha256": "b" * 64}
        self.assertIs(R.require_lineage(rec), rec)
        bad = dict(rec, forecast_cutoff_utc=(NOW + dt.timedelta(hours=1)).isoformat())
        with self.assertRaises(R.Fail) as cm:
            R.require_lineage(bad)
        self.assertIn("LINEAGE_CUTOFF_AFTER_CREATION", str(cm.exception))
        bad2 = dict(rec, forecast_created_at="not-a-time")
        with self.assertRaises(R.Fail):
            R.require_lineage(bad2)

    def test_challenger_and_injury_intake_hashes_bound(self):
        import hashlib
        doc = self.build()
        lin = doc["card"]["lineage"]
        for field, fname in (("challenger_sha256", "cfb_push_challenger.py"),
                             ("injury_intake_sha256", "cfb_injury_intake.py")):
            want = hashlib.sha256(open(os.path.join(HERE, fname), "rb").read()).hexdigest()
            self.assertEqual(lin[field], want)
        records = (doc["card"]["rows"] + doc["model_projections"]["games"]
                   + doc["card"]["prop_coverage"])
        self.assertTrue(records)
        for rec in records:
            self.assertEqual(rec["challenger_sha256"], lin["challenger_sha256"])
            self.assertEqual(rec["injury_intake_sha256"], lin["injury_intake_sha256"])
            self.assertEqual(rec["code_graph_sha256"], lin["code_graph_sha256"])

    def test_code_graph_covers_import_closure(self):
        import hashlib
        lin = R.run_lineage(NOW)
        graph = lin["code_sha256"]
        for stem, fname in (("cfb_run_it", "cfb_run_it.py"),
                            ("cfb_run_it_picks", "cfb_run_it_picks.py"),
                            ("sportsedge_cfb_model", "sportsedge_cfb_model.py"),
                            ("cfb_injury_intake", "cfb_injury_intake.py"),
                            ("cfb_push_challenger", "cfb_push_challenger.py"),
                            ("cfb_ledger", "cfb_ledger.py"),
                            ("cfb_capture_store", "cfb_capture_store.py")):
            self.assertIn(stem, graph)
            self.assertEqual(graph[stem],
                             hashlib.sha256(open(os.path.join(HERE, fname), "rb").read()).hexdigest())
        self.assertEqual(lin["code_graph_sha256"], R._input_sha256(graph))

    def test_mutated_challenger_changes_its_hash(self):
        import hashlib
        lin = R.run_lineage(NOW)
        with tempfile.TemporaryDirectory() as d:
            mutant = os.path.join(d, "cfb_push_challenger.py")
            open(mutant, "wb").write(
                open(os.path.join(HERE, "cfb_push_challenger.py"), "rb").read() + b"\n# mutant\n")
            with patch.object(R, "CHALLENGER_FILE", mutant):
                lin2 = R.run_lineage(NOW)
            self.assertEqual(lin2["challenger_sha256"],
                             hashlib.sha256(open(mutant, "rb").read()).hexdigest())
            self.assertNotEqual(lin2["challenger_sha256"], lin["challenger_sha256"])
            self.assertNotEqual(lin2["code_graph_sha256"], lin["code_graph_sha256"])

    def test_mutated_injury_intake_changes_its_hash(self):
        import hashlib
        lin = R.run_lineage(NOW)
        with tempfile.TemporaryDirectory() as d:
            mutant = os.path.join(d, "cfb_injury_intake.py")
            open(mutant, "wb").write(
                open(os.path.join(HERE, "cfb_injury_intake.py"), "rb").read() + b"\n# mutant\n")
            with patch.object(R, "INJURY_INTAKE_FILE", mutant):
                lin2 = R.run_lineage(NOW)
            self.assertEqual(lin2["injury_intake_sha256"],
                             hashlib.sha256(open(mutant, "rb").read()).hexdigest())
            self.assertNotEqual(lin2["injury_intake_sha256"], lin["injury_intake_sha256"])

    def test_tampered_code_graph_rejected(self):
        lin = R.run_lineage(NOW)
        rec = {**lin, "input_sha256": "a" * 64, "ctx_inputs_sha256": "b" * 64}
        with self.assertRaises(R.Fail):
            R.require_lineage(dict(rec, code_graph_sha256="0" * 64))
        graph = dict(rec["code_sha256"])
        graph["cfb_push_challenger"] = "0" * 64
        with self.assertRaises(R.Fail):
            R.require_lineage(dict(rec, code_sha256=graph))

    def test_provenance_rides_on_picks_csv(self):
        doc = self.build()
        lin = doc["card"]["lineage"]
        mapped, unmapped = P.adapt_doc(doc)
        self.assertEqual(unmapped, [])
        self.assertTrue(mapped)
        for m in mapped:
            self.assertEqual(m["challenger_sha256"], lin["challenger_sha256"])
            self.assertEqual(m["injury_intake_sha256"], lin["injury_intake_sha256"])
            self.assertEqual(m["code_graph_sha256"], lin["code_graph_sha256"])
            self.assertEqual(len(m["input_sha256"]), 64)
            self.assertEqual(len(m["ctx_inputs_sha256"]), 64)

    def test_coverage_records_carry_game_vintage_status(self):
        doc = self.build()
        cov = [c for c in doc["card"]["prop_coverage"] if c.get("cfbd_game_id") == 1]
        self.assertTrue(cov)
        for c in cov:
            self.assertEqual(c["vintage_status"]["Michigan"], "UNVERIFIED_VINTAGE")


    def test_github_sha_is_platform_metadata_not_a_claim(self):
        # Regression (CI head 006c6660, typed-neutral-admission): in GitHub
        # Actions pull_request runs, GITHUB_SHA is the synthetic merge-commit
        # SHA, while this workflow checks out the PR head -- the two
        # legitimately differ. Treating GITHUB_SHA as a corroboration claim
        # made lineage fail closed on every CI emission.
        head = R._git_sha()
        self.assertTrue(head)
        with patch.dict(os.environ, {"GITHUB_SHA": "0" * 40}):
            self.assertEqual(R._git_sha(), head)


class R5InjuryReviewGate(unittest.TestCase):
    """Round 5 C1-1: injuries_reviewed_utc is the injury channel's vintage
    clock. With the review time future, missing, or unparseable, round 4 only
    added a card eligibility reason -- the injury rows still moved the
    forecast (one OUT QB row: margin -2.31 -> -7.81 in the audit's repro).
    Now those states exclude the injuries from the projection AND withhold
    every game involving a team that carries an applied injury row."""

    QB = {"team": "Michigan", "player": "QB One", "role": "QB", "status": "OUT",
          "source": "round5-repro"}
    FUTURE = (NOW + dt.timedelta(hours=1)).isoformat()
    PAST = (NOW - dt.timedelta(hours=1)).isoformat()

    def intake(self, state):
        intake = json.loads(json.dumps(INTAKE))
        intake["injuries"] = [dict(self.QB)]
        if state == "future":
            intake["injuries_reviewed_utc"] = self.FUTURE
        elif state == "junk":
            intake["injuries_reviewed_utc"] = "not-a-timestamp"
        elif state == "fresh":
            intake["injuries_reviewed_utc"] = self.PAST
        return intake

    def test_fresh_review_time_lets_the_injury_move_the_projection(self):
        # Sanity: the repro is live -- with a valid review clock the OUT QB
        # row moves Michigan's projection.
        _, base, _, _ = go(fixture())
        _, hurt, _, _ = go(fixture(), intake=self.intake("fresh"))
        self.assertTrue(hurt)
        self.assertNotEqual(base[0]["margin"], hurt[0]["margin"])

    def test_unverifiable_review_time_excludes_and_withholds(self):
        for state in ("future", "missing", "junk"):
            with self.subTest(state=state):
                card, projs, wh, ctx = go(fixture(), intake=self.intake(state))
                self.assertEqual(projs, [])
                self.assertEqual(card, [])
                self.assertEqual(ctx["injuries"], [])
                self.assertIn("INJURY_VINTAGE_UNVERIFIABLE",
                              " | ".join(b for _, b in wh))


class R5StampShapes(unittest.TestCase):
    """Round 5 C1-2: stamp detection is shape-first. A datelike VALUE is
    vintage evidence whatever key carries it -- naive ISO, date-only, epoch
    seconds, epoch milliseconds and RFC 2822 included. Under unrecognised
    keys (lastSync, ts, fetch_epoch) with a valid capture time, round 4
    recognised none of these shapes and stamped the row CAPTURE_VERIFIED.
    (Round 6 note: the future-shape withholding below still holds, but the
    shape-first design itself was superseded by schema closure after the
    round-5 re-audit found six further shapes; see R6StampSchemaClosure.)"""

    CAPTURE_OK = (NOW - dt.timedelta(minutes=30)).isoformat()
    FUTURE_DT = NOW + dt.timedelta(hours=1)
    PAST_DT = NOW - dt.timedelta(hours=1)

    def cap_with(self, **row_kw):
        cap = fixture()
        for r in cap["advanced"]:
            if r["team"] == "Michigan":
                r.update(row_kw)  # no games claim: the value is the only evidence
        return cap

    def run_capture(self, cap):
        return R.run(INTAKE, cap, NOW, lambda *_: cap["_weather"],
                     capture_observed_utc=self.CAPTURE_OK)

    def test_future_datelike_shapes_under_unknown_keys_withhold(self):
        import email.utils
        shapes = {
            "naive ISO": ("lastSync", self.FUTURE_DT.replace(tzinfo=None).isoformat()),
            "date-only": ("lastSync", self.FUTURE_DT.date().isoformat()),
            "epoch seconds": ("ts", int(self.FUTURE_DT.timestamp())),
            "epoch milliseconds": ("fetch_epoch", int(self.FUTURE_DT.timestamp()) * 1000),
            "RFC 2822": ("lastSync", email.utils.format_datetime(self.FUTURE_DT)),
        }
        for name, (key, value) in shapes.items():
            with self.subTest(shape=name):
                card, projs, wh, ctx = self.run_capture(self.cap_with(**{key: value}))
                self.assertEqual(projs, [])
                self.assertIn("Michigan", ctx["aggregate_vintage_withheld"])
                self.assertNotEqual(ctx["adv"]["Michigan"].get("vintage_status"),
                                    "CAPTURE_VERIFIED")

    def test_past_datelike_shapes_are_verified_evidence(self):
        # SUPERSEDED BY ROUND 6 (see R6StampSchemaClosure): round 5 asserted
        # these PAST shapes under unrecognised keys as verified evidence;
        # round 6 schema closure revokes that -- provenance counts only
        # under a recognised key, so the same rows now withhold. Kept under
        # its original name so the reversal is visible in the record.
        import email.utils
        shapes = {
            "epoch seconds": ("ts", int(self.PAST_DT.timestamp())),
            "RFC 2822": ("lastSync", email.utils.format_datetime(self.PAST_DT)),
            "aware ISO": ("lastSync", self.PAST_DT.isoformat()),
        }
        for name, (key, value) in shapes.items():
            with self.subTest(shape=name):
                card, projs, wh, ctx = self.run_capture(self.cap_with(**{key: value}))
                self.assertEqual(projs, [])
                self.assertIn("Michigan", ctx["aggregate_vintage_withheld"])
                self.assertNotEqual(ctx["adv"]["Michigan"].get("vintage_status"),
                                    "VERIFIED")


class R5WeatherFixturePath(unittest.TestCase):
    """Round 5 C1-3: on the fixture/replay path the weather payload is an
    unstamped dict with one fixture-wide receipt and nothing validates its
    vintage. Fixture/replay runs emit UNVERIFIED_WEATHER and ledger freezing
    is blocked from fixture runs."""

    def test_fixture_weather_marked_unverified(self):
        cap = fixture()
        card, projs, wh, ctx = R.run(INTAKE, cap, NOW, lambda *_: cap["_weather"],
                                     weather_unverified=True)
        self.assertTrue(projs)
        self.assertEqual(ctx["weather"][1]["vintage_status"], "UNVERIFIED_WEATHER")
        self.assertEqual(ctx["weather_vintage"], "UNVERIFIED_WEATHER")

    def test_doc_carries_marker_and_freeze_is_blocked(self):
        ROOT = os.path.dirname(os.path.dirname(HERE))
        if ROOT not in sys.path:
            sys.path.insert(0, ROOT)
        from models.cfb import cfb_ledger as L
        cap = fixture()
        card, projs, wh, ctx = R.run(INTAKE, cap, NOW, lambda *_: cap["_weather"],
                                     weather_unverified=True)
        doc = R.to_doc(card, projs, wh, INTAKE, NOW, RECEIPTS,
                       prop_coverage=ctx["prop_coverage"],
                       weather_vintage=ctx["weather_vintage"])
        self.assertEqual(doc["card"]["weather_vintage"], "UNVERIFIED_WEATHER")
        self.assertTrue(any("UNVERIFIED_WEATHER" in r
                            for r in doc["card"]["eligibility"]["reasons"]))
        doc = R.recheck(doc, NOW)
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(L.LedgerRefused) as cm:
                R.freeze_ledger(doc, os.path.join(d, "ledger.jsonl"), NOW)
            self.assertIn("UNVERIFIED_WEATHER", str(cm.exception))

    def test_cli_fixture_run_cannot_be_frozen(self):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "i.json"); json.dump(INTAKE, open(f, "w"))
            fx = os.path.join(d, "fx.json"); json.dump(fixture(), open(fx, "w"))
            out = os.path.join(d, "out")
            base = [sys.executable, os.path.join(HERE, "cfb_run_it.py"), f,
                    "--season", "2026", "--out", out]
            r = subprocess.run(base + ["--fixture", fx, "--now", NOW.isoformat()],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            r = subprocess.run(base + ["--recheck", "--now", NOW.isoformat()],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            r = subprocess.run(base + ["--freeze-ledger", os.path.join(d, "ledger.jsonl")],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 2, r.stderr)
            self.assertIn("LEDGER_BLOCKED", r.stderr)
            self.assertIn("UNVERIFIED_WEATHER", r.stderr)


class R5TreeState(unittest.TestCase):
    """Round 5 C2-1: git_sha names a commit, but in round 4 an uncommitted
    edit to a closure module still stamped that commit -- the closure hashes
    moved, yet no field said the tree was dirty. The lineage now carries
    tree_dirty / code_matches_head, computed by comparing closure blob
    hashes to git at HEAD, and require_lineage enforces their presence and
    consistency."""

    def test_clean_tree_reports_clean(self):
        lin = R.run_lineage(NOW)
        self.assertIn("tree_dirty", lin)
        self.assertFalse(lin["tree_dirty"])
        self.assertTrue(lin["code_matches_head"])

    def test_mutated_closure_module_reports_dirty(self):
        with tempfile.TemporaryDirectory() as d:
            mutant = os.path.join(d, "cfb_push_challenger.py")
            open(mutant, "wb").write(
                open(os.path.join(HERE, "cfb_push_challenger.py"), "rb").read()
                + b"\n# mutant\n")
            with patch.object(R, "CHALLENGER_FILE", mutant):
                lin = R.run_lineage(NOW)
            self.assertTrue(lin["tree_dirty"])
            self.assertFalse(lin["code_matches_head"])

    def test_require_lineage_enforces_tree_state_fields(self):
        lin = R.run_lineage(NOW)
        rec = {**lin, "input_sha256": "a" * 64, "ctx_inputs_sha256": "b" * 64}
        self.assertIs(R.require_lineage(rec), rec)
        with self.assertRaises(R.Fail):
            R.require_lineage({k: v for k, v in rec.items() if k != "tree_dirty"})
        with self.assertRaises(R.Fail):
            R.require_lineage(dict(rec, tree_dirty=True, code_matches_head=True))


class R5CreationClock(unittest.TestCase):
    """Round 5 C2-2: round 4 took forecast_created_at = max(now, observed_max),
    so a receipt observed 40 days after the run dragged creation 40 days past
    the caller's clock and cutoff <= created held only vacuously. The skew is
    now bounded by the weather-fetch window; beyond it the run refuses."""

    def test_far_future_receipt_refused(self):
        later = (NOW + dt.timedelta(days=40)).isoformat()
        receipts = [{"source": "fixture", "bytes": 0, "sha256": "0" * 64,
                     "observed_utc": later}]
        card, projs, wh, ctx = go(fixture())
        with self.assertRaises(R.Fail) as cm:
            R.to_doc(card, projs, wh, INTAKE, NOW, receipts,
                     prop_coverage=ctx["prop_coverage"])
        self.assertIn("LINEAGE_OBSERVED_BEYOND_CREATION_WINDOW", str(cm.exception))

    def test_run_lineage_refuses_excessive_skew_directly(self):
        with self.assertRaises(R.Fail):
            R.run_lineage(NOW, NOW + dt.timedelta(days=40))

    def test_fetch_window_skew_still_emits(self):
        soon = NOW + dt.timedelta(minutes=30)
        lin = R.run_lineage(NOW, soon)
        self.assertEqual(lin["forecast_created_at"], soon.isoformat())
        self.assertEqual(lin["forecast_cutoff_utc"], soon.isoformat())


class R6StampSchemaClosure(unittest.TestCase):
    """Round 6 C1-2: rounds 4-5 detected stamp evidence by VALUE SHAPE under
    any key, and every round the auditors found one more shape (round 5
    re-audit: epoch microseconds, an epoch float string, a compact date, a
    US date, a month-name date and an ISO week date under lastSync all still
    stamped CAPTURE_VERIFIED; inversely, a plain 1,500,000,000 stat under
    bigstat was READ as epoch evidence). Shape enumeration cannot close an
    open set. The scan is now schema-closed: a key is a recognised stamp key
    or part of the row schema vocabulary, or the row fails closed whatever
    the value is; a value is evidence only under a stamp key and only in a
    recognised format; a bare number under a data key is a stat."""

    CAPTURE_OK = (NOW - dt.timedelta(minutes=30)).isoformat()
    FUTURE_DT = NOW + dt.timedelta(hours=1)
    PAST_DT = NOW - dt.timedelta(hours=1)

    def cap_with(self, **row_kw):
        cap = fixture()
        for r in cap["advanced"]:
            if r["team"] == "Michigan":
                r.update(row_kw)  # no games claim: the value is the only evidence
        return cap

    def run_capture(self, cap):
        return R.run(INTAKE, cap, NOW, lambda *_: cap["_weather"],
                     capture_observed_utc=self.CAPTURE_OK)

    def assert_withheld(self, cap):
        card, projs, wh, ctx = self.run_capture(cap)
        self.assertEqual(projs, [])
        self.assertIn("Michigan", ctx["aggregate_vintage_withheld"])
        self.assertNotEqual(ctx["adv"]["Michigan"].get("vintage_status"),
                            "CAPTURE_VERIFIED")

    def test_six_new_shapes_under_unknown_key_withhold(self):
        shapes = {
            "epoch microseconds": ("lastSync", 1798675200000000),
            "epoch float string": ("lastSync", "1798675200.0"),
            "compact date": ("lastSync", "20261231"),
            "US date": ("lastSync", "12/31/2026"),
            "month-name date": ("lastSync", "Dec 31, 2026"),
            "ISO week date": ("lastSync", "2026-W53-4"),
        }
        for name, (key, value) in shapes.items():
            with self.subTest(shape=name):
                self.assert_withheld(self.cap_with(**{key: value}))

    def test_bare_epoch_integer_under_unknown_key_is_not_evidence(self):
        # Over-recognition (round 5 re-audit): a plain stat that happens to
        # fall in the epoch-seconds range verified the row. A number is
        # evidence only under a recognised stamp key.
        self.assert_withheld(self.cap_with(bigstat=1500000000))

    def test_anything_at_all_under_an_unrecognised_key_withholds(self):
        for name, value in {"plain stat": 3, "null": None,
                            "plain string": "hello",
                            "dict value": {"year": 2026, "month": 12, "day": 31}}.items():
            with self.subTest(kind=name):
                self.assert_withheld(self.cap_with(syncCount=value))

    def test_past_shapes_under_unknown_keys_no_longer_verify(self):
        # The round-5 behaviour this supersedes: a PAST datelike value under
        # an unrecognised key counted as verified evidence of its own.
        import email.utils
        shapes = {
            "epoch seconds": ("ts", int(self.PAST_DT.timestamp())),
            "RFC 2822": ("lastSync", email.utils.format_datetime(self.PAST_DT)),
            "aware ISO": ("lastSync", self.PAST_DT.isoformat()),
        }
        for name, (key, value) in shapes.items():
            with self.subTest(shape=name):
                self.assert_withheld(self.cap_with(**{key: value}))

    def test_fuzz_sweep_of_encodings_under_unknown_keys(self):
        # A fuzz-style sweep of plausible timestamp encodings, every one
        # future-dated, every one under an unrecognised key: the row must be
        # withheld because the KEY is unrecognised -- the sweep can name as
        # many encodings as it likes; there is no shape left to miss.
        encodings = [
            1798675200000000,               # epoch microseconds (number)
            1798675200000000000,            # epoch nanoseconds (number)
            "1798675200000000",             # epoch microseconds (string)
            "1798675200.0",                 # epoch float string
            1798675200.5,                   # epoch float (number)
            "20261231",                     # compact date
            "20261231T000000Z",             # compact datetime
            "12/31/2026",                   # US date
            "2026/12/31",                   # slashed ISO-ish date
            "Dec 31, 2026",                 # month name
            "31 Dec 2026",                  # day-first month name
            "2026-W53-4",                   # ISO week date
            "2026-12-31 23:59:59",          # space-separated naive ISO
            "2026-12-31T23:59:60Z",         # leap-second ISO
            "2461406.5",                    # Julian day
            "0x6953f700",                   # hex epoch
            "next Tuesday",                 # natural language
        ]
        for value in encodings:
            with self.subTest(encoding=repr(value)):
                state, _, why = R._row_vintage_state(
                    {"team": "Michigan", "lastSync": value}, NOW)
                self.assertEqual(state, "BAD", why)
        # Nested: an unknown wrapper key poisons the row even when the value
        # inside it sits under a token-stampy name.
        state, _, _ = R._row_vintage_state(
            {"team": "Michigan", "meta": {"synced_on": "2026-12-31"}}, NOW)
        self.assertEqual(state, "BAD")

    def test_unrecognised_format_under_a_recognised_key_fails_closed(self):
        shapes = {
            "epoch microseconds": 1798675200000000,
            "compact date": "20261231",
            "US date": "12/31/2026",
            "month-name date": "Dec 31, 2026",
            "ISO week date": "2026-W53-4",
        }
        for name, value in shapes.items():
            with self.subTest(shape=name):
                self.assert_withheld(self.cap_with(captured_at=value))

    def test_recognised_key_recognised_formats_still_verify(self):
        import email.utils
        shapes = {
            "aware ISO": ("captured_at", self.PAST_DT.isoformat()),
            "epoch seconds number": ("fetched_at", int(self.PAST_DT.timestamp())),
            "epoch digit string": ("updated_at", str(int(self.PAST_DT.timestamp()))),
            "RFC 2822": ("updated_at", email.utils.format_datetime(self.PAST_DT)),
        }
        for name, (key, value) in shapes.items():
            with self.subTest(shape=name):
                card, projs, wh, ctx = self.run_capture(self.cap_with(**{key: value}))
                self.assertTrue(projs)
                self.assertEqual(ctx["adv"]["Michigan"]["vintage_status"], "VERIFIED")

    def test_stampless_closed_schema_row_still_capture_verified(self):
        # The live-CFBD path: payload rows carry no per-row stamp at all, so
        # their provenance is the capture fetch time. Schema closure must not
        # break it -- a row whose keys are all schema keys and which carries
        # no stamp evidence still stamps CAPTURE_VERIFIED from the capture.
        card, projs, wh, ctx = self.run_capture(self.cap_with())
        self.assertTrue(projs)
        self.assertEqual(ctx["adv"]["Michigan"]["vintage_status"], "CAPTURE_VERIFIED")

    def test_big_stat_under_a_schema_key_is_just_a_stat(self):
        # The inverse of the bigstat defect: the same 1.5e9 magnitude under a
        # recognised schema field is data, never parsed as an epoch.
        cap = fixture()
        for r in cap["team_stats"]:
            if r["team"] == "Michigan":
                r["statValue"] = 1500000000
        card, projs, wh, ctx = self.run_capture(cap)
        self.assertTrue(projs)

    def test_unknown_key_poisons_other_channels_too(self):
        # The closure is uniform: the same unrecognised key on a ratings row
        # withholds the team through the input gate, not just on advanced.
        cap = fixture()
        for r in cap["ratings"]:
            if r["team"] == "Michigan":
                r["lastSync"] = "20261231"
        card, projs, wh, ctx = self.run_capture(cap)
        self.assertEqual(projs, [])
        self.assertIn("AGGREGATE_VINTAGE_UNVERIFIABLE",
                      " | ".join(b for _, b in wh))


def _cfbd_snapshot():
    with open(os.path.join(HERE, "cfbd_api_schemas.json"), encoding="utf-8") as fh:
        return json.load(fh)


def _resolve(node, components, ancestors=()):
    while isinstance(node, dict) and "$ref" in node:
        name = node["$ref"].rsplit("/", 1)[-1]
        if name in ancestors:
            return {}, ancestors
        ancestors = ancestors + (name,)
        node = components[name]
    return node, ancestors


def _spec_keys(node, components, ancestors=()):
    """Every property name at any depth of a spec schema (test-side walker,
    independent of the runner's own derivation)."""
    node, ancestors = _resolve(node, components, ancestors)
    if not isinstance(node, dict):
        return set()
    out = set()
    for comb in ("allOf", "anyOf", "oneOf"):
        for sub in node.get(comb) or []:
            out |= _spec_keys(sub, components, ancestors)
    for k, sub in (node.get("properties") or {}).items():
        out.add(k)
        out |= _spec_keys(sub, components, ancestors)
    items = node.get("items")
    if isinstance(items, dict):
        out |= _spec_keys(items, components, ancestors)
    add = node.get("additionalProperties")
    if isinstance(add, dict):
        out |= _spec_keys(add, components, ancestors)
    return out


def _spec_dummy(node, components, ancestors=(), key=None):
    node, ancestors = _resolve(node, components, ancestors)
    if not isinstance(node, dict):
        return None
    t = node.get("type")
    if t == "object" or "properties" in node:
        return {k: _spec_dummy(v, components, ancestors, k)
                for k, v in (node.get("properties") or {}).items()}
    if t == "array":
        items, _ = _resolve(node.get("items") or {}, components, ancestors)
        if isinstance(items, dict) and (items.get("type") == "object" or "properties" in items):
            return [_spec_dummy(node["items"], components, ancestors)]
        return []
    if t == "string":
        return "x"
    if t == "integer":
        return 2026 if key in ("season", "year") else 1
    if t == "number":
        return 1.0
    if t == "boolean":
        return False
    return None


def _spec_row(endpoint_schema, components):
    """One full-field row built from an endpoint's response schema: every
    documented property present, nested objects fully populated."""
    items = (endpoint_schema or {}).get("items") or {}
    return _spec_dummy(items, components)


def _augment(obj, node, components, ancestors=()):
    """Add every spec property a fixture row lacks (recursively), keeping the
    row's operative values: a trimmed fixture row becomes a full-field row."""
    node, ancestors = _resolve(node, components, ancestors)
    if not isinstance(obj, dict) or not isinstance(node, dict):
        return obj
    for k, sub in (node.get("properties") or {}).items():
        if k not in obj:
            obj[k] = _spec_dummy(sub, components, ancestors, k)
        elif isinstance(obj[k], dict):
            _augment(obj[k], sub, components, ancestors)
    return obj


class R7SchemaVocabularyGroundTruth(unittest.TestCase):
    """Round 7 C1-2: the round 6 closure held against every encoding/key
    attack, but ROW_SCHEMA_KEYS was a hand-written vocabulary that did not
    cover CFBD's documented payload fields, so full-field legitimate rows
    (advanced / ratings / returning / teams / venues) were improperly
    withheld -- the auditor's legitimate-rows prong failed. The CFBD half of
    the vocabulary is now DERIVED from the provider's published OpenAPI
    schema, vendored as cfbd_api_schemas.json (see vendor_cfbd_schemas.py);
    these tests pin the derivation to that ground truth."""

    CAPTURE_OK = (NOW - dt.timedelta(minutes=30)).isoformat()

    def test_full_field_spec_rows_pass_the_gate(self):
        snap = _cfbd_snapshot()
        components = snap["components"]
        for channel, ep in sorted(snap["endpoints"].items()):
            row = _spec_row(ep["response_schema"], components)
            with self.subTest(endpoint=channel):
                if channel == "games":
                    # Games rows are event data and are not stamp-scanned by
                    # design; the vocabulary must still cover every field.
                    self.assertEqual(R._unrecognized_fields(row), [])
                    continue
                verdict, _, why = R._gate_verdict(row, NOW, "OK",
                                                  NOW - dt.timedelta(minutes=30))
                self.assertEqual(verdict, "KEEP_CAPTURE", why)

    def test_vocabulary_completeness(self):
        # Every property in the vendored spec schemas is in the derived
        # vocabulary: a future CFBD schema change (re-vendored) fails this
        # test loudly instead of silently withholding every team.
        snap = _cfbd_snapshot()
        components = snap["components"]
        spec_union = set()
        for ep in snap["endpoints"].values():
            spec_union |= _spec_keys(ep["response_schema"], components)
        self.assertEqual(sorted(spec_union - R.CFBD_SCHEMA_KEYS), [])
        self.assertEqual(sorted(spec_union - R.ROW_SCHEMA_KEYS), [])
        # Spot-check the fields the round-6 audit found missing.
        for k in ("totalOpportunies", "powerSuccess", "secondOrderWins",
                  "percentPassingPPA", "alternateNames", "mascot", "grass"):
            self.assertIn(k, R.ROW_SCHEMA_KEYS)

    def test_full_field_rows_end_to_end_capture_verified(self):
        snap = _cfbd_snapshot()
        components = snap["components"]
        cap = fixture()
        for channel, ep in snap["endpoints"].items():
            if channel == "games" or channel not in cap:
                continue  # games: event data, not stamp-scanned (see above)
            items = (ep["response_schema"] or {}).get("items") or {}
            for row in cap[channel]:
                _augment(row, items, components)
        card, projs, wh, ctx = R.run(INTAKE, cap, NOW, lambda *_: cap["_weather"],
                                     capture_observed_utc=self.CAPTURE_OK)
        self.assertTrue(projs)
        self.assertEqual(ctx["aggregate_vintage_withheld"], {})
        self.assertEqual(ctx["adv"]["Michigan"]["vintage_status"], "CAPTURE_VERIFIED")
        self.assertNotIn("AGGREGATE_VINTAGE_UNVERIFIABLE",
                         " | ".join(b for _, b in wh))


if __name__ == "__main__":
    unittest.main()
