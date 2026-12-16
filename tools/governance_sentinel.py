"""Public governance check over merged-PR and check-run JSON.

This module is the public governance check, not a private Sentinel replacement. It is not a monitoring product, dashboard, or private control
plane. It does not page, merge, auto-revert, revert #777 or #778, or lift
Isaac's pause. It only reports stable codes from caller-supplied JSON.
PAPER / 0u. No network. No credentials.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import re

SCHEMA = "sportsedge-public-governance-check-v1"
REPORT_SCHEMA = "sportsedge-public-governance-check-report-v1"

MERGED_WITHOUT_EXACT_HEAD_REVIEW = "MERGED_WITHOUT_EXACT_HEAD_REVIEW"
MERGED_DURING_PAUSE = "MERGED_DURING_PAUSE"
SKIP_COUNTED_AS_PASS = "SKIP_COUNTED_AS_PASS"
SKIP_IS_NOT_THE_VERDICT = "SKIP_IS_NOT_THE_VERDICT"

# Isaac's pause: 11:24 PM CT on Dec 15, 2026. Inclusive. Checker only reports.
PAUSE_AT = "2026-12-16T05:24:00Z"

# pull_request_target job is the verdict. The pull_request event of the same
# job is skipped by design and is the twin, not a pass and not a failure.
VERDICT_CHECK_NAME = "trusted-high-risk-manifest"
VERDICT_EVENT = "pull_request_target"
TWIN_EVENT = "pull_request"
FORMAL_APPROVE_STATE = "APPROVED"

_TS = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?Z$"
)
_TWIN_CONCLUSIONS = frozenset({"skipped", "success"})


class GovernanceSentinelError(ValueError):
    """Malformed public governance-check input. Not a merge action."""


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise GovernanceSentinelError("DUPLICATE_JSON_KEY")
        result[key] = value
    return result


def _reject_constant(raw):
    raise GovernanceSentinelError("NONFINITE_JSON")


def parse_fixture(raw: bytes | str) -> dict:
    """Parse one JSON object. Duplicate keys and NaN are refused."""
    if isinstance(raw, str):
        raw = raw.encode("utf-8")
    if type(raw) is not bytes or not raw.strip():
        raise GovernanceSentinelError("JSON_EMPTY")
    try:
        data = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique,
            parse_constant=_reject_constant,
        )
    except GovernanceSentinelError:
        raise
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise GovernanceSentinelError("MALFORMED_JSON") from exc
    if not isinstance(data, dict):
        raise GovernanceSentinelError("FIXTURE_NOT_OBJECT")
    return data


def parse_utc_z(value: str) -> datetime:
    """Parse a UTC timestamp that ends in Z. No local time, no offsets."""
    if not isinstance(value, str):
        raise GovernanceSentinelError("INVALID_TIMESTAMP")
    match = _TS.fullmatch(value)
    if not match:
        raise GovernanceSentinelError("INVALID_TIMESTAMP")
    year, month, day, hour, minute, second, frac = match.groups()
    micro = int((frac + "000000")[:6]) if frac else 0
    try:
        return datetime(
            int(year), int(month), int(day),
            int(hour), int(minute), int(second), micro,
            tzinfo=timezone.utc,
        )
    except ValueError as exc:
        raise GovernanceSentinelError("INVALID_TIMESTAMP") from exc


def _pause_at() -> datetime:
    return parse_utc_z(PAUSE_AT)


def _head_sha(pull_request: dict) -> str:
    head_sha = pull_request.get("head_sha")
    if isinstance(head_sha, str) and head_sha:
        return head_sha
    head = pull_request.get("head")
    if isinstance(head, dict) and isinstance(head.get("sha"), str) and head["sha"]:
        return head["sha"]
    raise GovernanceSentinelError("MISSING_HEAD_SHA")


def _is_merged(pull_request: dict) -> bool:
    if pull_request.get("merged") is True:
        return True
    if pull_request.get("merged") is False:
        return False
    return pull_request.get("state") == "MERGED"


def _reviews(pull_request: dict) -> list:
    reviews = pull_request.get("reviews", [])
    if reviews is None:
        return []
    if not isinstance(reviews, list):
        raise GovernanceSentinelError("INVALID_REVIEWS")
    return reviews


def has_exact_head_approve(pull_request: dict) -> bool:
    """True only for a formal APPROVED review on the merged head SHA.

    A review on an older SHA does not count. COMMENTED, CHANGES_REQUESTED,
    DISMISSED, and PENDING do not count. The merge commit SHA is not the head.
    """
    head = _head_sha(pull_request)
    for review in _reviews(pull_request):
        if not isinstance(review, dict):
            raise GovernanceSentinelError("INVALID_REVIEW")
        if (review.get("state") == FORMAL_APPROVE_STATE
                and review.get("commit_id") == head):
            return True
    return False


def merged_pr_violations(pull_request: dict) -> list[str]:
    """Violation codes for one pull request. Unmerged records contribute none.

    Does not revert. MERGED_DURING_PAUSE is a report, not an instruction.
    """
    if not isinstance(pull_request, dict):
        raise GovernanceSentinelError("INVALID_PULL_REQUEST")
    if not _is_merged(pull_request):
        return []
    violations = []
    if not has_exact_head_approve(pull_request):
        violations.append(MERGED_WITHOUT_EXACT_HEAD_REVIEW)
    merged_at = pull_request.get("merged_at")
    if not isinstance(merged_at, str):
        raise GovernanceSentinelError("MISSING_MERGED_AT")
    if parse_utc_z(merged_at) >= _pause_at():
        violations.append(MERGED_DURING_PAUSE)
    return sorted(violations)


def _event_name(check_run: dict) -> str | None:
    for key in ("event_name", "event"):
        value = check_run.get(key)
        if isinstance(value, str):
            return value
    suite = check_run.get("check_suite")
    if isinstance(suite, dict) and isinstance(suite.get("event"), str):
        return suite["event"]
    return None


def is_pull_request_twin(check_run: dict) -> bool:
    """The pull_request event of trusted-high-risk-manifest. Skipped by design."""
    if not isinstance(check_run, dict):
        return False
    return (check_run.get("name") == VERDICT_CHECK_NAME
            and _event_name(check_run) == TWIN_EVENT)


def is_verdict_job(check_run: dict) -> bool:
    """The pull_request_target trusted-high-risk job. That job is the verdict."""
    if not isinstance(check_run, dict):
        return False
    return (check_run.get("name") == VERDICT_CHECK_NAME
            and _event_name(check_run) == VERDICT_EVENT)


def _conclusion(check_run: dict) -> str:
    conclusion = check_run.get("conclusion")
    if conclusion is None:
        return ""
    if not isinstance(conclusion, str):
        raise GovernanceSentinelError("INVALID_CONCLUSION")
    return conclusion.strip().lower()


def _claimed(flag) -> bool:
    return flag is True


def classify_check_run(check_run: dict, *, claimed_as_verdict: bool) -> dict:
    """Classify one check run.

    A skipped pull_request twin is by design. It is not a pass and not a
    failure. SKIP_COUNTED_AS_PASS is reported only when the caller marks that
    twin, with conclusion skipped or success, as the verdict.
    SKIP_IS_NOT_THE_VERDICT is reported when the caller passes the twin skip
    in as the claimed verdict.
    """
    if not isinstance(check_run, dict):
        raise GovernanceSentinelError("INVALID_CHECK_RUN")
    claimed = _claimed(claimed_as_verdict)
    twin = is_pull_request_twin(check_run)
    conclusion = _conclusion(check_run)
    violations = []
    result_codes = []
    if twin and claimed and conclusion in _TWIN_CONCLUSIONS:
        violations.append(SKIP_COUNTED_AS_PASS)
        result_codes.append(SKIP_COUNTED_AS_PASS)
    if twin and claimed and conclusion == "skipped":
        result_codes.append(SKIP_IS_NOT_THE_VERDICT)
    return {
        "violations": violations,
        "result_codes": sorted(set(result_codes)),
        "counts_as_pass": False,
        "counts_as_failure": False,
        "is_pull_request_twin": twin,
        "is_verdict_job": is_verdict_job(check_run),
        "auto_revert": False,
        "pause_lifted": False,
    }


def _blank_report() -> dict:
    return {
        "schema": REPORT_SCHEMA,
        "violations": [],
        "result_codes": [],
        "counts_as_pass": False,
        "counts_as_failure": False,
        "auto_revert": False,
        "pause_lifted": False,
        "is_pull_request_twin": False,
        "is_verdict_job": False,
    }


def evaluate(fixture: dict | str | bytes) -> dict:
    """Evaluate one JSON fixture. Report only; never revert or lift the pause.

    ``claimed_as_verdict`` true means the caller is passing ``check_run`` in
    as the verdict. A skipped twin then yields SKIP_COUNTED_AS_PASS and
    SKIP_IS_NOT_THE_VERDICT, and still counts as neither pass nor failure.
    """
    if isinstance(fixture, (str, bytes)):
        fixture = parse_fixture(fixture)
    if not isinstance(fixture, dict):
        raise GovernanceSentinelError("FIXTURE_NOT_OBJECT")
    schema = fixture.get("schema")
    if schema is not None and schema != SCHEMA:
        raise GovernanceSentinelError("UNKNOWN_SCHEMA")
    report = _blank_report()
    violations = []
    result_codes = []
    pull_request = fixture.get("pull_request")
    if pull_request is not None:
        found = merged_pr_violations(pull_request)
        violations.extend(found)
        result_codes.extend(found)
    check_run = fixture.get("check_run")
    if check_run is not None:
        claimed = fixture.get("claimed_as_verdict")
        if "claimed_as_verdict" not in fixture and isinstance(check_run, dict):
            claimed = check_run.get("claimed_as_verdict")
        classified = classify_check_run(check_run, claimed_as_verdict=claimed)
        violations.extend(classified["violations"])
        result_codes.extend(classified["result_codes"])
        report["is_pull_request_twin"] = classified["is_pull_request_twin"]
        report["is_verdict_job"] = classified["is_verdict_job"]
        report["counts_as_pass"] = classified["counts_as_pass"]
        report["counts_as_failure"] = classified["counts_as_failure"]
    report["violations"] = sorted(set(violations))
    report["result_codes"] = sorted(set(result_codes))
    report["auto_revert"] = False
    report["pause_lifted"] = False
    return report
