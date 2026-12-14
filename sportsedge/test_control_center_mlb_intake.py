"""Only synthetic MLB input pins; no production data or sources."""
import csv
import hashlib
import io
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from models.mlb import make_samples
from sportsedge.control_center import RunSpec
from sportsedge.control_center_pipeline import IntakeError, _pack

CUT = "2026-09-20T22:00:00Z"
OBS = "2026-09-20T21:59:00Z"
START = "2026-09-21T00:05:00Z"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def fixture(root, defect=None):
    original = root/"synthetic"
    with patch.object(make_samples, "OUT", str(original)):
        make_samples.main()
    inputs = {}
    for p in sorted(original.glob("*.csv")):
        reader = csv.DictReader(io.StringIO(p.read_text()))
        fields = reader.fieldnames
        rows = list(reader)
        if p.stem in ("odds", "prop_odds"):
            fields.append("book")
            for row in rows:
                row["book"] = "DraftKings"
        if p.stem == "prop_odds" and defect == "wrong_book":
            rows[0]["book"] = "Not DraftKings"
        if p.stem == "batters":
            for row in rows:
                row.update(iso="0.230", hr_per_pa="0.025")
        if p.stem == "games":
            fields.append("first_pitch_utc")
            for row in rows:
                row["first_pitch_utc"] = CUT if defect == "started" else START
        f = io.StringIO()
        writer = csv.DictWriter(f, fields)
        writer.writeheader()
        writer.writerows(rows)
        inputs[p.stem] = f.getvalue().encode()
    ctx = {"observed": {k: OBS for k in inputs}}
    if defect == "late":
        ctx["observed"]["lineups"] = "2026-09-20T22:00:00.000001Z"
    inputs["mlb_context"] = _pack(ctx)
    stage, out = root/"stage", root/"reports"
    stage.mkdir(mode=0o700)
    out.mkdir(mode=0o700)
    checkout = Path(__file__).resolve().parents[1]
    model = (checkout/"models/mlb/shared_inning_sim.py").read_bytes()
    manifest = _pack(dict(schema=1, model={"file": "model.raw", "sha256": sha(model)},
                          files=[{"source": k, "file": k+".raw", "sha256": sha(v)} for k,v in inputs.items()]))
    for name, raw in {"manifest.json": manifest, "model.raw": model, **{k+".raw": v for k,v in inputs.items()}}.items():
        p = stage/name
        p.write_bytes(raw)
        p.chmod(0o600)
    spec = RunSpec("MLB", "a"*40, sha(model), sha(inputs["odds"]), sha(manifest), CUT)
    if defect == "tampered":
        (stage/"odds.raw").write_bytes(b"unapproved changes")
    return stage,out,spec


def test_pinned_research_reuses_native_simulator_and_publishes_once(tmp_path):
    from sportsedge.control_center_mlb_intake import run_mlb_research
    stage,out,spec = fixture(tmp_path)
    with patch("sportsedge.control_center_mlb_intake.check_checkout"):
        one = run_mlb_research(spec, stage, out)
        two = run_mlb_research(spec, stage, out)
    assert one == two
    p, = out.glob("*.json")
    doc = json.loads(p.read_bytes())
    assert doc["run_id"] == spec.run_id
    assert doc["report"]["simulated_games"] == 2
    assert doc["report"]["attempted_offer_sides"] == 120
    assert doc["report"]["official_counted"] == doc["report"]["approved_stake_u"] == 0
    assert not doc["report"]["source_clock_verified"]
    assert one["result_sha256"] == sha(p.read_bytes())
    assert "price" not in one


@pytest.mark.parametrize("defect,code", [("started","MLB_GAME_NOT_PREGAME"), ("late","MLB_SOURCE_POST_FREEZE"),
                                         ("wrong_book","MLB_DRAFTKINGS_REQUIRED"),
                                         ("tampered","NATIVE_ARTIFACT_INVALID")])
def test_invalid_stage_never_simulates(tmp_path, defect, code):
    from sportsedge.control_center_mlb_intake import run_mlb_research
    stage,out,spec = fixture(tmp_path,defect)
    with patch("sportsedge.control_center_mlb_intake.check_checkout"), patch(
        "models.mlb.shared_inning_sim.run_research") as engine:
        with pytest.raises(IntakeError,match=code):
            run_mlb_research(spec,stage,out)
        engine.assert_not_called()
    assert not list(out.iterdir())
