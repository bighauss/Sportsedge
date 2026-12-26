"""Public governance check over merged-PR and GitHub check-run JSON.

This module is the public governance check, not a private Sentinel replacement. It reads caller-supplied GitHub check-run JSON. It does not call the network. It is not a monitoring product, dashboard, or private control
plane. It does not page, merge, auto-revert, revert #777 or #778, or lift
Isaac's pause. It only reports stable codes from caller-supplied JSON.
report_incident connects that detection, a verification of those codes, and
one incident report. repair_action is a required human action string, not a
git mutation. A case then moves DETECT, CLASSIFY, ASSIGN, REPAIR, TEST,
INDEPENDENTLY VERIFY, CLOSE. REPAIR is refused while the merge pause is on.
CLOSE is refused until an independent verifier has agreed. No code path
pushes, merges, reverts, or opens a network connection.
PAPER / 0u. No network. No credentials.
"""
from __future__ import annotations

from datetime import datetime, timezone
import copy
import json
import re

SCHEMA = "sportsedge-public-governance-check-v1"
REPORT_SCHEMA = "sportsedge-public-governance-check-report-v1"
INCIDENT_SCHEMA = "sportsedge-governance-incident-v1"
CASE_SCHEMA = "sportsedge-governance-lifecycle-v1"

REPAIR_NONE = "NONE"
HUMAN_REVIEW_EXACT_HEAD = "HUMAN_REVIEW_EXACT_HEAD"
HUMAN_RERUN_REQUIRED_CHECK = "HUMAN_RERUN_REQUIRED_CHECK"
HUMAN_DO_NOT_MERGE = "HUMAN_DO_NOT_MERGE"
REPAIR_REFUSED_MERGE_PAUSE = "REPAIR_REFUSED_MERGE_PAUSE"
CLOSE_REFUSED_UNVERIFIED = "CLOSE_REFUSED_UNVERIFIED"
# Owner pause. A caller argument cannot turn this off.
MERGE_PAUSE_ON = True

STAGE_DETECT = "DETECT"
STAGE_CLASSIFY = "CLASSIFY"
STAGE_ASSIGN = "ASSIGN"
STAGE_REPAIR = "REPAIR"
STAGE_TEST = "TEST"
STAGE_INDEPENDENTLY_VERIFY = "INDEPENDENTLY VERIFY"
STAGE_CLOSE = "CLOSE"
LIFECYCLE = (
    STAGE_DETECT,
    STAGE_CLASSIFY,
    STAGE_ASSIGN,
    STAGE_REPAIR,
    STAGE_TEST,
    STAGE_INDEPENDENTLY_VERIFY,
    STAGE_CLOSE,
)
_ALLOWED_REPAIR_ACTIONS = frozenset({
    REPAIR_NONE,
    HUMAN_REVIEW_EXACT_HEAD,
    HUMAN_RERUN_REQUIRED_CHECK,
    HUMAN_DO_NOT_MERGE,
})

MERGED_WITHOUT_EXACT_HEAD_REVIEW = "MERGED_WITHOUT_EXACT_HEAD_REVIEW"
MERGED_DURING_PAUSE = "MERGED_DURING_PAUSE"
SKIP_COUNTED_AS_PASS = "SKIP_COUNTED_AS_PASS"
SKIP_IS_NOT_THE_VERDICT = "SKIP_IS_NOT_THE_VERDICT"
APPROVAL_SUPERSEDED_BY_LATER_REJECTION = "APPROVAL_SUPERSEDED_BY_LATER_REJECTION"
REQUIRED_CHECK_FAILED = "REQUIRED_CHECK_FAILED"
REQUIRED_CHECK_SKIPPED = "REQUIRED_CHECK_SKIPPED"
REQUIRED_CHECK_PENDING = "REQUIRED_CHECK_PENDING"

# Isaac's pause: 11:24 PM CT on Dec 15, 2026. Inclusive. Checker only reports.
PAUSE_AT = "2026-12-16T05:24:00Z"

# pull_request_target job is the verdict. The pull_request event of the same
# job is skipped by design and is the twin, not a pass and not a failure.
VERDICT_CHECK_NAME = "trusted-high-risk-manifest"
VERDICT_EVENT = "pull_request_target"
TWIN_EVENT = "pull_request"
FORMAL_APPROVE_STATE = "APPROVED"
_DECISIVE_REVIEW_STATES = frozenset({"APPROVED", "CHANGES_REQUESTED", "DISMISSED"})
_REJECTION_STATES = frozenset({"CHANGES_REQUESTED", "DISMISSED"})
_FAILURE_CONCLUSIONS = frozenset({
    "failure", "timed_out", "cancelled", "startup_failure", "action_required", "stale",
})
_PENDING_STATUSES = frozenset({
    "queued", "in_progress", "pending", "waiting", "requested",
})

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


def _decisive_head_reviews(pull_request: dict) -> list:
    """Decisive reviews on the exact head, oldest submitted_at first.

    APPROVED, CHANGES_REQUESTED, and DISMISSED decide the standing state.
    COMMENTED does not. A missing submitted_at sorts first and keeps list
    order, so fixtures that have no timestamps still use the last decisive
    review. A later rejection on the same head replaces an earlier approval.
    """
    head = _head_sha(pull_request)
    chosen = []
    for index, review in enumerate(_reviews(pull_request)):
        if not isinstance(review, dict):
            raise GovernanceSentinelError("INVALID_REVIEW")
        if review.get("commit_id") != head:
            continue
        if review.get("state") not in _DECISIVE_REVIEW_STATES:
            continue
        submitted = review.get("submitted_at", "")
        if submitted is None:
            submitted = ""
        if not isinstance(submitted, str):
            raise GovernanceSentinelError("INVALID_REVIEW")
        chosen.append((submitted, index, review))
    chosen.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in chosen]


def has_exact_head_approve(pull_request: dict) -> bool:
    """True only when the latest decisive review on the head is APPROVED.

    A review on an older SHA does not count. COMMENTED and PENDING do not
    change the standing state. CHANGES_REQUESTED and DISMISSED do. An earlier
    APPROVED does not survive a later rejection on the same commit. The merge
    commit SHA is not the head.
    """
    ordered = _decisive_head_reviews(pull_request)
    return bool(ordered) and ordered[-1].get("state") == FORMAL_APPROVE_STATE


def approval_superseded(pull_request: dict) -> bool:
    """True when an earlier APPROVED on this head is followed by a rejection.

    A lone CHANGES_REQUESTED is not this code. A later APPROVED is not this
    code. The rejection has to be the standing state.
    """
    ordered = _decisive_head_reviews(pull_request)
    if not ordered or ordered[-1].get("state") not in _REJECTION_STATES:
        return False
    return any(review.get("state") == FORMAL_APPROVE_STATE for review in ordered[:-1])


def merged_pr_violations(pull_request: dict) -> list[str]:
    """Violation codes for one pull request. Unmerged records contribute none.

    Does not revert. MERGED_DURING_PAUSE is a report, not an instruction.
    """
    if not isinstance(pull_request, dict):
        raise GovernanceSentinelError("INVALID_PULL_REQUEST")
    if not _is_merged(pull_request):
        return []
    violations = []
    if approval_superseded(pull_request):
        violations.append(APPROVAL_SUPERSEDED_BY_LATER_REJECTION)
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


def _check_run_list(fixture: dict):
    """GitHub check_runs list, or the github_checks wrapper. No network."""
    if "check_runs" in fixture and fixture["check_runs"] is not None:
        runs = fixture["check_runs"]
    elif isinstance(fixture.get("github_checks"), dict) and (
            fixture["github_checks"].get("check_runs") is not None):
        runs = fixture["github_checks"]["check_runs"]
    elif fixture.get("required_checks") is not None and isinstance(fixture.get("check_run"), dict):
        runs = [fixture["check_run"]]
    else:
        return None
    if not isinstance(runs, list):
        raise GovernanceSentinelError("INVALID_CHECK_RUNS")
    return runs


def _required_names(fixture: dict) -> list:
    names = fixture.get("required_checks")
    if names is None and isinstance(fixture.get("github_checks"), dict):
        names = fixture["github_checks"].get("required_checks")
    if names is None:
        return []
    if not isinstance(names, list) or any(type(name) is not str or not name for name in names):
        raise GovernanceSentinelError("INVALID_REQUIRED_CHECKS")
    return names


def _latest_run(runs: list) -> dict:
    ranked = []
    for index, run in enumerate(runs):
        if not isinstance(run, dict):
            raise GovernanceSentinelError("INVALID_CHECK_RUN")
        stamp = run.get("completed_at") or run.get("started_at") or ""
        if stamp is None:
            stamp = ""
        if not isinstance(stamp, str):
            raise GovernanceSentinelError("INVALID_CHECK_RUN")
        ranked.append((stamp, index, run))
    ranked.sort(key=lambda item: (item[0], item[1]))
    return ranked[-1][2]


def _required_finding(run: dict):
    status = run.get("status")
    if status is not None and not isinstance(status, str):
        raise GovernanceSentinelError("INVALID_CHECK_RUN")
    status_norm = status.strip().lower() if isinstance(status, str) else ""
    conclusion = _conclusion(run)
    if conclusion in _FAILURE_CONCLUSIONS:
        return REQUIRED_CHECK_FAILED
    if conclusion == "skipped":
        return REQUIRED_CHECK_SKIPPED
    if conclusion == "" or status_norm in _PENDING_STATUSES or (
            status_norm not in {"", "completed"}):
        return REQUIRED_CHECK_PENDING
    return None


def required_check_codes(fixture: dict) -> list:
    """Codes for required GitHub check runs. The designed twin is not one.

    A skipped pull_request event of trusted-high-risk-manifest is ignored.
    failure, timed_out, cancelled, startup_failure, action_required, and
    stale are REQUIRED_CHECK_FAILED. A skipped required check that is not
    that twin is REQUIRED_CHECK_SKIPPED. An unfinished run is
    REQUIRED_CHECK_PENDING.
    """
    names = _required_names(fixture)
    runs = _check_run_list(fixture)
    if not names or runs is None:
        return []
    for run in runs:
        if not isinstance(run, dict):
            raise GovernanceSentinelError("INVALID_CHECK_RUN")
    codes = []
    for name in names:
        matched = [run for run in runs if run.get("name") == name and not is_pull_request_twin(run)]
        if not matched:
            twins = [run for run in runs if run.get("name") == name and is_pull_request_twin(run)]
            if twins and name == VERDICT_CHECK_NAME:
                continue
            codes.append(REQUIRED_CHECK_PENDING)
            continue
        finding = _required_finding(_latest_run(matched))
        if finding:
            codes.append(finding)
    return codes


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

    ``check_runs`` or ``github_checks.check_runs`` is GitHub check-run JSON.
    Required names come from ``required_checks``. A failed required check sets
    counts_as_failure. A successful verdict does not set counts_as_pass.
    This function does not call the network.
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
    required = required_check_codes(fixture)
    violations.extend(required)
    result_codes.extend(required)
    if REQUIRED_CHECK_FAILED in required:
        report["counts_as_failure"] = True
    report["counts_as_pass"] = False
    report["violations"] = sorted(set(violations))
    report["result_codes"] = sorted(set(result_codes))
    report["auto_revert"] = False
    report["pause_lifted"] = False
    return report


_EXACT_HEAD_REPAIR_CODES = frozenset({
    SKIP_COUNTED_AS_PASS,
    MERGED_WITHOUT_EXACT_HEAD_REVIEW,
    APPROVAL_SUPERSEDED_BY_LATER_REJECTION,
})
_RERUN_REPAIR_CODES = frozenset({
    REQUIRED_CHECK_FAILED,
    REQUIRED_CHECK_PENDING,
    REQUIRED_CHECK_SKIPPED,
})
_FIXTURE_KEYS = frozenset({
    "schema", "pull_request", "check_run", "claimed_as_verdict",
    "github_checks", "required_checks", "check_runs",
})


def _repair_action(codes: list[str]) -> str:
    """Map classifier codes to one human action. Not a git mutation.

    MERGED_DURING_PAUSE is HUMAN_DO_NOT_MERGE even when other codes are
    present. SKIP_COUNTED_AS_PASS, a missing exact-head approval, and a
    superseded approval are HUMAN_REVIEW_EXACT_HEAD. REQUIRED_CHECK_FAILED,
    REQUIRED_CHECK_PENDING, and a skipped required check that is not the
    designed twin are HUMAN_RERUN_REQUIRED_CHECK. No violation codes is NONE.
    """
    found = set(codes)
    if not found:
        return REPAIR_NONE
    if MERGED_DURING_PAUSE in found:
        return HUMAN_DO_NOT_MERGE
    if found & _EXACT_HEAD_REPAIR_CODES:
        return HUMAN_REVIEW_EXACT_HEAD
    if found & _RERUN_REPAIR_CODES:
        return HUMAN_RERUN_REQUIRED_CHECK
    return HUMAN_DO_NOT_MERGE


def _run_names(runs: list) -> list[str]:
    names = []
    seen = set()
    for run in runs:
        if not isinstance(run, dict):
            raise GovernanceSentinelError("INVALID_CHECK_RUN")
        name = run.get("name")
        if isinstance(name, str) and name and name not in seen:
            seen.add(name)
            names.append(name)
    return names


def _fixture_from_runs(runs: list) -> dict:
    if not isinstance(runs, list):
        raise GovernanceSentinelError("INVALID_CHECK_RUNS")
    copied = []
    for run in runs:
        if not isinstance(run, dict):
            raise GovernanceSentinelError("INVALID_CHECK_RUN")
        copied.append(dict(run))
    return {"check_runs": copied, "required_checks": _run_names(copied)}


def _with_supplied_required_names(fixture: dict) -> dict:
    """Pass supplied run names into the existing required-check classifier.

    An explicit required_checks list is unchanged. github_checks keeps its
    own list when it has one. Otherwise a check_runs array is that list.
    This does not invent a new code.
    """
    if "required_checks" in fixture:
        return fixture
    wrapped = fixture.get("github_checks")
    if isinstance(wrapped, dict) and "required_checks" in wrapped:
        return fixture
    if isinstance(wrapped, dict) and "check_runs" not in fixture:
        runs = wrapped.get("check_runs")
        if isinstance(runs, list):
            copied = dict(wrapped)
            copied["required_checks"] = _run_names(runs)
            replaced = dict(fixture)
            replaced["github_checks"] = copied
            return replaced
    runs = fixture.get("check_runs")
    if isinstance(runs, list):
        replaced = dict(fixture)
        replaced["required_checks"] = _run_names(runs)
        return replaced
    return fixture


def _base_fixture(check_runs) -> dict:
    if isinstance(check_runs, (str, bytes)):
        payload = parse_fixture(check_runs)
    elif isinstance(check_runs, list):
        return _fixture_from_runs(check_runs)
    elif check_runs is None:
        return {}
    elif isinstance(check_runs, dict):
        payload = dict(check_runs)
    else:
        raise GovernanceSentinelError("INVALID_CHECK_RUNS")
    if not payload:
        return {}
    if _FIXTURE_KEYS.intersection(payload):
        return payload
    if "name" in payload:
        return _fixture_from_runs([payload])
    raise GovernanceSentinelError("INVALID_CHECK_RUNS")


def _incident_fixture(check_runs, pull_request) -> dict:
    fixture = _base_fixture(check_runs)
    if pull_request is not None:
        if isinstance(pull_request, (str, bytes)):
            pull_request = parse_fixture(pull_request)
        if not isinstance(pull_request, dict):
            raise GovernanceSentinelError("INVALID_PULL_REQUEST")
        fixture = dict(fixture)
        fixture["pull_request"] = pull_request
    return _with_supplied_required_names(fixture)


def _detected_violation_codes(fixture: dict) -> list[str]:
    """Violation codes from the existing classifiers. Not a new detector."""
    if not isinstance(fixture, dict):
        raise GovernanceSentinelError("FIXTURE_NOT_OBJECT")
    schema = fixture.get("schema")
    if schema is not None and schema != SCHEMA:
        raise GovernanceSentinelError("UNKNOWN_SCHEMA")
    violations = []
    pull_request = fixture.get("pull_request")
    if pull_request is not None:
        violations.extend(merged_pr_violations(pull_request))
    check_run = fixture.get("check_run")
    if check_run is not None:
        claimed = fixture.get("claimed_as_verdict")
        if "claimed_as_verdict" not in fixture and isinstance(check_run, dict):
            claimed = check_run.get("claimed_as_verdict")
        classified = classify_check_run(check_run, claimed_as_verdict=claimed)
        violations.extend(classified["violations"])
    violations.extend(required_check_codes(fixture))
    return sorted(set(violations))


def report_incident(check_runs, pull_request=None) -> dict:
    """Detect, verify, and report one incident. Read-only.

    ``check_runs`` is caller-supplied GitHub check-run JSON: a list of check
    runs, one check run, an evaluate fixture, or JSON text of those. A list
    is the required set, except the designed pull_request twin, which the
    existing classifier already ignores. ``pull_request`` overrides a PR
    embedded in the fixture. Codes come only from the existing classifiers.
    ``verified`` is true only when those codes and evaluate agree that there
    is no violation. ``repair_action`` is the human action, never a push,
    merge, revert, or network call. A clean verdict is not counts_as_pass.
    """
    fixture = _incident_fixture(check_runs, pull_request)
    detected = _detected_violation_codes(fixture)
    confirmed = evaluate(fixture)
    confirmed_codes = list(confirmed["violations"])
    agreed = detected == confirmed_codes
    codes = detected if agreed else sorted(set(detected) | set(confirmed_codes))
    return {
        "schema": INCIDENT_SCHEMA,
        "detected_codes": codes,
        "verified": agreed and not codes,
        "repair_action": _repair_action(codes) if agreed else HUMAN_DO_NOT_MERGE,
        "counts_as_pass": False,
        "counts_as_failure": REQUIRED_CHECK_FAILED in codes,
        "auto_revert": False,
        "pause_lifted": False,
    }


def _has_governance_input(fixture: dict) -> bool:
    """True when the caller supplied a pull request or at least one check run."""
    if fixture.get("pull_request") is not None or fixture.get("check_run") is not None:
        return True
    runs = _check_run_list(fixture)
    return isinstance(runs, list) and len(runs) > 0


def _recompute_case(case: dict) -> tuple[list[str], list[str], bool]:
    """Run the existing detectors and evaluate again. No new classifier."""
    fixture = case.get("fixture")
    if not isinstance(fixture, dict):
        raise GovernanceSentinelError("INVALID_CASE")
    detected = _detected_violation_codes(fixture)
    classified = list(evaluate(fixture)["violations"])
    return detected, classified, detected == classified


def _assigned_action(detected: list[str], classified: list[str], agreed: bool) -> str:
    if not agreed or detected != classified:
        return HUMAN_DO_NOT_MERGE
    return _repair_action(detected)


def _lock_case(case: dict) -> None:
    """This machine does not merge, revert, lift the pause, or count a pass."""
    codes = set(case.get("detected_codes") or [])
    classified = case.get("classified_codes")
    if isinstance(classified, list):
        codes.update(classified)
    case["counts_as_failure"] = REQUIRED_CHECK_FAILED in codes
    case["counts_as_pass"] = False
    case["auto_revert"] = False
    case["pause_lifted"] = False
    case["merged"] = False
    case["official_counted"] = 0


def _copy_case(case: dict) -> dict:
    if not isinstance(case, dict) or case.get("schema") != CASE_SCHEMA:
        raise GovernanceSentinelError("INVALID_CASE")
    if case.get("stage") not in LIFECYCLE:
        raise GovernanceSentinelError("INVALID_CASE")
    if type(case.get("merge_pause")) is not bool:
        raise GovernanceSentinelError("INVALID_CASE")
    codes = case.get("detected_codes")
    if not isinstance(codes, list) or any(type(code) is not str for code in codes):
        raise GovernanceSentinelError("INVALID_CASE")
    if not isinstance(case.get("fixture"), dict):
        raise GovernanceSentinelError("INVALID_CASE")
    if case.get("official_counted") != 0:
        raise GovernanceSentinelError("INVALID_CASE")
    try:
        copied = copy.deepcopy(case)
    except (TypeError, ValueError) as exc:
        raise GovernanceSentinelError("INVALID_CASE") from exc
    return copied


def _nonempty_actor(value) -> str:
    if type(value) is not str or not value.strip() or value != value.strip():
        raise GovernanceSentinelError("INVALID_EVIDENCE")
    return value


def _requests_merge(case: dict, evidence) -> bool:
    if case.get("merged") is True:
        return True
    if not isinstance(evidence, dict):
        return False
    return evidence.get("merge") is True or evidence.get("auto_merge") is True


def _requests_revert(case: dict, evidence) -> bool:
    if case.get("auto_revert") is True:
        return True
    return isinstance(evidence, dict) and evidence.get("auto_revert") is True


def open_case(check_runs, pull_request=None, *, merge_pause=None) -> dict:
    """DETECT one case. The pause is MERGE_PAUSE_ON. A caller cannot lift it.

    ``check_runs`` and ``pull_request`` are the same caller-supplied JSON
    ``report_incident`` already accepts. An empty payload is refused. Codes
    come only from the existing detectors. Nothing is repaired, merged, or
    fetched over the network.
    """
    if type(MERGE_PAUSE_ON) is not bool:
        raise GovernanceSentinelError("INVALID_MERGE_PAUSE")
    if merge_pause is not None and merge_pause is not MERGE_PAUSE_ON:
        raise GovernanceSentinelError("PAUSE_NOT_CALLER_CONTROLLED")
    if check_runs is None and pull_request is None:
        raise GovernanceSentinelError("JSON_EMPTY")
    fixture = copy.deepcopy(_incident_fixture(check_runs, pull_request))
    if not _has_governance_input(fixture):
        raise GovernanceSentinelError("JSON_EMPTY")
    detected = _detected_violation_codes(fixture)
    return {
        "schema": CASE_SCHEMA,
        "stage": STAGE_DETECT,
        "fixture": fixture,
        "detected_codes": detected,
        "classified_codes": None,
        "codes_agree": None,
        "repair_action": None,
        "merge_pause": MERGE_PAUSE_ON,
        "actor": None,
        "verifier": None,
        "repaired": False,
        "test_passed": False,
        "test_command": None,
        "independently_verified": False,
        "closed": False,
        "counts_as_pass": False,
        "counts_as_failure": REQUIRED_CHECK_FAILED in detected,
        "auto_revert": False,
        "pause_lifted": False,
        "merged": False,
        "official_counted": 0,
    }


def _require_unchanged(case: dict, detected: list[str], classified: list[str]) -> None:
    if detected != list(case["detected_codes"]):
        raise GovernanceSentinelError("CASE_TAMPERED")
    if case.get("classified_codes") is not None:
        agreed = detected == classified
        if classified != list(case["classified_codes"]) or agreed != case.get("codes_agree"):
            raise GovernanceSentinelError("CASE_TAMPERED")


def _classify_case(case: dict, evidence) -> None:
    if case.get("stage") != STAGE_DETECT:
        raise GovernanceSentinelError("STAGE_OUT_OF_ORDER")
    if _requests_merge(case, evidence):
        raise GovernanceSentinelError("MERGE_REFUSED")
    if _requests_revert(case, evidence):
        raise GovernanceSentinelError("AUTO_REVERT_REFUSED")
    if evidence is not None:
        raise GovernanceSentinelError("INVALID_EVIDENCE")
    detected, classified, agreed = _recompute_case(case)
    if detected != list(case["detected_codes"]):
        raise GovernanceSentinelError("CASE_TAMPERED")
    case["classified_codes"] = classified
    case["codes_agree"] = agreed
    case["stage"] = STAGE_CLASSIFY


def _assign_case(case: dict, evidence) -> None:
    if case.get("stage") != STAGE_CLASSIFY:
        raise GovernanceSentinelError("STAGE_OUT_OF_ORDER")
    if _requests_merge(case, evidence):
        raise GovernanceSentinelError("MERGE_REFUSED")
    if _requests_revert(case, evidence):
        raise GovernanceSentinelError("AUTO_REVERT_REFUSED")
    if evidence is not None:
        raise GovernanceSentinelError("INVALID_EVIDENCE")
    if not isinstance(case.get("classified_codes"), list) or type(case.get("codes_agree")) is not bool:
        raise GovernanceSentinelError("CASE_TAMPERED")
    detected, classified, agreed = _recompute_case(case)
    _require_unchanged(case, detected, classified)
    case["repair_action"] = _assigned_action(detected, classified, agreed)
    case["stage"] = STAGE_ASSIGN


def _repair_case(case: dict, evidence) -> None:
    """Record the assigned human action. Refused while the merge pause is on.

    This does not push, merge, revert, or open a connection. A request to
    merge is refused even when the pause is off.
    """
    if case.get("stage") != STAGE_ASSIGN or not isinstance(case.get("repair_action"), str):
        raise GovernanceSentinelError("STAGE_OUT_OF_ORDER")
    if (MERGE_PAUSE_ON is not False or case.get("merge_pause") is not False
            or case.get("pause_lifted") is not False):
        raise GovernanceSentinelError(REPAIR_REFUSED_MERGE_PAUSE)
    if _requests_merge(case, evidence):
        raise GovernanceSentinelError("MERGE_REFUSED")
    if _requests_revert(case, evidence):
        raise GovernanceSentinelError("AUTO_REVERT_REFUSED")
    if not isinstance(evidence, dict):
        raise GovernanceSentinelError("INVALID_EVIDENCE")
    action = evidence.get("action")
    actor = _nonempty_actor(evidence.get("actor"))
    if type(action) is not str or action not in _ALLOWED_REPAIR_ACTIONS:
        raise GovernanceSentinelError("INVALID_EVIDENCE")
    detected, classified, agreed = _recompute_case(case)
    _require_unchanged(case, detected, classified)
    expected = _assigned_action(detected, classified, agreed)
    if action != expected or case.get("repair_action") != expected:
        raise GovernanceSentinelError("INVALID_EVIDENCE")
    case["actor"] = actor
    case["repaired"] = True
    case["stage"] = STAGE_REPAIR


def _test_case(case: dict, evidence) -> None:
    if case.get("stage") != STAGE_REPAIR or case.get("repaired") is not True:
        raise GovernanceSentinelError("STAGE_OUT_OF_ORDER")
    if _requests_merge(case, evidence):
        raise GovernanceSentinelError("MERGE_REFUSED")
    if _requests_revert(case, evidence):
        raise GovernanceSentinelError("AUTO_REVERT_REFUSED")
    if not isinstance(evidence, dict):
        raise GovernanceSentinelError("INVALID_EVIDENCE")
    passed = evidence.get("passed")
    command = evidence.get("command")
    if type(passed) is not bool or type(command) is not str or not command.strip():
        raise GovernanceSentinelError("INVALID_EVIDENCE")
    if command != command.strip():
        raise GovernanceSentinelError("INVALID_EVIDENCE")
    if passed is not True:
        raise GovernanceSentinelError("TEST_NOT_PASSED")
    detected, classified, agreed = _recompute_case(case)
    _require_unchanged(case, detected, classified)
    if not agreed:
        raise GovernanceSentinelError("NOT_VERIFIED")
    case["test_passed"] = True
    case["test_command"] = command
    case["stage"] = STAGE_TEST


def _verify_case(case: dict, evidence) -> None:
    """INDEPENDENTLY VERIFY. The verifier must differ from the repair actor."""
    if case.get("stage") != STAGE_TEST or case.get("test_passed") is not True:
        raise GovernanceSentinelError("STAGE_OUT_OF_ORDER")
    if _requests_merge(case, evidence):
        raise GovernanceSentinelError("MERGE_REFUSED")
    if _requests_revert(case, evidence):
        raise GovernanceSentinelError("AUTO_REVERT_REFUSED")
    if not isinstance(evidence, dict):
        raise GovernanceSentinelError("INVALID_EVIDENCE")
    verifier = _nonempty_actor(evidence.get("verifier"))
    if evidence.get("agrees") is not True:
        raise GovernanceSentinelError("NOT_VERIFIED")
    actor = case.get("actor")
    if type(actor) is not str or verifier.casefold() == actor.casefold():
        raise GovernanceSentinelError("NOT_INDEPENDENT")
    detected, classified, agreed = _recompute_case(case)
    _require_unchanged(case, detected, classified)
    if not agreed:
        raise GovernanceSentinelError("NOT_VERIFIED")
    case["verifier"] = verifier
    case["independently_verified"] = True
    case["stage"] = STAGE_INDEPENDENTLY_VERIFY


def _close_case(case: dict, evidence) -> None:
    """CLOSE only after independent verification. This does not merge."""
    if (case.get("stage") != STAGE_INDEPENDENTLY_VERIFY
            or case.get("independently_verified") is not True
            or case.get("test_passed") is not True
            or case.get("repaired") is not True
            or case.get("pause_lifted") is not False
            or case.get("merged") is not False
            or case.get("auto_revert") is not False):
        raise GovernanceSentinelError(CLOSE_REFUSED_UNVERIFIED)
    actor = case.get("actor")
    verifier = case.get("verifier")
    if (type(actor) is not str or type(verifier) is not str
            or not actor.strip() or actor.casefold() == verifier.casefold()):
        raise GovernanceSentinelError(CLOSE_REFUSED_UNVERIFIED)
    detected, classified, agreed = _recompute_case(case)
    if (not agreed or detected != list(case.get("detected_codes"))
            or classified != list(case.get("classified_codes") or [])):
        raise GovernanceSentinelError(CLOSE_REFUSED_UNVERIFIED)
    if not isinstance(evidence, dict) or evidence.get("confirm") is not True:
        raise GovernanceSentinelError("INVALID_EVIDENCE")
    if evidence.get("merge") is True or evidence.get("auto_merge") is True:
        raise GovernanceSentinelError("MERGE_REFUSED")
    if evidence.get("pause_lifted") is True:
        raise GovernanceSentinelError(REPAIR_REFUSED_MERGE_PAUSE)
    if evidence.get("auto_revert") is True:
        raise GovernanceSentinelError("AUTO_REVERT_REFUSED")
    case["closed"] = True
    case["stage"] = STAGE_CLOSE


def advance_case(case: dict, stage: str, evidence=None) -> dict:
    """Move one step. Skipping a stage, a paused repair, or an unverified close fails.

    The returned case is a copy. ``case`` is not mutated. ``merged`` stays
    false. ``pause_lifted`` stays false. ``counts_as_pass`` stays false.
    """
    if type(stage) is not str or stage not in LIFECYCLE or stage == STAGE_DETECT:
        raise GovernanceSentinelError(
            "UNKNOWN_STAGE" if type(stage) is not str or stage not in LIFECYCLE
            else "STAGE_OUT_OF_ORDER"
        )
    nxt = _copy_case(case)
    if nxt.get("closed") is True or nxt.get("stage") == STAGE_CLOSE:
        raise GovernanceSentinelError("CASE_CLOSED")
    if stage == STAGE_CLASSIFY:
        _classify_case(nxt, evidence)
    elif stage == STAGE_ASSIGN:
        _assign_case(nxt, evidence)
    elif stage == STAGE_REPAIR:
        _repair_case(nxt, evidence)
    elif stage == STAGE_TEST:
        _test_case(nxt, evidence)
    elif stage == STAGE_INDEPENDENTLY_VERIFY:
        _verify_case(nxt, evidence)
    elif stage == STAGE_CLOSE:
        _close_case(nxt, evidence)
    else:
        raise GovernanceSentinelError("UNKNOWN_STAGE")
    _lock_case(nxt)
    return nxt
