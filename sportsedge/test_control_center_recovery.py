"""Synthetic tests for bounded lease recovery, with no native runner or network."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from sportsedge.control_center import RunRegistry, RunSpec


def _spec(sport):
    return RunSpec(sport, "a" * 40, "b" * 64, "c" * 64, "d" * 64,
                   "2026-12-13T23:00:00Z")


def test_expired_third_attempt_quarantined_and_next_sport_can_run():
    with TemporaryDirectory() as root:
        registry = RunRegistry(Path(root))
        (run_id,) = registry.submit("run it NFL", [_spec("NFL")])
        for i in range(3):
            with patch("sportsedge.control_center.time.time", return_value=100 + i):
                claim = registry.claim_next("worker", 1)
                assert claim is not None and claim.generation == i + 1
        (next_id,) = registry.submit("run it CBB", [_spec("CBB")])
        with patch("sportsedge.control_center.time.time", return_value=103):
            reopened = RunRegistry(Path(root))
            assert not reopened.complete(claim, "f" * 64)
            assert reopened.claim_next("worker", 1).run_id == next_id
            expired = reopened.get(run_id)
            assert expired["state"] == "QUARANTINED"
            assert expired["reason"] == "LEASE_RETRY_LIMIT"
            assert expired["artifact_sha256"] is None


def test_third_attempt_can_complete_before_expiry():
    with TemporaryDirectory() as root:
        registry = RunRegistry(Path(root))
        (run_id,) = registry.submit("run it NFL", [_spec("NFL")])
        for i in range(3):
            with patch("sportsedge.control_center.time.time", return_value=100 + i):
                claim = registry.claim_next("worker", 1)
        with patch("sportsedge.control_center.time.time", return_value=102.5):
            assert registry.complete(claim, "f" * 64)
        with patch("sportsedge.control_center.time.time", return_value=103):
            assert registry.claim_next("other", 1) is None
        assert registry.get(run_id)["state"] == "DONE"


def test_owner_retry_preserves_fence_and_leaves_audit_record(capsys):
    import sqlite3
    from sportsedge.control_center_command import main

    with TemporaryDirectory() as root:
        registry = RunRegistry(Path(root))
        (run_id,) = registry.submit("run it NFL", [_spec("NFL")])
        for tick in range(100, 103):
            with patch("sportsedge.control_center.time.time", return_value=tick):
                old = registry.claim_next("worker", 1)
                assert old is not None
        with patch("sportsedge.control_center.time.time", return_value=103):
            assert registry.claim_next("worker", 1) is None
            assert not registry.retry_expired(run_id, 2)
            assert main(["--root", root, "--retry-expired", run_id, "--expected-generation", "3"]) == 0
            assert capsys.readouterr().out.strip() == '{"status": "REQUEUED"}'
            assert not registry.retry_expired(run_id, old.generation)
            assert registry.get(run_id)["generation"] == old.generation
            new = registry.claim_next("worker", 1)
            assert new is not None and new.generation == 4
            assert not registry.complete(old, "e" * 64)
        for tick in range(104, 106):
            with patch("sportsedge.control_center.time.time", return_value=tick):
                assert registry.claim_next("worker", 1) is not None
        with patch("sportsedge.control_center.time.time", return_value=106):
            assert registry.claim_next("worker", 1) is None
            assert registry.get(run_id)["generation"] == 6
        with sqlite3.connect(registry.path) as con:
            assert con.execute("SELECT run_id,generation,retried_at FROM lease_retries").fetchall() == [(run_id, 3, 103)]


def test_owner_retry_does_not_clear_a_data_quarantine():
    with TemporaryDirectory() as root:
        registry = RunRegistry(Path(root))
        (run_id,) = registry.submit("run it NFL", [_spec("NFL")])
        claim = registry.claim_next("worker")
        assert registry.quarantine(claim, "NO_PROVENANCE")
        assert not registry.retry_expired(run_id, claim.generation)
        assert registry.get(run_id)["reason"] == "NO_PROVENANCE"


def test_owner_retry_materializes_exhaustion_if_worker_did_not_poll_again():
    with TemporaryDirectory() as root:
        registry = RunRegistry(Path(root))
        (run_id,) = registry.submit("run it NFL", [_spec("NFL")])
        for tick in range(100, 103):
            with patch("sportsedge.control_center.time.time", return_value=tick):
                old = registry.claim_next("worker", 1)
        with patch("sportsedge.control_center.time.time", return_value=102.5):
            assert not registry.retry_expired(run_id, old.generation)
        # The worker goes offline during the last attempt. No claim or resubmit
        # tick runs before the explicit owner recovery.
        with patch("sportsedge.control_center.time.time", return_value=200):
            assert registry.retry_expired(run_id, old.generation)
            assert not registry.retry_expired(run_id, old.generation)
            new = registry.claim_next("worker", 1)
            assert new is not None and new.generation == old.generation + 1
            assert not registry.complete(old, "e" * 64)
