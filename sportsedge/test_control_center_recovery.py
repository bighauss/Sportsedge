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
