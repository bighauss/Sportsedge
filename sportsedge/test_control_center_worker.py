"""Offline tests for the one-shot native NFL worker."""
import hashlib
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch

from sportsedge.control_center import RunRegistry, RunSpec
from sportsedge.control_center_worker import run_nfl_once


def sha(b):
    return hashlib.sha256(b).hexdigest()


def fixture(base):
    stage = base / "stage"
    stage.mkdir(mode=0o700)
    files = {"board.raw": b'{"games":[]}', "history.raw": b"history", "model.raw": b"model"}
    doc = {"schema": 1, "model": {"file": "model.raw", "sha256": sha(files["model.raw"])},
           "files": [{"source": key, "file": key + ".raw", "sha256": sha(files[key + ".raw"])}
                     for key in ("board", "history")]}
    files["manifest.json"] = json.dumps(doc).encode()
    for name, data in files.items():
        p = stage / name
        p.write_bytes(data)
        p.chmod(0o600)
    spec = RunSpec("NFL", "a" * 40, sha(files["model.raw"]), sha(files["board.raw"]),
                   sha(files["manifest.json"]), "2026-12-13T18:00:00Z")
    return stage, spec


def test_tampered_input_is_quarantined_without_launch():
    with TemporaryDirectory() as raw:
        root = Path(raw)
        stage, spec = fixture(root)
        (stage / "history.raw").write_bytes(b"wrong")
        registry = RunRegistry(root)
        registry.submit("run it NFL", [spec])
        with patch("sportsedge.control_center_worker.check_checkout"), patch(
            "sportsedge.control_center_worker.subprocess.run"
        ) as launch:
            assert run_nfl_once(registry, spec.run_id, stage, Path(__file__).resolve().parents[1], "worker") == "INPUT_REJECTED"
            launch.assert_not_called()
        assert registry.get(spec.run_id)["reason"] == "NO_PROVENANCE"


def test_timeout_does_not_publish_or_claim_another_sport():
    with TemporaryDirectory() as raw:
        root = Path(raw)
        stage, spec = fixture(root)
        other = RunSpec("CBB", spec.commit_sha, spec.model_sha256, spec.snapshot_sha256,
                        spec.inputs_sha256, spec.cutoff_utc)
        registry = RunRegistry(root)
        registry.submit("run it CBB", [other])
        registry.submit("run it NFL", [spec])
        with patch("sportsedge.control_center_worker.check_checkout"), patch(
            "sportsedge.control_center_worker.subprocess.run", side_effect=subprocess.TimeoutExpired("test", 1)
        ) as launch:
            assert run_nfl_once(registry, spec.run_id, stage, Path(__file__).resolve().parents[1], "worker") == "RUNNER_TIMEOUT"
        assert launch.call_count == 1
        assert registry.get(other.run_id)["state"] == "QUEUED"
        assert registry.get(spec.run_id)["artifact_sha256"] is None
        assert registry.get(spec.run_id)["reason"] == "RUNNER_FAILED"


def test_missing_checkout_does_not_claim():
    with TemporaryDirectory() as raw:
        root = Path(raw)
        stage, spec = fixture(root)
        registry = RunRegistry(root)
        registry.submit("run it NFL", [spec])
        assert run_nfl_once(registry, spec.run_id, stage, root / "missing", "worker") == "INPUT_REJECTED"
        assert registry.get(spec.run_id)["state"] == "QUEUED"


def test_expired_preflight_cannot_launch():
    with TemporaryDirectory() as raw:
        root = Path(raw)
        stage, spec = fixture(root)
        registry = RunRegistry(root)
        registry.submit("run it NFL", [spec])
        with patch("sportsedge.control_center.time.time", return_value=100) as clock:
            def slow_check(*args):
                clock.return_value = 401
            with patch("sportsedge.control_center_worker.check_checkout", side_effect=slow_check), patch(
                "sportsedge.control_center_worker.subprocess.run"
            ) as launch:
                assert run_nfl_once(registry, spec.run_id, stage, Path(__file__).resolve().parents[1], "worker") == "LEASE_LOST"
                launch.assert_not_called()


def test_done_without_receipt_is_not_success():
    with TemporaryDirectory() as raw:
        root = Path(raw)
        stage, spec = fixture(root)
        registry = RunRegistry(root)
        registry.submit("run it NFL", [spec])
        claim = registry.claim_next("worker")
        assert registry.complete(claim, "f" * 64)
        assert run_nfl_once(registry, spec.run_id, stage, root / "missing", "worker") == "ACCEPTED_ARTIFACT_DRIFT"
        assert registry.get(spec.run_id)["generation"] == 1


def test_renewal_fences_expired_claim():
    with TemporaryDirectory() as raw:
        root = Path(raw)
        stage, spec = fixture(root)
        registry = RunRegistry(root)
        registry.submit("run it NFL", [spec])
        with patch("sportsedge.control_center.time.time", return_value=100) as clock:
            claim = registry.claim_next("worker", 10)
            clock.return_value = 105
            assert registry.renew(claim, 20)
            clock.return_value = 110
            assert registry.claim_next("other") is None
            clock.return_value = 125
            assert not registry.renew(claim, 20)
            other = registry.claim_next("other")
            assert other.generation == 2
            assert not registry.renew(claim, 20)
