"""Fixture tests for the public governance check. No network and no gh."""
from __future__ import annotations

import ast
import json
from pathlib import Path
import unittest

from tools.governance_sentinel import (
    MERGED_DURING_PAUSE,
    MERGED_WITHOUT_EXACT_HEAD_REVIEW,
    PAUSE_AT,
    SKIP_COUNTED_AS_PASS,
    SKIP_IS_NOT_THE_VERDICT,
    GovernanceSentinelError,
    classify_check_run,
    evaluate,
    parse_fixture,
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


if __name__ == "__main__":
    unittest.main()
