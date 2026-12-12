"""Adversarial, OFFLINE tests for exact original CBB board/final receipt joining."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cbbd_frozen_final_join import reconcile, run, Hold, verify_provider_originals
from point_in_time_score_walkforward import audit as walkforward_audit

H = "a" * 64
B = "b" * 64
FREEZE = "2026-11-15T18:00:00Z"
TIP = "2026-11-15T20:00:00Z"
OBS = "2026-11-15T23:30:00Z"


def prediction(id_value="10", *, home="101", away="202"):
    sources = {key: {"sha256": H, "captured_utc": "2026-11-15T17:00:00Z"}
               for key in ("home", "away", "league", "hca")}
    return {"input_index": 0, "game_id": id_value, "season": 2027,
            "status": "PAPER_NON_COUNTED_UNCALIBRATED", "official": False, "stake_u": 0,
            "home_team_id": home, "away_team_id": away,
            "freeze_utc": FREEZE, "tipoff_utc": TIP, "model_sha256": H,
            "home_points": 73.0, "away_points": 69.0, "margin_home": 4.0,
            "total": 142.0, "source_clock_consistent_not_authenticated": sources,
            "expected_value": None}


def board(*items):
    results = deepcopy(list(items or [prediction()]))
    for i, r in enumerate(results):
        r["input_index"] = i
    return {"status": "CBB_POINT_IN_TIME_RESEARCH_ONLY_UNAUTHENTICATED_PAPER_0U",
            "official": False, "stake_u": 0,
            "season": 2027, "freeze_utc": FREEZE,
            "input_rows": len(results),
            "projected_rows": sum(x["status"] == "PAPER_NON_COUNTED_UNCALIBRATED" for x in results),
            "source_sha256": {"schedule": H, "torvik": H, "crosswalk": H, "hca": H},
            "results": results}


def final_row(id_value="10", *, home="101", away="202", observed=OBS):
    return {"input_index": 0, "game_id": id_value,
            "status": "FINAL_RECEIPT_LOCAL_CAPTURE_UNAUTHENTICATED",
            "official": False, "stake_u": 0,
            "final": {"game_id": id_value, "season": 2027,
                      "home_team_id": home, "away_team_id": away,
                      "status": "FINAL", "period": "FG_INCL_OT",
                      "home_score": 75, "away_score": 70,
                      "sha256": B, "published_utc": observed, "captured_utc": observed,
                      "publication_basis": "UPPER_BOUND_LOCAL_OBSERVATION_NOT_PROVIDER_PUBLICATION"}}


def finals(*items):
    records = deepcopy(list(items or [final_row()]))
    for i, r in enumerate(records):
        r["input_index"] = i
    return {"format": "CBBD_LOCAL_FINAL_RECEIPTS_V1",
            "status": "PAPER_0U_SOURCE_NOT_INDEPENDENTLY_ATTESTED",
            "official": False, "stake_u": 0,
            "source_sha256": B, "local_observed_utc": OBS,
            "row_count": len(records), "rows": records}


def originals_from_capture(root):
    """Create exact-byte CBBD mock response + manifest + derived finals."""
    from test_cbbd_prospective_capture import capture, game
    from cbbd_prospective_capture import finals_from_capture
    cap = capture(root, [game()])
    report = Path(root)/"actual_derived_finals.json"
    finals_from_capture(cap["raw_path"], cap["manifest_path"], output_path=report)
    return cap["raw_path"], cap["manifest_path"], report


class StrictCBBJoinTests(unittest.TestCase):
    def test_full_stack_existing_bridge_and_cbbd_final_converter(self):
        """Use the actual prior tools' original byte-based synthetic outputs."""
        from test_torvik_cbbd_pregame_bridge import fixtures
        from test_cbbd_prospective_capture import capture, game
        from torvik_cbbd_pregame_bridge import project_scheduled
        from cbbd_prospective_capture import finals_from_capture
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inputs = fixtures(tmp)
            frozen = project_scheduled(**inputs)
            self.assertEqual(frozen["projected_rows"], 1)
            received = capture(root, [game()])
            result_file = root/"real_module_normalized_finals.json"
            finals_from_capture(received["raw_path"], received["manifest_path"],
                                output_path=result_file)
            ledger, report = reconcile(frozen, json.loads(result_file.read_text()))
            strict_ledger = root/"strict_join_ledger.json"
            strict_audit = root/"strict_join_report.json"
            actual = run(inputs["output_path"], result_file,
                         provider_raw=received["raw_path"],
                         provider_manifest=received["manifest_path"],
                         ledger_path=strict_ledger, audit_path=strict_audit)
            self.assertEqual(actual["matched_rows"], 1)
            self.assertEqual(json.loads(strict_ledger.read_text())[0]["final"]["home_score"], 75)
            self.assertEqual(report["matched_rows"], 1)
            self.assertEqual(report["original_board_projected_rows"], 1)
            self.assertEqual(report["original_board_input_rows"], 1)
            self.assertEqual(ledger[0]["prediction"]["home_team_id"], "101")
            self.assertEqual(ledger[0]["final"]["home_score"], 75)
            self.assertEqual(ledger[0]["final"]["published_utc"],
                             received["observed_utc"])
            self.assertIsNone(ledger[0]["quote"])

    def test_complete_score_join_exact_identity_and_evaluator_compatible(self):
        ledger, report = reconcile(board(), finals())
        self.assertEqual(len(ledger), 1)
        self.assertEqual(report["matched_rows"], 1)
        self.assertEqual(ledger[0]["final"]["home_score"], 75)
        self.assertEqual(ledger[0]["final"]["away_team_id"], "202")
        self.assertIsNone(ledger[0]["quote"])
        self.assertFalse(report["official"])
        self.assertEqual(report["stake_u"], 0)
        evaluated = walkforward_audit(ledger)
        self.assertEqual(evaluated["valid_decided_rows"] if "valid_decided_rows" in evaluated else
                         evaluated["row_statuses"]["VALID_SCORE_RECEIPTS_UNAUTHENTICATED"], 1)
        self.assertEqual(evaluated["walkforward_evaluated_n"], 0)

    def test_no_final_is_preserved_pending_not_omitted(self):
        report_final = finals()
        report_final["rows"] = []
        report_final["row_count"] = 0
        ledger, report = reconcile(board(), report_final)
        self.assertEqual(len(ledger), 1)
        self.assertEqual(report["join_status_counts"]["MISSING_FINAL_RECEIPT"], 1)
        self.assertIsNone(ledger[0]["final"])

    def test_blocked_original_preserved(self):
        orig = prediction()
        orig = {"input_index": 0, "game_id": "10", "status": "BLOCKED",
                "official": False, "stake_u": 0, "reason": "MISSING_HCA"}
        ledger, report = reconcile(board(orig), finals())
        self.assertEqual(report["join_status_counts"]["BLOCKED_ORIGINAL_ROW"], 1)
        self.assertEqual(ledger[0]["prediction"]["reason"], "MISSING_HCA")
        self.assertIsNone(ledger[0]["final"])

    def test_duplicate_original_all_copies_quarantined(self):
        ledger, report = reconcile(board(prediction(), prediction()), finals())
        self.assertEqual(report["matched_rows"], 0)
        self.assertEqual(report["join_status_counts"]["DUPLICATE_ORIGINAL_BOARD_ALL_COPIES"], 2)
        self.assertTrue(all(x["final"] is None for x in ledger))

    def test_duplicate_final_all_copies_quarantined_even_if_first_final(self):
        ledger, report = reconcile(board(), finals(final_row(), final_row()))
        self.assertEqual(report["join_status_counts"]["DUPLICATE_FINAL_RECEIPT_ALL_COPIES"], 1)
        self.assertIsNone(ledger[0]["final"])

    def test_wrong_team_or_season_not_joined(self):
        ledger, report = reconcile(board(), finals(final_row(home="999")))
        self.assertIsNone(ledger[0]["final"])
        self.assertEqual(report["rows"][0]["join_status"], "FINAL_IDENTITY_OR_CLOCK_BLOCKED")
        fr = final_row()
        fr["final"]["season"] = 2026
        ledger, report = reconcile(board(), finals(fr))
        self.assertIsNone(ledger[0]["final"])
        self.assertIn("FINAL_IDENTITY_MISMATCH", report["rows"][0]["reason"])

    def test_wrong_source_hash_does_not_join(self):
        fr = final_row()
        fr["final"]["sha256"] = H
        ledger, report = reconcile(board(), finals(fr))
        self.assertEqual(report["rows"][0]["reason"], "FINAL_SOURCE_DIGEST_MISMATCH")
        self.assertIsNone(ledger[0]["final"])

    def test_forged_earlier_publication_not_joined(self):
        fr = final_row()
        fr["final"]["published_utc"] = "2026-11-15T21:00:00Z"
        ledger, report = reconcile(board(), finals(fr))
        self.assertEqual(report["rows"][0]["reason"], "FINAL_LOCAL_OBSERVATION_CLOCK_MISMATCH")
        self.assertIsNone(ledger[0]["final"])

    def test_live_or_tbd_final_is_not_joined(self):
        fr = final_row()
        fr["status"] = "NOT_FINAL_OR_FUTURE_EVENT"
        fr.pop("final")
        ledger, report = reconcile(board(), finals(fr))
        self.assertIsNone(ledger[0]["final"])
        self.assertEqual(report["rows"][0]["join_status"], "UNAVAILABLE_OR_INVALID_FINAL")

    def test_invalid_original_math_blocks_join(self):
        orig = prediction()
        orig["total"] = 123.5
        ledger, report = reconcile(board(orig), finals())
        self.assertIsNone(ledger[0]["final"])
        self.assertEqual(report["rows"][0]["join_status"], "INVALID_ORIGINAL_PREDICTION")

    def test_original_source_observed_late_blocks_join(self):
        orig = prediction()
        orig["source_clock_consistent_not_authenticated"]["home"]["captured_utc"] = TIP
        ledger, report = reconcile(board(orig), finals())
        self.assertIsNone(ledger[0]["final"])
        self.assertIn("FUTURE_CAPTURE", report["rows"][0]["reason"])

    def test_board_freeze_identity_is_invariant(self):
        orig = prediction()
        orig["freeze_utc"] = "2026-11-15T18:01:00Z"
        ledger, report = reconcile(board(orig), finals())
        self.assertEqual(report["rows"][0]["join_status"], "INVALID_ORIGINAL_PREDICTION")

    def test_unmatched_final_source_census_is_reported(self):
        ledger, report = reconcile(board(), finals(final_row(), final_row("11"), final_row("12")))
        self.assertEqual(report["matched_rows"], 1)
        self.assertEqual(report["unmatched_final_source_rows"], 2)
        self.assertEqual(report["final_source_rows"], 3)
        self.assertEqual(len(ledger), 1)

    def test_invalid_source_index_or_census_fails_whole_import(self):
        fr = finals()
        fr["row_count"] = 0
        with self.assertRaisesRegex(Hold, "FINALS_ROW_CENSUS"):
            reconcile(board(), fr)
        bd = board()
        bd["results"][0]["input_index"] = 44
        with self.assertRaisesRegex(Hold, "BOARD_ROW_INDEX"):
            reconcile(bd, finals())

    def test_nonpaper_promotion_claim_blocks_import(self):
        bd = board()
        bd["official"] = True
        with self.assertRaisesRegex(Hold, "ORIGINAL_BOARD_UNRECOGNIZED"):
            reconcile(bd, finals())
        fr = finals()
        fr["stake_u"] = 1
        with self.assertRaisesRegex(Hold, "ORIGINAL_FINALS_REPORT_UNRECOGNIZED"):
            reconcile(board(), fr)

    def test_original_malformed_id_not_fuzzy_joined(self):
        bd = board(prediction("010"))
        ledger, report = reconcile(bd, finals())
        self.assertEqual(report["rows"][0]["join_status"], "INVALID_BOARD_EVENT_ID")
        self.assertIsNone(ledger[0]["final"])

    def test_nonpostgame_observation_cannot_grade(self):
        fr = final_row(observed="2026-11-15T19:00:00Z")
        f = finals(fr)
        f["local_observed_utc"] = "2026-11-15T19:00:00Z"
        ledger, report = reconcile(board(), f)
        self.assertEqual(report["rows"][0]["join_status"], "FINAL_IDENTITY_OR_CLOCK_BLOCKED")
        self.assertIsNone(ledger[0]["final"])

    def test_create_only_private_two_outputs_with_exact_hash_and_0600(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            board_path = root/"orig.json"
            board_path.write_text(json.dumps(board()))
            provider_raw, provider_manifest, final_path = originals_from_capture(root)
            ledger_path, audit_path = root/"ledger.json", root/"ledger_audit.json"
            result = run(board_path, final_path, provider_raw=provider_raw,
                         provider_manifest=provider_manifest,
                         ledger_path=ledger_path, audit_path=audit_path)
            self.assertEqual(result["matched_rows"], 1)
            self.assertEqual(ledger_path.stat().st_mode & 0o077, 0)
            self.assertEqual(audit_path.stat().st_mode & 0o077, 0)
            report = json.loads(audit_path.read_text())
            self.assertEqual(report["original_frozen_board_file_sha256"],
                             hashlib.sha256(board_path.read_bytes()).hexdigest())
            self.assertEqual(report["ledger_sha256"], hashlib.sha256(ledger_path.read_bytes()).hexdigest())
            with self.assertRaises(FileExistsError):
                run(board_path, final_path, provider_raw=provider_raw,
                    provider_manifest=provider_manifest,
                    ledger_path=ledger_path, audit_path=audit_path)

    def test_invalid_json_duplicate_keys_fail_without_creating_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            board_path = root/"orig.json"
            board_path.write_text('{"status":1,"status":2}')
            provider_raw, provider_manifest, final_path = originals_from_capture(root)
            with self.assertRaisesRegex(Hold, "INVALID_OR_DUPLICATE_JSON_SOURCE"):
                run(board_path, final_path, provider_raw=provider_raw,
                    provider_manifest=provider_manifest,
                    ledger_path=root/"ledger.json", audit_path=root/"audit.json")
            self.assertFalse((root/"ledger.json").exists())
            self.assertFalse((root/"audit.json").exists())

    def test_cli_fails_without_original_raw_provider_receipts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with self.assertRaisesRegex(Hold, "ORIGINAL_CBBD_RAW_AND_MANIFEST_REQUIRED"):
                run(root/"board.json", root/"final.json", provider_raw=None,
                    provider_manifest=None, ledger_path=root/"new.json",
                    audit_path=root/"new_audit.json")

    def test_non_object_derived_final_report_and_row_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw, manifest, report_path = originals_from_capture(root)
            with self.assertRaisesRegex(Hold, "CBBD_DERIVED_FINAL_REPORT_INVALID"):
                verify_provider_originals([], raw, manifest)
            derived = json.loads(report_path.read_text())
            derived["rows"][0] = None
            with self.assertRaisesRegex(Hold, "CBBD_DERIVED_FINAL_ROW_NOT_OBJECT"):
                verify_provider_originals(derived, raw, manifest)

    def test_truncated_derived_rows_rejected_even_with_original_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw, manifest, report_path = originals_from_capture(root)
            derived = json.loads(report_path.read_text())
            self.assertEqual(len(derived["rows"]), derived["row_count"])
            derived["rows"].pop()  # Keep forged row_count unchanged
            with self.assertRaisesRegex(Hold, "CBBD_ORIGINAL_ROW_CENSUS_MISMATCH"):
                verify_provider_originals(derived, raw, manifest)

    def test_edited_final_score_rejected_against_original_raw(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            raw, manifest, report_path=originals_from_capture(root)
            derived=json.loads(report_path.read_text())
            derived["rows"][0]["final"]["home_score"]=99
            with self.assertRaisesRegex(Hold,"DERIVED_FINAL_SCORE_OR_ID_CHANGED_FROM_SOURCE"):
                verify_provider_originals(derived, raw, manifest)

    def test_suppressed_valid_loser_blocks_entire_join(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            raw, manifest, report_path=originals_from_capture(root)
            derived=json.loads(report_path.read_text())
            derived["rows"][0]["status"]="BLOCKED"
            derived["rows"][0].pop("final")
            with self.assertRaisesRegex(Hold,"ORIGINAL_VALID_FINAL_SUPPRESSED"):
                verify_provider_originals(derived, raw, manifest)

    def test_original_raw_tamper_blocks_join_even_if_derived_looks_valid(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            raw, manifest, report_path=originals_from_capture(root)
            Path(raw).write_bytes(Path(raw).read_bytes()+b" ")
            with self.assertRaisesRegex(Hold,"CBBD_ORIGINAL_BYTE_HASH_MISMATCH"):
                verify_provider_originals(json.loads(report_path.read_text()), raw, manifest)

    def test_public_checkout_paths_not_accepted(self):
        from cbbd_frozen_final_join import __file__ as module
        with self.assertRaisesRegex(Hold, "PUBLIC_GIT_REPOSITORY"):
            run(Path(module), Path(module), provider_raw=Path(module),
                provider_manifest=Path(module), ledger_path="/tmp/synth-ledger",
                audit_path="/tmp/synth-audit")

    def test_report_write_failure_rolls_back_ledger_without_touching_sources(self):
        import cbbd_frozen_final_join as module
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inp = root/"board.json"
            inp.write_text(json.dumps(board()))
            provider_raw, provider_manifest, fin = originals_from_capture(root)
            original_hash = hashlib.sha256(inp.read_bytes()).hexdigest()
            real_create = module._private_create
            def failing_create(path, data):
                if str(path).endswith("audit.json"):
                    raise OSError("synthetic audit write failure")
                return real_create(path, data)
            with patch.object(module, "_private_create", side_effect=failing_create):
                with self.assertRaisesRegex(OSError, "synthetic audit write failure"):
                    run(inp, fin, provider_raw=provider_raw,
                        provider_manifest=provider_manifest,
                        ledger_path=root/"ledger.json", audit_path=root/"audit.json")
            self.assertFalse((root/"ledger.json").exists())
            self.assertFalse((root/"audit.json").exists())
            self.assertEqual(hashlib.sha256(inp.read_bytes()).hexdigest(), original_hash)


if __name__ == "__main__":
    unittest.main()


class SecondSourceJoin(unittest.TestCase):
    """CBBD final must be confirmed by an independent ESPN completed game before it can be graded."""
    def espn(self, hs=75, as_=70, start=TIP):
        import cbb_second_source as SS
        return SS.espn_events([json.dumps({"events": [{"id": "901", "date": start, "competitions": [
            {"status": {"type": {"completed": True}},
             "competitors": [{"homeAway": "home", "score": str(hs)}, {"homeAway": "away", "score": str(as_)}]}]}]}).encode()])

    def test_agreement_joins_and_records_second_source(self):
        ledger, report = reconcile(board(), finals(), second_source=self.espn())
        self.assertEqual(report["matched_rows"], 1)
        self.assertEqual(report["rows"][0]["second_source"], ["SECOND_SOURCE_AGREES", "901"])
        self.assertEqual(report["second_source"], "ESPN_SCOREBOARD")

    def test_disagreement_holds_final_not_graded(self):
        ledger, report = reconcile(board(), finals(), second_source=self.espn(75, 72))
        self.assertIsNone(ledger[0]["final"])
        self.assertEqual(report["matched_rows"], 0)
        self.assertEqual((report["rows"][0]["join_status"], report["rows"][0]["reason"]),
                         ("SECOND_SOURCE_HOLD", "SECOND_SOURCE_UNCONFIRMED"))

    def test_reversed_holds(self):
        ledger, report = reconcile(board(), finals(), second_source=self.espn(70, 75))
        self.assertEqual(report["rows"][0]["reason"], "SECOND_SOURCE_HOME_AWAY_REVERSED")

    def test_without_second_source_unchanged_but_flagged(self):
        ledger, report = reconcile(board(), finals())
        self.assertEqual(report["matched_rows"], 1)
        self.assertEqual(report["second_source"], "NONE_SINGLE_SOURCE")
        self.assertIn("FINALS_SINGLE_SOURCE_NOT_CROSS_CHECKED", report["warnings"])
