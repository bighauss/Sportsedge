from dataclasses import replace
import hashlib
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

from models.cfb.test_cfb_run_it import INTAKE, fixture
from sportsedge.control_center import RunRegistry, RunSpec
from sportsedge.control_center_cfb_worker import run_cfb_once
from sportsedge.control_center_pipeline import _pack, read_accepted_receipt

CUTOFF = "2026-11-21T17:00:00Z"
BEFORE = "2026-11-21T16:30:00Z"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def stage_cfb(root, *, stamp=BEFORE, dome=True):
    cap=fixture()
    cap.pop("_weather")
    cap["venues"][0]["dome"]=dome
    cap["venues"][1]["dome"]=True
    data={k:_pack(v) for k,v in cap.items()}
    data["operator_lines"]=_pack({**INTAKE,"book":"DraftKings"})
    data["cfb_context"]=_pack({"observed":{k:stamp for k in data}})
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
