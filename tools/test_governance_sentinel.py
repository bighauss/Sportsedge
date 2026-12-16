"""Fixture tests for the public governance check. No network and no gh."""
from __future__ import annotations

import ast
import json
from pathlib import Path
import unittest

from tools.governance_sentinel import (
    APPROVAL_SUPERSEDED_BY_LATER_REJECTION,
    CLOSE_REFUSED_UNVERIFIED,
    HUMAN_DO_NOT_MERGE,
    HUMAN_RERUN_REQUIRED_CHECK,
    HUMAN_REVIEW_EXACT_HEAD,
    INCIDENT_SCHEMA,
    LIFECYCLE,
    MERGED_DURING_PAUSE,
    MERGED_WITHOUT_EXACT_HEAD_REVIEW,
    PAUSE_AT,
    REPAIR_NONE,
    REPAIR_REFUSED_MERGE_PAUSE,
    REQUIRED_CHECK_FAILED,
    REQUIRED_CHECK_PENDING,
    REQUIRED_CHECK_SKIPPED,
    SKIP_COUNTED_AS_PASS,
    SKIP_IS_NOT_THE_VERDICT,
    STAGE_ASSIGN,
    STAGE_CLOSE,
    STAGE_DETECT,
    STAGE_INDEPENDENTLY_VERIFY,
    STAGE_REPAIR,
    GovernanceSentinelError,
    MERGE_PAUSE_ON,
    advance_case,
    classify_check_run,
    evaluate,
    open_case,
    parse_fixture,
    report_incident,
)

HEAD = "a" * 40
BEFORE = "2026-12-16T05:23:59Z"
DURING = "2026-12-16T05:24:00Z"

# JSON fixtures. The checker sees text, not the dicts that built it.
FIXTURES = {
    "no_review": """
    {"schema":"sportsedge-public-governance-check-v1","pull_request":{
      "merged":true,"merged_at":"2026-12-16T05:23:59Z",
      "head_sha":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","reviews":[]}}
    """,
    "review_wrong_sha": """
    {"schema":"sportsedge-public-governance-check-v1","pull_request":{
      "merged":true,"merged_at":"2026-12-16T05:23:59Z",
      "head_sha":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
      "reviews":[{"state":"APPROVED","commit_id":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}]}}
    """,
    "approve_exact_head": """
    {"schema":"sportsedge-public-governance-check-v1","pull_request":{
      "merged":true,"merged_at":"2026-12-16T05:23:59Z",
      "head_sha":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
      "reviews":[
        {"state":"APPROVED","commit_id":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"},
        {"state":"APPROVED","commit_id":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}]}}
    """,
    "merge_during_pause": """
    {"schema":"sportsedge-public-governance-check-v1","pull_request":{
      "merged":true,"merged_at":"2026-12-16T05:24:00Z",
      "head_sha":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
      "reviews":[{"state":"APPROVED","commit_id":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}]}}
    """,
    "merge_before_pause": """
    {"schema":"sportsedge-public-governance-check-v1","pull_request":{
      "merged":true,"merged_at":"2026-12-16T05:23:59Z",
      "head_sha":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
      "reviews":[{"state":"APPROVED","commit_id":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}]}}
    """,
    "skipped_twin_claimed_as_pass": """
    {"schema":"sportsedge-public-governance-check-v1",
     "check_run":{"name":"trusted-high-risk-manifest","event_name":"pull_request",
                  "conclusion":"skipped"},
     "claimed_as_verdict":true}
    """,
    "skipped_twin_not_claimed": """
    {"schema":"sportsedge-public-governance-check-v1",
     "check_run":{"name":"trusted-high-risk-manifest","event_name":"pull_request",
                  "conclusion":"skipped"},
     "claimed_as_verdict":false}
    """,
}


def _pr(merged_at, reviews, *, merged=True, head=HEAD):
    return {
        "schema": "sportsedge-public-governance-check-v1",
        "pull_request": {
            "merged": merged,
            "merged_at": merged_at,
            "head_sha": head,
            "reviews": reviews,
        },
    }


def _approve(commit_id):
    return {"state": "APPROVED", "commit_id": commit_id}


def _check(conclusion, *, event="pull_request", name="trusted-high-risk-manifest",
           claimed=False):
    return {
        "schema": "sportsedge-public-governance-check-v1",
        "check_run": {
            "name": name,
            "event_name": event,
            "conclusion": conclusion,
        },
        "claimed_as_verdict": claimed,
    }


class GovernanceSentinelTests(unittest.TestCase):
    def test_docstring_is_the_public_check_not_a_private_sentinel(self):
        import tools.governance_sentinel as mod
        doc = mod.__doc__ or ""
        self.assertIn("public governance check", doc)
        self.assertIn("not a private Sentinel replacement", doc)
        self.assertIn("PAPER / 0u", doc)
        self.assertIn("does not call the network", doc)
        self.assertIn("GitHub check-run JSON", doc)

    def test_module_does_not_import_network_process_or_gh(self):
        source = Path(__file__).resolve().parent / "governance_sentinel.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        forbidden = {"urllib", "requests", "http", "socket", "subprocess", "gh"}
        self.assertTrue(imported.isdisjoint(forbidden))
        text = source.read_text(encoding="utf-8")
        self.assertNotIn("api.github.com", text)

    def test_no_review_on_a_merged_pr(self):
        report = evaluate(FIXTURES["no_review"])
        self.assertEqual(report["violations"], [MERGED_WITHOUT_EXACT_HEAD_REVIEW])
        self.assertNotIn(MERGED_DURING_PAUSE, report["violations"])
        self.assertIs(report["auto_revert"], False)

    def test_review_on_the_wrong_sha_does_not_count(self):
        report = evaluate(FIXTURES["review_wrong_sha"])
        self.assertEqual(report["violations"], [MERGED_WITHOUT_EXACT_HEAD_REVIEW])
        self.assertNotIn(MERGED_DURING_PAUSE, report["result_codes"])

    def test_approve_on_the_exact_head_is_clean(self):
        report = evaluate(FIXTURES["approve_exact_head"])
        self.assertEqual(report["violations"], [])
        self.assertEqual(report["result_codes"], [])
        self.assertIs(report["auto_revert"], False)
        self.assertIs(report["pause_lifted"], False)

    def test_merge_during_the_pause_is_reported_and_not_reverted(self):
        report = evaluate(FIXTURES["merge_during_pause"])
        self.assertEqual(report["violations"], [MERGED_DURING_PAUSE])
        self.assertEqual(json.loads(FIXTURES["merge_during_pause"])["pull_request"]["merged_at"],
                         PAUSE_AT)
        self.assertIs(report["auto_revert"], False)
        self.assertIs(report["pause_lifted"], False)
        later = evaluate(json.dumps(_pr("2026-12-16T05:26:05Z", [_approve(HEAD)])))
        self.assertEqual(later["violations"], [MERGED_DURING_PAUSE])

    def test_merge_before_the_pause_is_clean(self):
        report = evaluate(FIXTURES["merge_before_pause"])
        self.assertEqual(report["violations"], [])
        self.assertNotEqual(BEFORE, PAUSE_AT)

    def test_skipped_twin_claimed_as_pass_is_a_violation(self):
        report = evaluate(FIXTURES["skipped_twin_claimed_as_pass"])
        direct = classify_check_run(
            json.loads(FIXTURES["skipped_twin_claimed_as_pass"])["check_run"],
            claimed_as_verdict=True,
        )
        self.assertEqual(report["violations"], [SKIP_COUNTED_AS_PASS])
        self.assertEqual(report["result_codes"], [
            SKIP_COUNTED_AS_PASS, SKIP_IS_NOT_THE_VERDICT,
        ])
        self.assertIn(SKIP_IS_NOT_THE_VERDICT, direct["result_codes"])
        self.assertIs(report["counts_as_pass"], False)
        self.assertIs(report["counts_as_failure"], False)
        self.assertIs(report["is_pull_request_twin"], True)
        self.assertIs(report["is_verdict_job"], False)
        self.assertIs(report["auto_revert"], False)

    def test_skipped_twin_not_claimed_as_the_verdict_is_not_a_violation(self):
        report = evaluate(FIXTURES["skipped_twin_not_claimed"])
        self.assertEqual(report["violations"], [])
        self.assertEqual(report["result_codes"], [])
        self.assertNotIn(SKIP_COUNTED_AS_PASS, report["result_codes"])
        self.assertNotIn(SKIP_IS_NOT_THE_VERDICT, report["result_codes"])
        self.assertIs(report["counts_as_pass"], False)
        self.assertIs(report["counts_as_failure"], False)
        self.assertIs(report["is_pull_request_twin"], True)

    def test_success_on_the_twin_claimed_as_verdict_is_not_a_real_pass(self):
        report = evaluate(json.dumps(_check("success", claimed=True)))
        self.assertEqual(report["violations"], [SKIP_COUNTED_AS_PASS])
        self.assertNotIn(SKIP_IS_NOT_THE_VERDICT, report["result_codes"])
        self.assertIs(report["counts_as_pass"], False)
        self.assertIs(report["counts_as_failure"], False)

    def test_pull_request_target_job_is_the_verdict_not_the_twin(self):
        report = evaluate(json.dumps(_check(
            "success", event="pull_request_target", claimed=True,
        )))
        self.assertEqual(report["violations"], [])
        self.assertIs(report["is_verdict_job"], True)
        self.assertIs(report["is_pull_request_twin"], False)
        self.assertIs(report["counts_as_pass"], False)

    def test_comment_on_the_exact_head_is_not_a_formal_approve(self):
        review = {"state": "COMMENTED", "commit_id": HEAD}
        report = evaluate(json.dumps(_pr(BEFORE, [review])))
        self.assertEqual(report["violations"], [MERGED_WITHOUT_EXACT_HEAD_REVIEW])

    def test_changes_requested_on_the_exact_head_does_not_count(self):
        review = {"state": "CHANGES_REQUESTED", "commit_id": HEAD}
        report = evaluate(json.dumps(_pr(BEFORE, [review])))
        self.assertIn(MERGED_WITHOUT_EXACT_HEAD_REVIEW, report["violations"])

    def test_github_head_object_matches_commit_id(self):
        raw = json.dumps({
            "pull_request": {
                "state": "MERGED",
                "merged_at": BEFORE,
                "head": {"sha": HEAD},
                "reviews": [_approve(HEAD)],
            },
        })
        self.assertEqual(evaluate(raw)["violations"], [])

    def test_unmerged_pr_is_not_a_merge_violation(self):
        report = evaluate(json.dumps(_pr(DURING, [], merged=False)))
        self.assertEqual(report["violations"], [])

    def test_zero_reviews_during_pause_reports_both_codes_without_revert(self):
        # Public shape of a pause merge: no formal APPROVE, merged_at >= pause.
        # Reporting is not a revert of #777 or #778 and does not lift the pause.
        report = evaluate(json.dumps(_pr("2026-12-16T05:26:09Z", [])))
        self.assertEqual(report["violations"], [
            MERGED_DURING_PAUSE,
            MERGED_WITHOUT_EXACT_HEAD_REVIEW,
        ])
        self.assertIs(report["auto_revert"], False)
        self.assertIs(report["pause_lifted"], False)

    def test_duplicate_json_key_is_refused(self):
        raw = b'{"pull_request": {"merged": true, "merged": false}}'
        with self.assertRaisesRegex(GovernanceSentinelError, "DUPLICATE_JSON_KEY"):
            parse_fixture(raw)

    def test_evaluate_does_not_mutate_the_fixture_object(self):
        fixture = _pr(BEFORE, [])
        snapshot = json.dumps(fixture, sort_keys=True)
        evaluate(fixture)
        self.assertEqual(json.dumps(fixture, sort_keys=True), snapshot)

    def test_check_suite_event_identifies_the_twin(self):
        raw = json.dumps({
            "check_run": {
                "name": "trusted-high-risk-manifest",
                "conclusion": "skipped",
                "check_suite": {"event": "pull_request"},
            },
            "claimed_as_verdict": True,
        })
        report = evaluate(raw)
        self.assertEqual(report["violations"], [SKIP_COUNTED_AS_PASS])
        self.assertIn(SKIP_IS_NOT_THE_VERDICT, report["result_codes"])

    def test_later_rejection_supersedes_an_earlier_approval(self):
        reviews = [
            {"state": "APPROVED", "commit_id": HEAD, "submitted_at": "2026-12-16T04:00:00Z"},
            {"state": "COMMENTED", "commit_id": HEAD, "submitted_at": "2026-12-16T04:10:00Z"},
            {"state": "CHANGES_REQUESTED", "commit_id": HEAD, "submitted_at": "2026-12-16T04:20:00Z"},
        ]
        report = evaluate(json.dumps(_pr(BEFORE, reviews)))
        self.assertEqual(report["violations"], [
            APPROVAL_SUPERSEDED_BY_LATER_REJECTION,
            MERGED_WITHOUT_EXACT_HEAD_REVIEW,
        ])
        dismissed = [
            {"state": "CHANGES_REQUESTED", "commit_id": HEAD, "submitted_at": "2026-12-16T04:30:00Z"},
            {"state": "APPROVED", "commit_id": HEAD, "submitted_at": "2026-12-16T04:00:00Z"},
            {"state": "DISMISSED", "commit_id": HEAD, "submitted_at": "2026-12-16T04:40:00Z"},
        ]
        again = evaluate(json.dumps(_pr(BEFORE, dismissed)))
        self.assertEqual(again["violations"], [
            APPROVAL_SUPERSEDED_BY_LATER_REJECTION,
            MERGED_WITHOUT_EXACT_HEAD_REVIEW,
        ])

    def test_lone_changes_requested_is_not_a_superseded_approval(self):
        review = {"state": "CHANGES_REQUESTED", "commit_id": HEAD, "submitted_at": "2026-12-16T04:00:00Z"}
        report = evaluate(json.dumps(_pr(BEFORE, [review])))
        self.assertEqual(report["violations"], [MERGED_WITHOUT_EXACT_HEAD_REVIEW])
        self.assertNotIn(APPROVAL_SUPERSEDED_BY_LATER_REJECTION, report["violations"])

    def test_later_approval_stands_and_a_comment_does_not_unset_it(self):
        reviews = [
            {"state": "CHANGES_REQUESTED", "commit_id": HEAD, "submitted_at": "2026-12-16T04:00:00Z"},
            {"state": "APPROVED", "commit_id": HEAD, "submitted_at": "2026-12-16T04:10:00Z"},
            {"state": "COMMENTED", "commit_id": HEAD, "submitted_at": "2026-12-16T04:20:00Z"},
        ]
        report = evaluate(json.dumps(_pr(BEFORE, reviews)))
        self.assertEqual(report["violations"], [])
        other_sha = [
            {"state": "APPROVED", "commit_id": HEAD, "submitted_at": "2026-12-16T04:00:00Z"},
            {"state": "CHANGES_REQUESTED", "commit_id": "b" * 40, "submitted_at": "2026-12-16T05:00:00Z"},
        ]
        self.assertEqual(evaluate(json.dumps(_pr(BEFORE, other_sha)))["violations"], [])

    def test_github_check_runs_flag_failure_skip_and_pending(self):
        fixture = {
            "schema": "sportsedge-public-governance-check-v1",
            "required_checks": ["trusted-high-risk-manifest", "unit", "lint"],
            "check_runs": [
                {
                    "name": "trusted-high-risk-manifest",
                    "status": "completed",
                    "conclusion": "skipped",
                    "check_suite": {"event": "pull_request"},
                },
                {
                    "name": "trusted-high-risk-manifest",
                    "status": "completed",
                    "conclusion": "failure",
                    "completed_at": "2026-12-16T05:00:00Z",
                    "check_suite": {"event": "pull_request_target"},
                },
                {
                    "name": "unit",
                    "status": "completed",
                    "conclusion": "skipped",
                    "check_suite": {"event": "pull_request"},
                },
                {
                    "name": "lint",
                    "status": "in_progress",
                    "conclusion": None,
                    "check_suite": {"event": "pull_request"},
                },
            ],
        }
        report = evaluate(fixture)
        self.assertEqual(report["violations"], [
            REQUIRED_CHECK_FAILED,
            REQUIRED_CHECK_PENDING,
            REQUIRED_CHECK_SKIPPED,
        ])
        self.assertIs(report["counts_as_failure"], True)
        self.assertIs(report["counts_as_pass"], False)
        self.assertIs(report["auto_revert"], False)

    def test_designed_twin_skip_is_not_a_required_check_failure(self):
        fixture = {
            "required_checks": ["trusted-high-risk-manifest"],
            "check_runs": [{
                "name": "trusted-high-risk-manifest",
                "status": "completed",
                "conclusion": "skipped",
                "check_suite": {"event": "pull_request"},
            }],
        }
        report = evaluate(fixture)
        self.assertEqual(report["violations"], [])
        self.assertIs(report["counts_as_failure"], False)
        self.assertIs(report["counts_as_pass"], False)

    def test_successful_verdict_is_not_counted_as_a_pass(self):
        fixture = {
            "github_checks": {
                "required_checks": ["trusted-high-risk-manifest"],
                "check_runs": [{
                    "name": "trusted-high-risk-manifest",
                    "status": "completed",
                    "conclusion": "success",
                    "check_suite": {"event": "pull_request_target"},
                }],
            },
        }
        report = evaluate(fixture)
        self.assertEqual(report["violations"], [])
        self.assertIs(report["counts_as_pass"], False)
        self.assertIs(report["counts_as_failure"], False)

    def test_other_failure_conclusions_are_required_check_failures(self):
        for conclusion in (
            "timed_out", "cancelled", "startup_failure", "action_required", "stale",
        ):
            fixture = {
                "required_checks": ["unit"],
                "check_runs": [{
                    "name": "unit",
                    "status": "completed",
                    "conclusion": conclusion,
                    "check_suite": {"id": 1},
                }],
            }
            report = evaluate(fixture)
            self.assertEqual(report["violations"], [REQUIRED_CHECK_FAILED], conclusion)
            self.assertIs(report["counts_as_failure"], True, conclusion)
            self.assertIs(report["counts_as_pass"], False, conclusion)

    def test_report_incident_schema_and_no_network_calls(self):
        source = Path(__file__).resolve().parent / "governance_sentinel.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        called = set()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if isinstance(func, ast.Name):
                called.add(func.id)
            elif isinstance(func, ast.Attribute):
                called.add(func.attr)
        forbidden = {
            "urlopen", "urlretrieve", "Popen", "popen", "system",
            "check_output", "check_call", "socket", "connect",
            "getaddrinfo", "create_connection",
        }
        self.assertTrue(called.isdisjoint(forbidden))
        incident = report_incident(FIXTURES["approve_exact_head"])
        self.assertEqual(incident["schema"], INCIDENT_SCHEMA)
        self.assertEqual(set(incident), {
            "schema", "detected_codes", "verified", "repair_action",
            "counts_as_pass", "counts_as_failure", "auto_revert", "pause_lifted",
        })
        self.assertIs(incident["auto_revert"], False)
        self.assertIs(incident["pause_lifted"], False)
        self.assertIs(incident["counts_as_pass"], False)

    def test_clean_verdict_is_verified_with_no_repair(self):
        incident = report_incident(json.dumps(_pr(BEFORE, [_approve(HEAD)])))
        self.assertEqual(incident["detected_codes"], [])
        self.assertIs(incident["verified"], True)
        self.assertEqual(incident["repair_action"], REPAIR_NONE)
        self.assertIs(incident["counts_as_pass"], False)
        self.assertIs(incident["counts_as_failure"], False)
        runs = [{
            "name": "trusted-high-risk-manifest",
            "status": "completed",
            "conclusion": "success",
            "check_suite": {"event": "pull_request_target"},
        }]
        clean = report_incident(runs, _pr(BEFORE, [_approve(HEAD)])["pull_request"])
        self.assertEqual(clean["detected_codes"], [])
        self.assertIs(clean["verified"], True)
        self.assertEqual(clean["repair_action"], REPAIR_NONE)
        self.assertIs(clean["counts_as_pass"], False)

    def test_required_check_failure_pending_and_skip_ask_for_a_rerun(self):
        failed = report_incident([{
            "name": "unit",
            "status": "completed",
            "conclusion": "failure",
        }])
        self.assertEqual(failed["detected_codes"], [REQUIRED_CHECK_FAILED])
        self.assertIs(failed["verified"], False)
        self.assertEqual(failed["repair_action"], HUMAN_RERUN_REQUIRED_CHECK)
        self.assertIs(failed["counts_as_failure"], True)
        self.assertIs(failed["auto_revert"], False)
        pending = report_incident({
            "name": "lint",
            "status": "queued",
            "conclusion": None,
        })
        self.assertEqual(pending["detected_codes"], [REQUIRED_CHECK_PENDING])
        self.assertEqual(pending["repair_action"], HUMAN_RERUN_REQUIRED_CHECK)
        self.assertIs(pending["verified"], False)
        skipped = report_incident([{
            "name": "unit",
            "status": "completed",
            "conclusion": "skipped",
            "check_suite": {"event": "pull_request"},
        }])
        self.assertEqual(skipped["detected_codes"], [REQUIRED_CHECK_SKIPPED])
        self.assertEqual(skipped["repair_action"], HUMAN_RERUN_REQUIRED_CHECK)
        self.assertIs(skipped["counts_as_failure"], False)

    def test_designed_twin_skip_is_not_an_incident(self):
        runs = [{
            "name": "trusted-high-risk-manifest",
            "status": "completed",
            "conclusion": "skipped",
            "check_suite": {"event": "pull_request"},
        }]
        incident = report_incident(runs)
        self.assertEqual(incident["detected_codes"], [])
        self.assertIs(incident["verified"], True)
        self.assertEqual(incident["repair_action"], REPAIR_NONE)
        self.assertIs(incident["counts_as_pass"], False)

    def test_skip_counted_as_pass_needs_exact_head_review(self):
        incident = report_incident(FIXTURES["skipped_twin_claimed_as_pass"])
        self.assertEqual(incident["detected_codes"], [SKIP_COUNTED_AS_PASS])
        self.assertNotIn(SKIP_IS_NOT_THE_VERDICT, incident["detected_codes"])
        self.assertIs(incident["verified"], False)
        self.assertEqual(incident["repair_action"], HUMAN_REVIEW_EXACT_HEAD)
        self.assertIs(incident["auto_revert"], False)
        self.assertIs(incident["pause_lifted"], False)

    def test_missing_or_superseded_exact_head_review_is_human_review(self):
        missing = report_incident(FIXTURES["no_review"])
        self.assertEqual(missing["detected_codes"], [MERGED_WITHOUT_EXACT_HEAD_REVIEW])
        self.assertEqual(missing["repair_action"], HUMAN_REVIEW_EXACT_HEAD)
        self.assertIs(missing["verified"], False)
        reviews = [
            {"state": "APPROVED", "commit_id": HEAD, "submitted_at": "2026-12-16T04:00:00Z"},
            {"state": "CHANGES_REQUESTED", "commit_id": HEAD, "submitted_at": "2026-12-16T04:20:00Z"},
        ]
        superseded = report_incident(_pr(BEFORE, reviews))
        self.assertEqual(superseded["detected_codes"], [
            APPROVAL_SUPERSEDED_BY_LATER_REJECTION,
            MERGED_WITHOUT_EXACT_HEAD_REVIEW,
        ])
        self.assertEqual(superseded["repair_action"], HUMAN_REVIEW_EXACT_HEAD)

    def test_merged_during_pause_is_do_not_merge_even_with_other_codes(self):
        paused = report_incident(FIXTURES["merge_during_pause"])
        self.assertEqual(paused["detected_codes"], [MERGED_DURING_PAUSE])
        self.assertEqual(json.loads(FIXTURES["merge_during_pause"])["pull_request"]["merged_at"],
                         PAUSE_AT)
        self.assertEqual(paused["repair_action"], HUMAN_DO_NOT_MERGE)
        self.assertIs(paused["verified"], False)
        self.assertIs(paused["auto_revert"], False)
        self.assertIs(paused["pause_lifted"], False)
        pr = {
            "merged": True,
            "merged_at": "2026-12-16T05:26:09Z",
            "head_sha": HEAD,
            "reviews": [],
        }
        runs = [{
            "name": "unit",
            "status": "completed",
            "conclusion": "failure",
        }]
        both = report_incident(runs, pr)
        self.assertEqual(both["detected_codes"], [
            MERGED_DURING_PAUSE,
            MERGED_WITHOUT_EXACT_HEAD_REVIEW,
            REQUIRED_CHECK_FAILED,
        ])
        self.assertEqual(both["repair_action"], HUMAN_DO_NOT_MERGE)
        self.assertIs(both["counts_as_failure"], True)

    def test_exact_head_review_outranks_a_required_check_rerun(self):
        pr = _pr(BEFORE, [])["pull_request"]
        runs = [{
            "name": "unit",
            "status": "in_progress",
            "conclusion": None,
        }]
        incident = report_incident(runs, pr)
        self.assertEqual(incident["detected_codes"], [
            MERGED_WITHOUT_EXACT_HEAD_REVIEW,
            REQUIRED_CHECK_PENDING,
        ])
        self.assertEqual(incident["repair_action"], HUMAN_REVIEW_EXACT_HEAD)
        self.assertIs(incident["verified"], False)

    def test_explicit_required_checks_are_not_widened(self):
        fixture = {
            "required_checks": ["unit"],
            "check_runs": [
                {"name": "unit", "status": "completed", "conclusion": "success"},
                {"name": "lint", "status": "completed", "conclusion": "failure"},
            ],
        }
        incident = report_incident(fixture)
        self.assertEqual(incident["detected_codes"], [])
        self.assertIs(incident["verified"], True)
        self.assertEqual(incident["repair_action"], REPAIR_NONE)
        wrapped = {
            "github_checks": {
                "required_checks": ["unit"],
                "check_runs": [{
                    "name": "unit",
                    "status": "completed",
                    "conclusion": "failure",
                }],
            },
        }
        failed = report_incident(json.dumps(wrapped).encode("utf-8"))
        self.assertEqual(failed["detected_codes"], [REQUIRED_CHECK_FAILED])
        self.assertEqual(failed["repair_action"], HUMAN_RERUN_REQUIRED_CHECK)

    def test_pull_request_argument_overrides_and_inputs_are_not_mutated(self):
        fixture = json.loads(FIXTURES["approve_exact_head"])
        pause = json.loads(FIXTURES["merge_during_pause"])["pull_request"]
        runs = [{
            "name": "unit",
            "status": "completed",
            "conclusion": "success",
            "check_suite": {"event": "pull_request"},
        }]
        before = (
            json.dumps(fixture, sort_keys=True),
            json.dumps(pause, sort_keys=True),
            json.dumps(runs, sort_keys=True),
        )
        incident = report_incident(runs, pause)
        self.assertEqual(incident["repair_action"], HUMAN_DO_NOT_MERGE)
        self.assertEqual(incident["detected_codes"], [MERGED_DURING_PAUSE])
        overridden = report_incident(fixture, pause)
        self.assertEqual(overridden["detected_codes"], [MERGED_DURING_PAUSE])
        self.assertEqual(overridden["repair_action"], HUMAN_DO_NOT_MERGE)
        self.assertEqual((
            json.dumps(fixture, sort_keys=True),
            json.dumps(pause, sort_keys=True),
            json.dumps(runs, sort_keys=True),
        ), before)

    def test_bad_incident_input_is_refused_without_a_repair_side_effect(self):
        with self.assertRaisesRegex(GovernanceSentinelError, "INVALID_CHECK_RUNS"):
            report_incident(42)
        with self.assertRaisesRegex(GovernanceSentinelError, "INVALID_PULL_REQUEST"):
            report_incident([], pull_request=["not-a-pr"])
        with self.assertRaisesRegex(GovernanceSentinelError, "UNKNOWN_SCHEMA"):
            report_incident({"schema": "other-schema"})

    def test_pause_on_refuses_repair_and_unverified_close(self):
        self.assertEqual(LIFECYCLE, (
            "DETECT", "CLASSIFY", "ASSIGN", "REPAIR", "TEST",
            "INDEPENDENTLY VERIFY", "CLOSE",
        ))
        paused = open_case(FIXTURES["approve_exact_head"])
        self.assertEqual(paused["stage"], STAGE_DETECT)
        self.assertEqual(paused["detected_codes"], [])
        self.assertIs(paused["merge_pause"], True)
        self.assertIs(MERGE_PAUSE_ON, True)
        with self.assertRaisesRegex(GovernanceSentinelError, "PAUSE_NOT_CALLER_CONTROLLED"):
            open_case(FIXTURES["approve_exact_head"], merge_pause=False)
        self.assertIs(paused["pause_lifted"], False)
        self.assertIs(paused["merged"], False)
        self.assertEqual(paused["official_counted"], 0)
        assigned = advance_case(advance_case(paused, "CLASSIFY"), STAGE_ASSIGN)
        self.assertEqual(assigned["repair_action"], REPAIR_NONE)
        self.assertEqual(paused["stage"], STAGE_DETECT)
        with self.assertRaisesRegex(GovernanceSentinelError, REPAIR_REFUSED_MERGE_PAUSE):
            advance_case(assigned, STAGE_REPAIR, {"action": REPAIR_NONE, "actor": "author"})
        forced = dict(assigned)
        forced["merge_pause"] = False
        with self.assertRaisesRegex(GovernanceSentinelError, REPAIR_REFUSED_MERGE_PAUSE):
            advance_case(forced, STAGE_REPAIR, {"action": REPAIR_NONE, "actor": "author"})
        self.assertEqual(assigned["stage"], STAGE_ASSIGN)
        self.assertIs(assigned["repaired"], False)
        with self.assertRaisesRegex(GovernanceSentinelError, CLOSE_REFUSED_UNVERIFIED):
            advance_case(assigned, STAGE_CLOSE, {"confirm": True})
        with self.assertRaisesRegex(GovernanceSentinelError, CLOSE_REFUSED_UNVERIFIED):
            advance_case(paused, STAGE_CLOSE, {"confirm": True})
        with self.assertRaisesRegex(GovernanceSentinelError, "STAGE_OUT_OF_ORDER"):
            advance_case(paused, STAGE_REPAIR, {"action": REPAIR_NONE, "actor": "author"})
        missing = open_case(FIXTURES["no_review"])
        self.assertEqual(missing["detected_codes"], [MERGED_WITHOUT_EXACT_HEAD_REVIEW])
        missing_assigned = advance_case(advance_case(missing, "CLASSIFY"), "ASSIGN")
        self.assertEqual(missing_assigned["repair_action"], HUMAN_REVIEW_EXACT_HEAD)
        with self.assertRaisesRegex(GovernanceSentinelError, REPAIR_REFUSED_MERGE_PAUSE):
            advance_case(missing_assigned, "REPAIR", {
                "action": HUMAN_REVIEW_EXACT_HEAD, "actor": "author",
            })
        during = open_case(FIXTURES["merge_during_pause"])
        during_assigned = advance_case(advance_case(during, "CLASSIFY"), "ASSIGN")
        self.assertEqual(during_assigned["detected_codes"], [MERGED_DURING_PAUSE])
        self.assertEqual(during_assigned["repair_action"], HUMAN_DO_NOT_MERGE)
        with self.assertRaisesRegex(GovernanceSentinelError, REPAIR_REFUSED_MERGE_PAUSE):
            advance_case(during_assigned, "REPAIR", {
                "action": HUMAN_DO_NOT_MERGE, "actor": "author",
            })

    def test_lifecycle_closes_only_after_an_independent_verifier(self):
        runs = [{
            "name": "unit",
            "status": "completed",
            "conclusion": "failure",
            "check_suite": {"event": "pull_request"},
        }]
        snapshot = json.dumps(runs, sort_keys=True)
        import tools.governance_sentinel as sentinel
        previous = sentinel.MERGE_PAUSE_ON
        sentinel.MERGE_PAUSE_ON = False
        try:
            case = open_case(runs)
            self.assertEqual(json.dumps(runs, sort_keys=True), snapshot)
            self.assertEqual(case["detected_codes"], [REQUIRED_CHECK_FAILED])
            self.assertIs(case["counts_as_failure"], True)
            self.assertIs(case["counts_as_pass"], False)
            self.assertIs(case["merge_pause"], False)
            tampered = open_case(FIXTURES["no_review"])
            tampered["detected_codes"] = []
            with self.assertRaisesRegex(GovernanceSentinelError, "CASE_TAMPERED"):
                advance_case(tampered, "CLASSIFY")
            self.assertEqual(tampered["stage"], STAGE_DETECT)
            classified = advance_case(case, "CLASSIFY")
            assigned = advance_case(classified, "ASSIGN")
            self.assertEqual(assigned["classified_codes"], [REQUIRED_CHECK_FAILED])
            self.assertIs(assigned["codes_agree"], True)
            self.assertEqual(assigned["repair_action"], HUMAN_RERUN_REQUIRED_CHECK)
            self.assertEqual(case["stage"], STAGE_DETECT)
            with self.assertRaisesRegex(GovernanceSentinelError, "INVALID_EVIDENCE"):
                advance_case(assigned, "REPAIR", {})
            with self.assertRaisesRegex(GovernanceSentinelError, "INVALID_EVIDENCE"):
                advance_case(assigned, "REPAIR", {
                    "action": HUMAN_REVIEW_EXACT_HEAD, "actor": "author",
                })
            with self.assertRaisesRegex(GovernanceSentinelError, "MERGE_REFUSED"):
                advance_case(assigned, "REPAIR", {
                    "action": HUMAN_RERUN_REQUIRED_CHECK, "actor": "author", "merge": True,
                })
            repaired = advance_case(assigned, "REPAIR", {
                "action": HUMAN_RERUN_REQUIRED_CHECK, "actor": "author",
            })
            self.assertEqual(repaired["stage"], STAGE_REPAIR)
            self.assertIs(repaired["repaired"], True)
            self.assertIs(repaired["merged"], False)
            self.assertIs(repaired["pause_lifted"], False)
            self.assertIs(repaired["auto_revert"], False)
            command = "python3.11 -m unittest tools.test_governance_sentinel"
            with self.assertRaisesRegex(GovernanceSentinelError, "TEST_NOT_PASSED"):
                advance_case(repaired, "TEST", {"passed": False, "command": command})
            with self.assertRaisesRegex(GovernanceSentinelError, "INVALID_EVIDENCE"):
                advance_case(repaired, "TEST", {"passed": True, "command": " "})
            with self.assertRaisesRegex(GovernanceSentinelError, "INVALID_EVIDENCE"):
                advance_case(repaired, "TEST", {"passed": 1, "command": command})
            tested = advance_case(repaired, "TEST", {"passed": True, "command": command})
            self.assertIs(tested["test_passed"], True)
            self.assertIs(tested["counts_as_pass"], False)
            with self.assertRaisesRegex(GovernanceSentinelError, CLOSE_REFUSED_UNVERIFIED):
                advance_case(tested, STAGE_CLOSE, {"confirm": True})
            with self.assertRaisesRegex(GovernanceSentinelError, "NOT_INDEPENDENT"):
                advance_case(tested, STAGE_INDEPENDENTLY_VERIFY, {
                    "verifier": "author", "agrees": True,
                })
            with self.assertRaisesRegex(GovernanceSentinelError, "NOT_VERIFIED"):
                advance_case(tested, "INDEPENDENTLY VERIFY", {
                    "verifier": "reviewer", "agrees": False,
                })
            with self.assertRaisesRegex(GovernanceSentinelError, "NOT_VERIFIED"):
                advance_case(tested, "INDEPENDENTLY VERIFY", {"verifier": "reviewer"})
            verified = advance_case(tested, "INDEPENDENTLY VERIFY", {
                "verifier": "reviewer", "agrees": True,
            })
            self.assertIs(verified["independently_verified"], True)
            self.assertEqual(verified["stage"], STAGE_INDEPENDENTLY_VERIFY)
            self.assertNotEqual(verified["actor"].casefold(), verified["verifier"].casefold())
            with self.assertRaisesRegex(GovernanceSentinelError, "INVALID_EVIDENCE"):
                advance_case(verified, "CLOSE", {})
            with self.assertRaisesRegex(GovernanceSentinelError, "MERGE_REFUSED"):
                advance_case(verified, "CLOSE", {"confirm": True, "merge": True})
            closed = advance_case(verified, "CLOSE", {"confirm": True})
            self.assertEqual(closed["stage"], STAGE_CLOSE)
            self.assertIs(closed["closed"], True)
            self.assertIs(closed["merged"], False)
            self.assertIs(closed["auto_revert"], False)
            self.assertIs(closed["pause_lifted"], False)
            self.assertIs(closed["counts_as_pass"], False)
            self.assertEqual(closed["official_counted"], 0)
            self.assertEqual(closed["detected_codes"], [REQUIRED_CHECK_FAILED])
            with self.assertRaisesRegex(GovernanceSentinelError, "CASE_CLOSED"):
                advance_case(closed, "CLOSE", {"confirm": True})
        finally:
            sentinel.MERGE_PAUSE_ON = previous
        self.assertIs(sentinel.MERGE_PAUSE_ON, True)

    def test_lifecycle_refuses_empty_or_skipped_input(self):
        with self.assertRaisesRegex(GovernanceSentinelError, "JSON_EMPTY"):
            open_case(None)
        with self.assertRaisesRegex(GovernanceSentinelError, "JSON_EMPTY"):
            open_case([])
        with self.assertRaisesRegex(GovernanceSentinelError, "JSON_EMPTY"):
            open_case({})
        with self.assertRaisesRegex(GovernanceSentinelError, "PAUSE_NOT_CALLER_CONTROLLED"):
            open_case(FIXTURES["approve_exact_head"], merge_pause="off")
        with self.assertRaisesRegex(GovernanceSentinelError, "INVALID_CASE"):
            advance_case({}, "CLASSIFY")
        started = open_case(FIXTURES["approve_exact_head"])
        with self.assertRaisesRegex(GovernanceSentinelError, "STAGE_OUT_OF_ORDER"):
            advance_case(started, "ASSIGN")
        with self.assertRaisesRegex(GovernanceSentinelError, "STAGE_OUT_OF_ORDER"):
            advance_case(started, "DETECT")
        with self.assertRaisesRegex(GovernanceSentinelError, "UNKNOWN_STAGE"):
            advance_case(started, "MERGE")


if __name__ == "__main__":
    unittest.main()
