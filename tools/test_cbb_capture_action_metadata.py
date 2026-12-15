import copy

import pytest

from tools.cbb_capture_artifact import CapturePin
from tools.cbb_capture_action_metadata import normalize_capture_observation


def data():
    sha = "a" * 40
    pin = CapturePin(123, 456, 789, 10, 2, 11, sha)
    run = dict(id=10, run_attempt=2, path=".github/workflows/cbb-private-source.yml",
               workflow_id=789, head_sha=sha, head_branch="main", event="workflow_dispatch",
               status="completed", conclusion="success", repository={"id": 123, "owner": {"id": 456}},
               head_repository={"id": 123}, actor={"id": 456}, triggering_actor={"id": 456})
    ok = dict(status="completed", conclusion="success")
    jobs = dict(total_count=1, jobs=[dict(id=55, run_id=10, head_sha=sha, name="capture", **ok,
                started_at="2026-12-15T01:00:00Z", completed_at="2026-12-15T01:02:00Z",
                steps=[dict(name="Upload ciphertext only", **ok,
                            started_at="2026-12-14T19:01:00-06:00", completed_at="2026-12-15T01:01:30Z")])])
    artifacts = dict(total_count=1, artifacts=[dict(id=11, name="cbb-source-sealed-10-2",
                  expired=False, created_at="2026-12-15T01:01:15Z", size_in_bytes=42,
                  digest="sha256:" + "1" * 64, workflow_run=dict(id=10, repository_id=123,
                  head_repository_id=123, head_branch="main", head_sha=sha))])
    return pin, run, jobs, artifacts


def test_normalizes_exact_successful_job_and_archive():
    observed = normalize_capture_observation(*data())
    assert (observed.workflow_id, observed.run_id, observed.attempt, observed.artifact_id) == (789, 10, 2, 11)
    assert observed.archive_size == 42
    assert observed.archive_digest == "sha256:" + "1" * 64


@pytest.mark.parametrize(("i", "keys", "value"), [
    (1, ("path",), "other.yml"), (1, ("run_attempt",), 1),
    (1, ("triggering_actor", "id"), 9), (1, ("conclusion",), "cancelled"),
    (1, ("head_repository", "id"), 999), (1, ("repository", "id"), True),
    (2, ("total_count",), 2), (2, ("jobs", 0, "conclusion"), "failure"),
    (2, ("jobs", 0, "head_sha"), "b" * 40),
    (2, ("jobs", 0, "steps", 0, "conclusion"), "failure"),
    (2, ("jobs", 0, "steps", 0, "started_at"), "2026-12-15T01:01:00"),
    (2, ("jobs", 0, "steps", 0, "started_at"), "2026-12-15T01:01:00-00:00"),
    (2, ("jobs", 0, "steps", 0, "started_at"), "2026-12-15T00:59:00Z"),
    (3, ("total_count",), 2), (3, ("artifacts", 0, "id"), 12),
    (3, ("artifacts", 0, "name"), "cbb-source-sealed-10-1"),
    (3, ("artifacts", 0, "expired"), True),
    (3, ("artifacts", 0, "created_at"), "2026-12-15T01:00:50Z"),
    (3, ("artifacts", 0, "created_at"), "2026-12-15T01:01:31Z"),
    (3, ("artifacts", 0, "workflow_run", "repository_id"), 9),
    (3, ("artifacts", 0, "workflow_run", "head_sha"), "b" * 40),
    (3, ("artifacts", 0, "size_in_bytes"), 0),
    (3, ("artifacts", 0, "digest"), None),
])
def test_fails_closed_on_wrong_provenance(i, keys, value):
    args = data()
    obj = args[i]
    for key in keys[:-1]:
        obj = obj[key]
    obj[keys[-1]] = value
    with pytest.raises(ValueError, match="^CBB_ACTION_METADATA$"):
        normalize_capture_observation(*args)


def test_duplicate_upload_step_refused():
    pin, run, jobs, artifacts = data()
    steps = jobs["jobs"][0]["steps"]
    steps.append(copy.deepcopy(steps[0]))
    with pytest.raises(ValueError, match="^CBB_ACTION_METADATA$"):
        normalize_capture_observation(pin, run, jobs, artifacts)



def test_synthetic_metadata_flows_into_verified_archive_bytes():
    from tools.cbb_capture_artifact import verify_capture_artifact
    from tools.test_cbb_capture_artifact import evidence, make_zip

    raw = make_zip()
    _, prepared, _ = evidence(raw)
    pin, run, jobs, artifacts = data()
    artifacts["artifacts"][0].update(size_in_bytes=prepared.archive_size, digest=prepared.archive_digest)
    normalized = normalize_capture_observation(pin, run, jobs, artifacts)
    assert verify_capture_artifact(pin, normalized, raw).ciphertext == b"synthetic ciphertext"
    with pytest.raises(ValueError, match="ARCHIVE_DIGEST"):
        verify_capture_artifact(pin, normalized, b"x" + raw[1:])


def test_documented_main_workflow_path_suffix():
    pin, run, jobs, artifacts = data()
    run["path"] += "@main"
    assert normalize_capture_observation(pin, run, jobs, artifacts).attempt == 2
    run["path"] = ".github/workflows/cbb-private-source.yml@unreviewed"
    with pytest.raises(ValueError, match="^CBB_ACTION_METADATA$"):
        normalize_capture_observation(pin, run, jobs, artifacts)
