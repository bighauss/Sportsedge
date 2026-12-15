from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from sportsedge.control_center import RunRegistry
from sportsedge.control_center_command import submit_command
from sportsedge.control_center_pipeline import _pack


def activate(root, *, snapshot="c"*64):
    p = root / "approved-paper-runs.json"
    p.write_bytes(_pack({"schema":1,"mode":"PAPER_REPLAY_ONLY","sports":{"NFL":{
        "commit_sha":"a"*40,"model_sha256":"b"*64,"snapshot_sha256":snapshot,
        "inputs_sha256":"d"*64,"cutoff_utc":"2026-12-13T18:00:00Z"}}}))
    p.chmod(0o600)
    return p


def test_aliases_and_concurrent_clients_share_one_run_across_restart():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        activate(root)
        with ThreadPoolExecutor(max_workers=6) as pool:
            reports = list(pool.map(lambda c: submit_command(RunRegistry(root),c),
                                    ["Run it NFL","sportsedge run nfl"]*3))
        assert len({r["runs"][0]["run_id"] for r in reports}) == 1
        reg = RunRegistry(root)
        assert len(reg.list_runs()) == 1
        assert "snapshot_sha256" not in str(reports)
        activate(root,snapshot="e"*64)
        assert submit_command(reg,"run it nfl")["runs"][0]["run_id"] != reports[0]["runs"][0]["run_id"]


def test_unsupported_run_all_and_untrusted_input_cannot_partially_enqueue():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        p = activate(root)
        reg = RunRegistry(root)
        assert submit_command(reg,"run it all")["status"] == "HELD"
        assert submit_command(reg,"run it NFL --override-model")["status"] == "COMMAND_UNSUPPORTED"
        assert submit_command(reg,"run it MLB")["blocked"]["MLB"] == "NO_CANONICAL_CARD"
        assert reg.list_runs() == []
        p.chmod(0o644)
        assert submit_command(reg,"run it nfl")["status"] == "PIN_CATALOG_REJECTED"
        assert reg.list_runs() == []


def test_completed_run_without_verified_receipt_is_held():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        activate(root)
        reg = RunRegistry(root)
        rid = submit_command(reg, "run it NFL")["runs"][0]["run_id"]
        claim = reg.claim_next("worker")
        assert reg.complete(claim, "f" * 64)
        result = submit_command(reg, "sportsedge run NFL")
        assert result["status"] == "HELD"
        assert result["blocked"]["NFL"] == "ACCEPTED_ARTIFACT_DRIFT"
        assert result["runs"] == [{"sport": "NFL", "run_id": rid, "state": "HELD"}]
        assert len(reg.list_runs()) == 1
        assert reg.get(rid)["generation"] == 1


def test_catalog_size_and_deep_json_fail_closed():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        p = activate(root)
        reg = RunRegistry(root)
        for raw in (b" " * 65537, b"[" * 2000 + b"]" * 2000, b"[]"):
            p.write_bytes(raw)
            assert submit_command(reg, "run it NFL")["status"] == "PIN_CATALOG_REJECTED"
        assert reg.list_runs() == []


def test_registry_error_returns_fixed_status():
    import sqlite3
    from unittest.mock import patch
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        activate(root)
        reg = RunRegistry(root)
        with patch.object(reg, "submit", side_effect=sqlite3.OperationalError("private path")):
            result = submit_command(reg, "run it NFL")
        assert result["status"] == "REGISTRY_UNAVAILABLE"
        assert "private path" not in str(result)


def test_exhausted_run_resubmit_reports_hold_without_requeue():
    from unittest.mock import patch
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        activate(root)
        reg = RunRegistry(root)
        rid = submit_command(reg, "run it NFL")["runs"][0]["run_id"]
        for t in (100, 102, 104):
            with patch("sportsedge.control_center.time.time", return_value=t):
                assert reg.claim_next("worker", lease_seconds=1)
        with patch("sportsedge.control_center.time.time", return_value=106):
            result = submit_command(reg, "run it NFL")
        assert result["status"] == "HELD"
        assert result["blocked"] == {"NFL": "LEASE_RETRY_LIMIT"}
        assert result["runs"] == [{"sport": "NFL", "run_id": rid, "state": "QUARANTINED", "generation": 3}]
        assert reg.get(rid)["generation"] == 3
        assert len(reg.list_runs()) == 1


def test_synthetic_multi_sport_holds_keep_every_submitted_run():
    from unittest.mock import Mock, patch
    from sportsedge.control_center import parse_run_command

    sports = parse_run_command("run it all")
    ids = [f"id-{sport}" for sport in sports]
    registry = Mock(path=Path("unused"))
    registry.submit.return_value = ids
    rows = dict.fromkeys(ids, {"state": "QUEUED"})
    rows["id-NFL"] = {"state": "DONE", "artifact_sha256": "unverified"}
    rows["id-PGA"] = {"state": "QUARANTINED", "reason": "LEASE_RETRY_LIMIT", "generation": 3}
    registry.get.side_effect = rows.__getitem__
    # Simulate an admitted cohort; actual sport capability gates are unchanged.
    with (patch("sportsedge.control_center_command.command_holds", return_value={}),
          patch("sportsedge.control_center_command._resolve", return_value=dict.fromkeys(sports)),
          patch("sportsedge.control_center_command.read_accepted_receipt", return_value={"artifacts": {}})):
        result = submit_command(registry, "run it all")
    assert result["status"] == "HELD"
    assert result["blocked"] == {"NFL": "ACCEPTED_ARTIFACT_DRIFT", "PGA": "LEASE_RETRY_LIMIT"}
    assert {r["run_id"] for r in result["runs"]} == set(ids)
    assert "unverified" not in str(result)
