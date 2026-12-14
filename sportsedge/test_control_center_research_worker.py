"""Shared registry lifecycle for MLB/PGA, with no command admission changes."""
from dataclasses import asdict
from pathlib import Path
import time
from unittest.mock import patch

import pytest

from sportsedge.control_center import RunRegistry
from sportsedge.control_center_capabilities import command_holds
from sportsedge.control_center_pipeline import _pack, read_accepted_receipt
from sportsedge.test_control_center_mlb_intake import fixture as mlb
from sportsedge.test_control_center_pga_intake import fixture as pga


@pytest.mark.parametrize("sport,factory", [("MLB",mlb),("PGA",pga)])
@pytest.mark.parametrize("expired", [False, True])
def test_same_registry_private_attempt_is_deduped_and_reverified(tmp_path,sport,factory,expired):
    from sportsedge.control_center_research_worker import _child, run_research_once
    stage,_,spec = factory(tmp_path)
    root=tmp_path/"registry"
    root.mkdir(mode=0o700)
    repo=Path(__file__).resolve().parents[1]
    db=RunRegistry(root)
    rid,=db.submit("run it "+sport,[spec])

    if expired:
        with patch("sportsedge.control_center.time.time", return_value=time.time()-100):
            old = db.claim_next("old-worker",60,run_id=rid)
        assert old.generation == 1

    def execute(argv,**_):
        _child(*argv[-3:])

    with patch("sportsedge.control_center_cbb_worker.check_checkout"), patch(
            "sportsedge.control_center_mlb_intake.check_checkout"), patch(
            "sportsedge.control_center_pga_intake.check_checkout"), patch(
            "sportsedge.control_center_cbb_worker.subprocess.run",side_effect=execute) as process:
        assert run_research_once(db,rid,stage,repo,"owner") == "ACCEPTED_PAPER_REPLAY"
        assert run_research_once(RunRegistry(root),rid,stage,repo,"owner") == "ALREADY_ACCEPTED"
        assert process.call_count == 1
    receipt = read_accepted_receipt(db,rid,root)
    assert receipt["status"] == "PAPER_0U_RESEARCH_NOT_A_CARD"
    assert receipt["sport"] == sport and "rows" not in receipt
    assert command_holds([sport]) == {sport:"NO_CANONICAL_CARD"}
    if expired:
        assert db.get(rid)["generation"] == 2 and not db.complete(old,"a"*64)
    target = root/rid/str(db.get(rid)["generation"])/"outputs"/(rid+".json")
    target.write_bytes(_pack({"spec":asdict(spec)}))
    assert run_research_once(db,rid,stage,repo,"owner") == "ACCEPTED_ARTIFACT_DRIFT"


def test_preflight_refuses_wrong_sport_without_claim(tmp_path):
    from sportsedge.control_center_research_worker import run_research_once
    stage,_,spec = mlb(tmp_path)
    root=tmp_path/"registry"
    root.mkdir(mode=0o700)
    db=RunRegistry(root)
    assert run_research_once(db,spec.run_id,stage,tmp_path,"owner") == "RUN_NOT_FOUND"
