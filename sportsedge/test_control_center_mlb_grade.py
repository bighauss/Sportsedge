"""Synthetic native MLB report to two-source settlement tests."""
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pytest

from sportsedge.control_center_mlb_intake import run_mlb_research
from sportsedge.control_center_nfl_grade import Evidence, _hash
from sportsedge.control_center_pipeline import IntakeError, _json, _pack
from sportsedge.test_control_center_mlb_intake import OBS, START, fixture
from sportsedge.validation.test_mlb_statsapi_grader import XWALK, espn_doc, feed

POST = "2026-09-21T04:05:00Z"


def inputs(tmp_path):
    stage, out, spec = fixture(tmp_path)
    with patch("sportsedge.control_center_mlb_intake.check_checkout"):
        receipt = run_mlb_research(spec, stage, out)
    approvals = Evidence(*evidence(dict(XWALK, run_id=spec.run_id, game_id="G1",
                                        away="AAA", home="BBB", first_pitch_utc=START), OBS))
    e, s = espn_doc(), feed()
    e["header"]["competitions"][0]["date"] = START
    s["gameData"]["datetime"]["dateTime"] = START
    grades = tmp_path/"grades"
    grades.mkdir(mode=0o700)
    return spec, stage, out, grades, receipt["result_sha256"], approvals, e, s


def evidence(doc, clock):
    raw = _pack(doc)
    return raw, _hash(raw), clock


def grade(args, espn_clock=POST):
    from sportsedge.control_center_mlb_grade import grade_mlb_replay
    *common, e, s = args
    return grade_mlb_replay(*common, Evidence(*evidence(e, espn_clock)), Evidence(*evidence(s, POST)))


def test_real_parsers_and_native_grade_publish_one_receipt(tmp_path):
    args = inputs(tmp_path)
    with ThreadPoolExecutor(max_workers=3) as ex:
        results = list(ex.map(lambda _: grade(args), range(3)))
    assert results[0] == results[1] == results[2]
    assert results[0]["graded_sides"] > 0
    assert results[0]["official_counted"] == 0
    f, = args[3].glob("*.json")
    data = _json(f.read_bytes())
    assert results[0]["grade_sha256"] == _hash(f.read_bytes())
    assert any(r["reason"] == "MLB_PLAYER_BINDING_REQUIRED" for r in data["rows"])
    with pytest.raises(IntakeError, match="RECEIPT_DRIFT"):
        grade(args, "2026-09-21T04:06:00Z")


def test_rehashed_modified_offer_still_rejected_by_original_inputs(tmp_path):
    args = list(inputs(tmp_path))
    f, = args[2].glob("*.json")
    data = _json(f.read_bytes())
    data["report"]["games"][0]["offers"][0]["line"] = "29.5"
    raw = _pack(data)
    f.write_bytes(raw)
    args[4] = _hash(raw)
    with pytest.raises(IntakeError, match="OFFER_BINDING_MISMATCH"):
        grade(args)
    assert not list(args[3].iterdir())


def test_same_final_different_first_inning_cannot_grade_period(tmp_path):
    args = inputs(tmp_path)
    inns = args[-1]["liveData"]["linescore"]["innings"]
    inns[0]["away"]["runs"] -= 1
    inns[1]["away"]["runs"] += 1
    grade(args)
    f, = args[3].glob("*.json")
    rows = _json(f.read_bytes())["rows"]
    assert any(r["reason"] == "MLB_PERIOD_DISAGREES" for r in rows)


def test_mismatched_final_blocks_receipt(tmp_path):
    args = inputs(tmp_path)
    s = args[-1]["liveData"]["linescore"]
    s["innings"][0]["away"]["runs"] += 1
    s["teams"]["away"]["runs"] += 1
    with pytest.raises(IntakeError, match="MLB_FINAL_SCORE_DISAGREES"):
        grade(args)
    assert not list(args[3].iterdir())


def test_evidence_must_be_post_start(tmp_path):
    args = inputs(tmp_path)
    with pytest.raises(IntakeError, match="PRE_CUTOFF_EVIDENCE"):
        grade(args, START)
    assert not list(args[3].iterdir())
