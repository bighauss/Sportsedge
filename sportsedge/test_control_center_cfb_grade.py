"""Synthetic private CFB replay settlement; no provider calls or ledger enrollment."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime
import json
from unittest.mock import patch

import pytest

from sportsedge.control_center import RunRegistry
from sportsedge.control_center_cfb_worker import run_cfb_once
from sportsedge.control_center_nfl_grade import Evidence
from sportsedge.control_center_pipeline import IntakeError, _pack
from sportsedge.test_control_center_cfb_worker import BEFORE, sha, stage_cfb

KICK = "2026-11-21T20:30:00Z"
OBS = "2026-11-22T01:00:00Z"
NOW = datetime.fromisoformat("2026-11-22T02:00:00Z")


def evidence(doc, clock=OBS):
    raw = _pack(doc)
    return Evidence(raw, sha(raw), clock)


def grade_fixture(root, *, mock_checkout=True, half=False):
    stage, spec, checkout = stage_cfb(root, half=half)
    registry = RunRegistry(root)
    if mock_checkout:
        with patch("sportsedge.control_center_cbb_worker.check_checkout"):
            registry.submit("Run it CFB", [spec])
            assert run_cfb_once(registry, spec.run_id, stage, checkout, "cfb-grade") == "ACCEPTED_PAPER_REPLAY"
    else:
        import subprocess
        spec = replace(spec, commit_sha=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=checkout, text=True).strip())
        registry.submit("Run it CFB", [spec])
        assert run_cfb_once(registry, spec.run_id, stage, checkout, "cfb-grade") == "ACCEPTED_PAPER_REPLAY"
    cfb = dict(id=1, homeId=10, awayId=20, homeTeam="Michigan", awayTeam="UCLA",
               startDate=KICK, completed=True, homePoints=28, awayPoints=21,
               homeLineScores=[7, 7, 7, 7], awayLineScores=[0, 7, 7, 7])

    def side(label, ident, points):
        return dict(homeAway=label, team={"id": ident}, score=sum(points),
                    linescores=[{"value": n} for n in points])
    espn = dict(header=dict(id="401", competitions=[dict(id="401", date=KICK,
        status={"type": {"completed": True, "name": "STATUS_FINAL"}},
        competitors=[side("home", "101", [7, 7, 7, 7]), side("away", "102", [0, 7, 7, 7])])]))
    return registry, spec.run_id, cfb, espn


def write_crosswalk(reg, rid, **changes):
    root = reg.path.parent / "cfb-crosswalks"
    root.mkdir(mode=0o700, exist_ok=True)
    binding = dict(cfbd_game_id="1", cfbd_home_id="10", cfbd_away_id="20",
                   espn_event_id="401", espn_home_id="101", espn_away_id="102",
                   kickoff_utc=KICK, reviewed_utc=BEFORE)
    raw = _pack(dict(schema=1, run_id=rid, run_receipt_sha256=reg.get(rid)["artifact_sha256"],
                     reviewed_binding={**binding, **changes}))
    path = root / (rid + "-1.json")
    path.write_bytes(raw)
    path.chmod(0o600)
    return sha(raw)


def grade(reg, rid, pin, cfbd, espn):
    from sportsedge.control_center_cfb_grade import grade_cfb_replay
    return grade_cfb_replay(reg, rid, "1", pin, cfbd, espn, now=NOW)


def test_cfb_settlement_is_private_idempotent_and_independently_bound(tmp_path):
    reg, rid, cfbd, espn = grade_fixture(tmp_path)
    pin = write_crosswalk(reg, rid)
    final, summary = evidence([cfbd]), evidence(espn)
    with ThreadPoolExecutor(max_workers=3) as pool:
        receipts = list(pool.map(lambda _: grade(reg, rid, pin, final, summary), range(3)))
    assert receipts[0] == receipts[1] == receipts[2]
    out = receipts[0]
    assert out["status"] == "PAPER_REPLAY_GRADED"
    assert out["official_counted"] == out["approved_stake_u"] == 0
    assert out["market_census"] == {"W": 1}
    p, = (tmp_path/"cfb-replay-grades").glob("*.json")
    assert json.loads(p.read_bytes()) == out
    assert not list(tmp_path.rglob("*.jsonl"))
    with pytest.raises(IntakeError, match="REPLAY_GRADE_RECEIPT_DRIFT"):
        grade(reg, rid, pin, replace(final, observed_utc="2026-11-22T01:01:00Z"), summary)


@pytest.mark.parametrize("defect", ["final_disagreement", "duplicate_final", "reversed_cfbd", "wrong_espn",
                                    "late_review", "bad_pin", "early_evidence"])
def test_cfb_settlement_holds_or_refuses_invalid_evidence(tmp_path, defect):
    reg, rid, cfbd, espn = grade_fixture(tmp_path)
    if defect == "final_disagreement":
        cfbd["homePoints"] = 27
        cfbd["homeLineScores"][-1] = 6
    if defect == "reversed_cfbd":
        cfbd.update(homeId=20, awayId=10)
    if defect == "wrong_espn":
        espn["header"]["competitions"][0]["competitors"][0]["team"]["id"] = "999"
    pin = write_crosswalk(reg, rid, **({"reviewed_utc": KICK} if defect == "late_review" else {}))
    finals = evidence([cfbd]*2 if defect == "duplicate_final" else [cfbd], KICK if defect == "early_evidence" else OBS)
    if defect == "final_disagreement":
        out = grade(reg, rid, pin, finals, evidence(espn))
        assert out["status"] == "PAPER_REPLAY_FINAL_HELD"
        assert out["market_census"] == {"HELD_FINAL_DISAGREEMENT": 1}
    else:
        with pytest.raises(IntakeError):
            grade(reg, rid, "f"*64 if defect == "bad_pin" else pin, finals, evidence(espn))
        assert not list(tmp_path.glob("cfb-replay-grades/*.json"))

def test_half_market_requires_agreement_even_when_final_scores_match(tmp_path):
    reg, rid, cfbd, espn = grade_fixture(tmp_path, half=True)
    pin = write_crosswalk(reg, rid)
    assert grade(reg, rid, pin, evidence([cfbd]), evidence(espn))["market_census"] == {"W": 1}
    cfbd["homeLineScores"] = [0, 7, 14, 7]
    out = grade(reg, rid, pin, evidence([cfbd]), evidence(espn))
    assert out["status"] == "PAPER_REPLAY_FINAL_HELD"
    assert {r["market"]: r["result"] for r in out["market_grades"]} == {
        "1H Total": "HELD_FIRST_HALF_DISAGREEMENT"}


def test_unchanged_crosswalk_mapping_cannot_reclock_same_settlement(tmp_path):
    reg, rid, cfbd, espn = grade_fixture(tmp_path)
    final, summary = evidence([cfbd]), evidence(espn)
    grade(reg, rid, write_crosswalk(reg, rid), final, summary)
    new_pin = write_crosswalk(reg, rid, reviewed_utc="2026-11-21T16:31:00Z")
    with pytest.raises(IntakeError, match="REPLAY_GRADE_RECEIPT_DRIFT"):
        grade(reg, rid, new_pin, final, summary)
    assert len(list(tmp_path.glob("cfb-replay-grades/*.json"))) == 1
