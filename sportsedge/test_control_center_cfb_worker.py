import base64
from copy import deepcopy

import pytest

import hashlib
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

from models.cfb.cfb_run_it import weather_url
from models.cfb.test_cfb_run_it import INTAKE, fixture
from sportsedge.control_center import RunRegistry, RunSpec
from sportsedge.control_center_cfb_worker import run_cfb_once
from sportsedge.control_center_pipeline import IntakeError, _pack, read_accepted_receipt, verify_attempt

CUTOFF = "2026-11-21T17:00:00Z"
BEFORE = "2026-11-21T16:30:00Z"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def stage_cfb(root, *, stamp=BEFORE, dome=True, forecasts=None, half=False, defect=None):
    cap=fixture()
    cap.pop("_weather")
    cap["venues"][0]["dome"]=dome
    cap["games"][0].update(homeId=10, awayId=20)
    cap["venues"][1]["dome"]=True
    if defect == "advanced_duplicate":
        cap["advanced"].append(deepcopy(cap["advanced"][0]))
    if defect == "ratings_duplicate":
        cap["ratings"].append(deepcopy(cap["ratings"][0]))
    data={k:_pack(v) for k,v in cap.items()}
    intake = deepcopy(INTAKE)
    if half:
        for key in ("overUnder", "overOdds", "underOdds"):
            del intake["lines"][0][key]
        intake["lines"][0].update(h1Total=16.5, h1Over=-110, h1Under=-110)
    if defect == "future_quote":
        intake["lines"][0]["captured_utc"] = "2026-11-21T16:30:00.000001Z"
    data["operator_lines"]=_pack({**intake,"book":"DraftKings"})
    context={"observed":{k:stamp for k in data}}
    if forecasts is not None:
        context["open_meteo"]=forecasts
    data["cfb_context"]=_pack(context)
    p=root/"stage";p.mkdir(mode=0o700)
    checkout=Path(__file__).resolve().parents[1]
    model=(checkout/"models/cfb/sportsedge_cfb_model.py").read_bytes()
    manifest=_pack({"schema":1,"model":{"file":"model.raw","sha256":sha(model)},
                    "files":[{"source":k,"file":k+".raw","sha256":sha(v)} for k,v in data.items()]})
    for name,b in {"manifest.json":manifest,"model.raw":model,**{k+".raw":v for k,v in data.items()}}.items():
        f=p/name;f.write_bytes(b);f.chmod(0o600)
    return p, RunSpec("CFB","a"*40,sha(model),sha(data["operator_lines"]),sha(manifest),CUTOFF), checkout


def test_native_cfb_runner_replays_without_network_or_ledger():
    for dome in (True,False):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);stage,spec,checkout=stage_cfb(root,dome=dome)
            reg=RunRegistry(root); reg.submit("Run it CFB",[spec])
            with patch("sportsedge.control_center_cbb_worker.check_checkout"):
                assert run_cfb_once(reg,spec.run_id,stage,checkout,"cfb")=="ACCEPTED_PAPER_REPLAY"
            receipt=read_accepted_receipt(reg,spec.run_id,root)
            assert receipt["sport"]=="CFB" and len(receipt["artifacts"])==2
            doc=json.loads((root/spec.run_id/"1"/"outputs"/"cfb_run_it.json").read_bytes())
            assert len(doc["model_projections"]["games"])==int(dome)
            assert doc["card"]["eligibility"]["official_counted"]==0
            assert "OFFLINE_WEATHER_NOT_PINNED" in str(doc["card"]["withheld"]) if not dome else doc["card"]["rows"]
            assert not list(root.rglob("*.jsonl"))


def test_cfb_late_evidence_never_launches():
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);stage,spec,checkout=stage_cfb(root,stamp="2026-11-21T17:00:00.000001Z")
        reg=RunRegistry(root);reg.submit("Run it CFB",[spec])
        with patch("sportsedge.control_center_cbb_worker.check_checkout"),patch(
            "sportsedge.control_center_cbb_worker.subprocess.run") as launch:
            assert run_cfb_once(reg,spec.run_id,stage,checkout,"cfb")=="INPUT_REJECTED"
            launch.assert_not_called()

def forecast(defect):
    response = {"utc_offset_seconds": 0,
                "hourly_units": {"time": "iso8601", "wind_speed_10m": "mp/h",
                                 "precipitation": "mm", "snowfall": "cm"},
                "hourly": {"time": [f"2026-11-21T{h}:00" for h in range(20, 24)],
                           "wind_speed_10m": [8, 10, 13, 12],
                           "precipitation": [0, 0, 0, 0], "snowfall": [0, 0, 0, 0]}}
    if defect == "missing_hour":
        response["hourly"]["time"][-1] = "2026-11-22T00:00"
    if defect == "nonfinite":
        response["hourly"]["wind_speed_10m"][-1] = float("inf")
    if defect == "units":
        response["hourly_units"]["wind_speed_10m"] = "km/h"
    raw = json.dumps(response).encode()
    evidence = {"venue_id": 10, "game_id": 1, "kickoff_utc": "2026-11-21T20:30:00Z",
                "observed_utc": BEFORE, "url": weather_url(42.26, -83.75),
                "sha256": sha(raw), "original_b64": base64.b64encode(raw).decode()}
    if defect == "late":
        evidence["observed_utc"] = "2026-11-21T17:00:00.000001Z"
    if defect == "url":
        evidence["url"] = weather_url(44, -84)
    if defect == "venue":
        evidence["venue_id"] = 11
    if defect == "kickoff":
        evidence["kickoff_utc"] = "2026-11-21T20:31:00Z"
    if defect == "tampered":
        evidence["sha256"] = "0"*64
    return evidence


@pytest.mark.parametrize("defect", [None, "missing_hour", "nonfinite", "units", "late", "url",
                                     "venue", "kickoff", "tampered", "duplicate"])
def test_cfb_outdoor_replay_requires_bound_original_forecast(tmp_path, defect):
    evidence = forecast(defect)
    stage, spec, checkout = stage_cfb(tmp_path, dome=False,
                                     forecasts=[evidence, evidence] if defect == "duplicate" else [evidence])
    reg = RunRegistry(tmp_path)
    reg.submit("Run it CFB", [spec])
    with patch("sportsedge.control_center_cbb_worker.check_checkout"):
        assert run_cfb_once(reg, spec.run_id, stage, checkout, "cfb") == "ACCEPTED_PAPER_REPLAY"
    doc = json.loads((tmp_path/spec.run_id/"1"/"outputs"/"cfb_run_it.json").read_bytes())
    games = doc["model_projections"]["games"]
    weather_receipts = [r for r in doc["card"]["receipts"] if r["source"] == "weather_game_1"]
    assert doc["card"]["eligibility"]["official_counted"] == 0
    if defect is None:
        assert len(games) == 1 and games[0]["weather_source"] == "open-meteo.com"
        assert weather_receipts[0]["sha256"] == evidence["sha256"]
    else:
        assert not games and not weather_receipts
        assert "OFFLINE_WEATHER_EVIDENCE_INVALID" in str(doc["card"]["withheld"])

def test_cfb_output_verifier_checks_weather_receipt_against_pinned_input(tmp_path):
    stage, spec, checkout = stage_cfb(tmp_path, dome=False, forecasts=[forecast(None)])
    reg = RunRegistry(tmp_path)
    reg.submit("Run it CFB", [spec])
    with patch("sportsedge.control_center_cbb_worker.check_checkout"):
        assert run_cfb_once(reg, spec.run_id, stage, checkout, "cfb") == "ACCEPTED_PAPER_REPLAY"
    attempt = tmp_path/spec.run_id/"1"
    cardpath = attempt/"outputs"/"cfb_run_it.json"
    doc = json.loads(cardpath.read_bytes())
    receipt = next(r for r in doc["card"]["receipts"] if r["source"] == "weather_game_1")
    receipt["observed_utc"] = "2026-11-21T16:31:00Z"
    cardpath.write_bytes(_pack(doc))
    with pytest.raises(IntakeError, match="CFB_WEATHER_RECEIPT_MISMATCH"):
        verify_attempt(spec, attempt)


@pytest.mark.parametrize("defect,reason", [
    ("advanced_duplicate", "CFB_DUPLICATE_ADVANCED_TEAM"),
    ("ratings_duplicate", "CFB_DUPLICATE_RATINGS_TEAM"),
    ("future_quote", "CFB_QUOTE_AFTER_BOARD_OBSERVATION"),
])
def test_replay_rejects_ambiguous_model_inputs_before_child(tmp_path, defect, reason):
    from sportsedge.control_center_cfb_worker import _stage

    stage,spec,checkout = stage_cfb(tmp_path,defect=defect)
    with pytest.raises(IntakeError,match=reason):
        _stage(spec,stage)
    reg=RunRegistry(tmp_path)
    reg.submit("run it CFB",[spec])
    with patch("sportsedge.control_center_cbb_worker.check_checkout"), patch(
            "sportsedge.control_center_cbb_worker.subprocess.run") as child:
        assert run_cfb_once(reg,spec.run_id,stage,checkout,"cfb") == "INPUT_REJECTED"
        child.assert_not_called()
