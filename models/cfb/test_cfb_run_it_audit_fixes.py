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
        full = {k: "x" for k in R.LINEAGE_FIELDS}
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


if __name__ == "__main__":
    unittest.main()
