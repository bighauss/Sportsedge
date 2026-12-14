from datetime import datetime, timezone
import hashlib

import pytest

from tools import nfl_private_run as N


def test_hash_bound_relative_input_and_duplicate_json(tmp_path):
    b = b'{"games":[]}'
    (tmp_path / "board.json").write_bytes(b)
    receipt = {"file": "board.json", "sha256": hashlib.sha256(b).hexdigest()}
    assert N.artifact(tmp_path, receipt) == b
    (tmp_path / "board.json").write_bytes(b+b" ")
    with pytest.raises(ValueError, match="MANIFEST_FILE_HASH"):
        N.artifact(tmp_path, receipt)
    with pytest.raises(ValueError, match="MANIFEST_FILE_NAME"):
        N.artifact(tmp_path, receipt | {"file": "../board.json"})
    with pytest.raises(ValueError, match="DUPLICATE_JSON_KEY"):
        N.strict_json(b'{"game":1,"game":2}')


def test_boundary_kickoff_refused_before_computation(tmp_path):
    raw = (b"game_id,game_type,gameday,gametime\n"
           b"2026_14_BUF_GB,REG,2026-12-13,20:20\n")
    N.W.capture("schedules", raw, "2026-12-13T17:00:00Z", N.W.catalog([])["schedules"], tmp_path)
    req = {"schema":"nfl-private-research-run-v1","game_id":"2026_14_BUF_GB",
           "model_freeze_utc":"2026-12-13T17:15:45Z",
           "quote":{"observed_utc":"2026-12-14T00:30:00Z"},
           "inactives":{"observed_utc":"2026-12-14T00:20:00Z"}}
    with pytest.raises(ValueError, match="FIXTURE_ALREADY_STARTED"):
        N.preflight(tmp_path, req, datetime(2026,12,14,1,20,tzinfo=timezone.utc))
    g, _, _, _ = N.preflight(tmp_path, req, datetime(2026,12,14,1,19,tzinfo=timezone.utc))
    assert g["game_id"] == req["game_id"]


def test_snapshots_seen_after_decision_and_old_board_refuse(tmp_path):
    now = datetime(2026,12,14,1,10,tzinfo=timezone.utc)
    req = {"schema":"nfl-private-research-run-v1","model_freeze_utc":"2026-12-13T17:15:45Z",
           "quote":{"observed_utc":"2026-12-14T00:30:00Z"},
           "inactives":{"observed_utc":"2026-12-14T01:20:00Z"}}
    with pytest.raises(ValueError, match="MANIFEST_OBSERVATION_CLOCK"):
        N.preflight(tmp_path, req, now)
    req["quote"]["observed_utc"] = "2026-12-13T21:00:00Z"
    req["inactives"]["observed_utc"] = "2026-12-14T01:00:00Z"
    with pytest.raises(ValueError, match="PUBLIC_QUOTE_STALE"):
        N.preflight(tmp_path, req, now)
