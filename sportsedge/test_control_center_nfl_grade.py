from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from models.nfl.test_runit_grade import ASOF, lrow, summary
from sportsedge.control_center import RunRegistry, RunSpec
from sportsedge.control_center_nfl_grade import Evidence, grade_nfl_replay
from sportsedge.control_center_pipeline import IntakeError


def sha(b):
    return hashlib.sha256(b).hexdigest()


NOW = datetime(2026, 12, 14, 4, tzinfo=timezone.utc)
STAMP = "2026-12-14T03:30:00Z"


def stage(root, market="Spread", selection="NYJ +3"):
    spec = RunSpec("NFL","a"*40,"b"*64,"c"*64,"d"*64,ASOF)
    registry = RunRegistry(root)
    registry.submit("run it NFL",[spec])
    claim = registry.claim_next("worker")
    registry.complete(claim,"e"*64)
    out = root / spec.run_id / "1" / "outputs"
    out.mkdir(parents=True, mode=0o700)
    doc = dict(plays=[dict(lrow("DEN@NYJ", market, selection, -111), experimental_rank=1)])
    files = {"manifest.json": json.dumps(dict(asof_utc=ASOF)).encode(),
             "experimental_card.json": json.dumps(doc).encode()}
    for name, data in files.items():
        path = out / name
        path.write_bytes(data)
        path.chmod(0o600)
    artifacts = {k:sha(v) for k,v in files.items()}
    games = b"game_id,season,week,gameday,away_team,away_score,home_team,home_score,espn\na,2026,14,2026-12-13,DEN,20,NYJ,21,401\n"
    final = json.dumps(summary("401","NYJ","DEN","20","7",[7,7,0,7],[3,7,3,7])).encode()
    return registry,spec,artifacts,Evidence(games,sha(games),STAMP),Evidence(final,sha(final),STAMP)


def test_real_grader_zero_stake_and_idempotent_receipt():
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        reg,spec,artifacts,games,final=stage(root)
        with patch("sportsedge.control_center_nfl_grade.read_accepted_receipt", return_value={"sport":"NFL","artifacts":artifacts}):
            first = grade_nfl_replay(reg,spec.run_id,games,[final],now=NOW)
            second = grade_nfl_replay(RunRegistry(root),spec.run_id,games,[final],now=NOW)
        assert first == second
        assert first["counts"] == {"W":1}
        assert first["official_counted"] == first["approved_stake_u"] == 0
        assert len(list((root/"nfl-replay-grades").glob("*.json"))) == 1


def test_rejects_evidence_hash_mismatch_and_changed_accepted_output():
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        reg,spec,artifacts,games,final=stage(root)
        with patch("sportsedge.control_center_nfl_grade.read_accepted_receipt", return_value={"sport":"NFL","artifacts":artifacts}):
            for g, mutate in ((Evidence(games.raw,"f"*64,STAMP),False),(games,True)):
                if mutate:
                    (root/spec.run_id/"1"/"outputs"/"manifest.json").write_bytes(b"changed")
                try:
                    grade_nfl_replay(reg,spec.run_id,g,[final],now=NOW)
                except IntakeError:
                    pass
                else:
                    raise AssertionError("invalid input must not settle")


def test_conflicting_finals_remain_unsettled():
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        reg,spec,artifacts,games,final=stage(root)
        conflicting = games.raw.replace(b"DEN,20,NYJ,21", b"DEN,20,NYJ,24")
        with patch("sportsedge.control_center_nfl_grade.read_accepted_receipt",
                   return_value={"sport":"NFL","artifacts":artifacts}):
            r = grade_nfl_replay(reg,spec.run_id,Evidence(conflicting,sha(conflicting),STAMP),[final],now=NOW)
        assert r["status"] == "PAPER_REPLAY_HAS_UNSETTLED_ROWS"
        assert r["settled"] == 0
        assert r["counts"] == {"SECOND_SOURCE_SCORE_MISMATCH":1}


def test_duplicate_and_invalid_evidence_clocks_rejected():
    import pytest
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        reg, spec, artifacts, games, final = stage(root)
        with patch("sportsedge.control_center_nfl_grade.read_accepted_receipt",
                   return_value={"sport": "NFL", "artifacts": artifacts}):
            for evidence, code in (
                ([final, final], "REPLAY_GRADE_DUPLICATE_EVIDENCE"),
                ([final, Evidence(final.raw, final.sha256, "2026-12-14T03:31:00Z")],
                 "REPLAY_GRADE_DUPLICATE_EVIDENCE"),
                ([Evidence(final.raw, final.sha256, spec.cutoff_utc)],
                 "REPLAY_GRADE_PRE_CUTOFF_EVIDENCE"),
                ([Evidence(final.raw, final.sha256, "2026-12-15T00:00:00Z")],
                 "REPLAY_GRADE_FUTURE_EVIDENCE"),
            ):
                with pytest.raises(IntakeError, match=code):
                    grade_nfl_replay(reg, spec.run_id, games, evidence, now=NOW)
        assert not list((root / "nfl-replay-grades").glob("*.json"))


def test_concurrent_receipt_publication():
    from concurrent.futures import ThreadPoolExecutor
    from sportsedge.control_center_nfl_grade import _publish
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda _: _publish(root, "receipt.json", b"same"), range(32)))
        assert list(root.iterdir()) == [root / "receipt.json"]
        assert (root / "receipt.json").read_bytes() == b"same"


def test_same_bytes_retimestamps_across_requests_cannot_mint_another_receipt():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        reg, spec, artifacts, games, final = stage(root)
        with patch("sportsedge.control_center_nfl_grade.read_accepted_receipt",
                   return_value={"sport": "NFL", "artifacts": artifacts}):
            grade_nfl_replay(reg, spec.run_id, games, [final], now=NOW)
            later = Evidence(final.raw,final.sha256,"2026-12-14T03:31:00Z")
            try:
                grade_nfl_replay(reg, spec.run_id, games, [later], now=NOW)
            except IntakeError as exc:
                assert str(exc) == "REPLAY_GRADE_RECEIPT_DRIFT"
            else:
                raise AssertionError("same bytes with a new clock must not mint a receipt")
        assert len(list((root/"nfl-replay-grades").glob("*.json"))) == 1


def test_impossible_overtime_periods_do_not_grade_replay_rows():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        reg, spec, artifacts, games, _ = stage(root, "1H Spread", "NYJ 1H +3")
        # Both full game totals agree, but 21–17 at the end of Q4 means
        # DEN cannot have scored its last 3 points in a fifth period.
        raw = json.dumps(summary("401", "NYJ", "DEN", "20", "7",
                                 [7, 7, 0, 7, 0], [3, 7, 3, 4, 3])).encode()
        final = Evidence(raw, sha(raw), STAMP)
        with patch("sportsedge.control_center_nfl_grade.read_accepted_receipt",
                   return_value={"sport": "NFL", "artifacts": artifacts}):
            result = grade_nfl_replay(reg, spec.run_id, games, [final], now=NOW)
        assert result["rows"] == 1
        assert result["status"] == "PAPER_REPLAY_HAS_UNSETTLED_ROWS"
        assert result["settled"] == 0
        assert result["counts"] == {"FINAL_OR_SETTLEMENT_BLOCKED": 1}


def test_valid_overtime_does_not_block_first_half_settlement():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        reg, spec, artifacts, games, _ = stage(root, "1H Spread", "NYJ 1H +3")
        games_raw = games.raw.replace(b"NYJ,21", b"NYJ,23")
        raw = json.dumps(summary("401", "NYJ", "DEN", "20", "7",
                                 [7, 7, 0, 6, 3], [3, 7, 3, 7, 0])).encode()
        with patch("sportsedge.control_center_nfl_grade.read_accepted_receipt",
                   return_value={"sport": "NFL", "artifacts": artifacts}):
            result = grade_nfl_replay(reg, spec.run_id,
                                      Evidence(games_raw, sha(games_raw), STAMP),
                                      [Evidence(raw, sha(raw), STAMP)], now=NOW)
        assert (result["rows"], result["settled"], result["counts"]) == (1, 1, {"W": 1})


def test_first_half_requires_espn_to_match_available_nflverse_kickoff():
    with TemporaryDirectory() as tmp:
        reg, spec, artifacts, games, final = stage(Path(tmp), "1H Spread", "NYJ 1H +3")
        # Fixture's ESPN summary starts at 18:00 UTC (13:00 ET).
        header, row = games.raw.splitlines()
        with patch("sportsedge.control_center_nfl_grade.read_accepted_receipt",
                   return_value={"sport": "NFL", "artifacts": artifacts}):
            for local, settled, counts in (
                (b"13:00", 1, {"W": 1}),
                (b"16:25", 0, {"FINAL_OR_SETTLEMENT_BLOCKED": 1}),
            ):
                raw = header + b",gametime\n" + row + b"," + local + b"\n"
                result = grade_nfl_replay(reg, spec.run_id,
                                          Evidence(raw, sha(raw), STAMP), [final], now=NOW)
                assert result["rows"] == 1
                assert (result["settled"], result["counts"]) == (settled, counts)
