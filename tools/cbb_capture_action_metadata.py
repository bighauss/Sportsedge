"""Strictly normalize GitHub Actions records already fetched by the owner adapter.

These maps are not evidence on their own. The adapter must obtain the exact
attempt and attempt-scoped jobs, and the complete exact-name artifact results,
from GitHub over its authorized connection, not from operator JSON or job logs.
No API requests, downloads, secrets, CLI or production wiring in this module.
"""

import re
from datetime import datetime

from tools.cbb_capture_artifact import CapturePin, TrustedObservation, _positive_int

_WORKFLOW = ".github/workflows/cbb-private-source.yml"
_UPLOAD = "Upload ciphertext only"


def _require(check):
    if not check:
        raise ValueError("CBB_ACTION_METADATA")


def _id(value, expected):
    return _positive_int(value) and value == expected


def _succeeded(record):
    return record["status"] == "completed" and record["conclusion"] == "success"


def _clock(value):
    _require(isinstance(value, str) and re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
        r"(?:\.[0-9]{1,6})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])", value
    ) and not value.endswith("-00:00"))
    return datetime.fromisoformat(value)


def _one(response, key):
    values = response[key]
    _require(_id(response["total_count"], 1) and isinstance(values, list) and len(values) == 1)
    return values[0]


def normalize_capture_observation(pin: CapturePin, run: dict, jobs: dict, artifacts: dict) -> TrustedObservation:
    """Check manifest/metadata lineage and conservatively bind artifact to upload time."""
    try:
        _require(all(_positive_int(n) for n in (pin.repository_id, pin.owner_id, pin.workflow_id,
                                               pin.run_id, pin.attempt, pin.artifact_id)))
        _require(isinstance(pin.head_sha, str) and re.fullmatch(r"[0-9a-f]{40}", pin.head_sha))
        _require(
            _id(run["id"], pin.run_id) and _id(run["run_attempt"], pin.attempt)
            and run["path"] in (_WORKFLOW, _WORKFLOW + "@main") and _id(run["workflow_id"], pin.workflow_id)
            and run["head_sha"] == pin.head_sha and run["head_branch"] == "main"
            and run["event"] == "workflow_dispatch" and _succeeded(run)
            and _id(run["repository"]["id"], pin.repository_id)
            and _id(run["head_repository"]["id"], pin.repository_id)
            and _id(run["repository"]["owner"]["id"], pin.owner_id)
            and _id(run["actor"]["id"], pin.owner_id)
            and _id(run["triggering_actor"]["id"], pin.owner_id)
        )
        job = _one(jobs, "jobs")
        _require(
            _positive_int(job["id"]) and _id(job["run_id"], pin.run_id)
            and ("run_attempt" not in job or _id(job["run_attempt"], pin.attempt))
            and job["head_sha"] == pin.head_sha and job["name"] == "capture" and _succeeded(job)
            and isinstance(job["steps"], list)
        )
        steps = [step for step in job["steps"] if step["name"] == _UPLOAD]
        _require(len(steps) == 1 and _succeeded(steps[0]))
        artifact = _one(artifacts, "artifacts")
        link = artifact["workflow_run"]
        _require(
            _id(artifact["id"], pin.artifact_id)
            and artifact["name"] == f"cbb-source-sealed-{pin.run_id}-{pin.attempt}"
            and artifact["expired"] is False and _positive_int(artifact["size_in_bytes"])
            and isinstance(artifact["digest"], str)
            and re.fullmatch(r"sha256:[0-9a-f]{64}", artifact["digest"])
            and _id(link["id"], pin.run_id) and _id(link["repository_id"], pin.repository_id)
            and _id(link["head_repository_id"], pin.repository_id)
            and link["head_branch"] == "main" and link["head_sha"] == pin.head_sha
        )
        # GitHub artifact metadata does not independently identify the attempt/job.
        # The reviewed sole uploader, attempt-specific name and upload window all matter.
        _require(
            _clock(job["started_at"]) <= _clock(steps[0]["started_at"])
            <= _clock(artifact["created_at"]) <= _clock(steps[0]["completed_at"])
            <= _clock(job["completed_at"])
        )
        return TrustedObservation(
            repository_id=run["repository"]["id"], head_repository_id=run["head_repository"]["id"],
            owner_id=run["repository"]["owner"]["id"], actor_id=run["actor"]["id"],
            triggering_actor_id=run["triggering_actor"]["id"], workflow_id=run["workflow_id"],
            run_id=run["id"], attempt=run["run_attempt"], head_sha=run["head_sha"],
            head_branch=run["head_branch"], event=run["event"], run_succeeded=True,
            capture_upload_succeeded=True, artifact_id=artifact["id"], artifact_name=artifact["name"],
            artifact_expired=False, archive_size=artifact["size_in_bytes"], archive_digest=artifact["digest"],
        )
    except (KeyError, TypeError, ValueError, OverflowError, IndexError):
        raise ValueError("CBB_ACTION_METADATA") from None
