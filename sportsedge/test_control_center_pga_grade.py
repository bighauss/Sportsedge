"""Synthetic PGA prediction-to-settlement tests, not provider validation."""
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pytest

from sportsedge.control_center_nfl_grade import Evidence, _hash
from sportsedge.control_center_pga_intake import run_pga_research
from sportsedge.control_center_pipeline import IntakeError, _json, _pack
from sportsedge.test_control_center_pga_intake import fixture, OBS, START

FINISH = "2026-09-23T23:00:00Z"
READ = "2026-09-24T00:00:00Z"


def pin(doc, clock):
    raw = _pack(doc)
    return Evidence(raw, _hash(raw), clock)


def results_inputs(tmp_path, *, rounds=4):
    stage, out, spec = fixture(tmp_path, rounds=rounds)
    with patch("sportsedge.control_center_pga_intake.check_checkout"):
        r = run_pga_research(spec,stage,out)
    gr = tmp_path/"grades"
    gr.mkdir(mode=0o700)
    providers = {tag:{"event_id":tag+"-event","players":{f"p{i}":f"{tag}-{i}" for i in range(6)}}
                 for tag in ("alpha","beta")}
    approval = pin({"run_id":spec.run_id,"event_id":"synthetic-open","first_tee_utc":START,
                    "providers":providers}, OBS)
    def final(tag):
        scores = [279, 278, None, None, None, None] if rounds == 4 else [
            (69 if i == 1 else 70 + i) * rounds for i in range(6)
        ]
        return {"provider":tag,"event_id":tag+"-event","first_tee_utc":START,"final_utc":FINISH,
                "status":"FINAL","format":"STROKE_PLAY","field_complete":True,"rounds":rounds,
                "players":[{"player_id":f"{tag}-{i}", "status":"CUT" if strokes is None else "FINISHED",
                            "strokes":strokes} for i, strokes in enumerate(scores)]}
    return (spec,stage,out,gr,r["result_sha256"],approval), final("alpha"), final("beta")


def grade(args, left, right, *, clock=READ):
    from sportsedge.control_center_pga_grade import grade_pga_replay
    return grade_pga_replay(*args,[pin(left,clock),pin(right,READ)])


def test_settlement_same_bytes_under_retry_and_concurrency(tmp_path):
    args,left,right = results_inputs(tmp_path)
    with ThreadPoolExecutor(max_workers=2) as pool:
        a,b = pool.map(lambda _: grade(args,left,right),range(2))
    assert a == b == grade(args,right,left)
    assert (a["graded_sides"], a["attempted_sides"], a["official_counted"]) == (2,9,0)
    f, = args[3].glob("*.json")
    assert _hash(f.read_bytes()) == a["grade_sha256"]
    assert "rows" not in a
    assert [r["result"] for r in _json(f.read_bytes())["rows"][:2]] == ["W","W"]
    with pytest.raises(IntakeError,match="RECEIPT_DRIFT"):
        grade(args,left,right,clock="2026-09-24T00:10:00Z")


def test_playoff_and_disagreements_are_held(tmp_path):
    args,left,right = results_inputs(tmp_path)
    left["players"][0]["strokes"] = right["players"][0]["strokes"] = 278
    g = grade(args,left,right)
    f, = args[3].glob("*.json")
    assert g["graded_sides"] == 1
    assert _json(f.read_bytes())["rows"][0]["reason"] == "PLAYOFF_WINNER_UNVERIFIED"
    right["players"][0]["strokes"] += 1
    with pytest.raises(IntakeError,match="PGA_FINALS_DISAGREE"):
        grade(args,left,right)


def test_early_or_incomplete_evidence_cannot_settle(tmp_path):
    args,left,right = results_inputs(tmp_path)
    with pytest.raises(IntakeError,match="PGA_FINAL_OBSERVED_TOO_EARLY"):
        grade(args,left,right,clock=START.replace("19:00","20:00"))
    left["players"].pop()
    with pytest.raises(IntakeError,match="PGA_RESULT_FIELD_INCOMPLETE"):
        grade(args,left,right)
    assert not list(args[3].iterdir())


def test_changed_offer_cannot_be_graded_even_when_report_is_rehashed(tmp_path):
    args,left,right = results_inputs(tmp_path)
    f, = args[2].glob("*.json")
    doc = _json(f.read_bytes())
    doc["rows"][0]["offer"]["odds_american"] = "+200"
    raw = _pack(doc)
    f.write_bytes(raw)
    args = (*args[:4],_hash(raw),args[5])
    with pytest.raises(IntakeError,match="PGA_OFFER_BINDING_MISMATCH"):
        grade(args,left,right)


def test_dead_heat_boundary_and_withdrawal_never_become_binary_payouts():
    from sportsedge.control_center_pga_grade import _grade
    row = {"status":"RESEARCH_MODEL_ONLY","offer":{"player_id":"p","market":"top5"}}
    assert _grade(row,{"p":("FINISHED",281)}, [277,278,279,280,281,281]) == (
        "HELD","DEAD_HEAT_RULE_UNVERIFIED")
    assert _grade(row,{"p":("FINISHED",280)}, [277,278,279,280,280,281]) == ("W",None)
    assert _grade(row,{"p":("WD",None)}, [277]) == ("HELD","PGA_PARTICIPATION_RULE_UNVERIFIED")


@pytest.mark.parametrize("market", ["bad5", [], None])
@pytest.mark.parametrize("finish", ["CUT", "FINISHED", "WD"])
def test_unsupported_market_held_before_any_status_shortcut(market, finish):
    from sportsedge.control_center_pga_grade import _grade

    row = {"status": "RESEARCH_MODEL_ONLY", "offer": {"market": market, "player_id": "p"}}
    assert _grade(row, {"p": (finish, 280)}, [280]) == ("HELD", "PGA_UNSUPPORTED_SETTLEMENT_MARKET")


@pytest.mark.parametrize("market", ["outright", "top5", "top10", "top20", "make_cut", "miss_cut"])
def test_supported_markets_keep_existing_finish_and_cut_results(market):
    from sportsedge.control_center_pga_grade import _grade

    row = {"status": "RESEARCH_MODEL_ONLY", "offer": {"market": market, "player_id": "p"}}
    assert _grade(row, {"p": ("FINISHED", 280)}, [280]) == (("L" if market == "miss_cut" else "W"), None)
    assert _grade(row, {"p": ("CUT", None)}, [280]) == (("W" if market == "miss_cut" else "L"), None)


def test_agreeing_impossible_stroke_total_cannot_settle(tmp_path):
    args, left, right = results_inputs(tmp_path)
    # In a full 18-hole round each hole takes at least one stroke.
    for provider in (left, right):
        provider["players"][0]["strokes"] = 18 * provider["rounds"] - 1
    with pytest.raises(IntakeError, match="PGA_RESULT_STATUS_INVALID"):
        grade(args, left, right)
    assert not list(args[3].iterdir())

    for provider in (left, right):
        provider["players"][0]["strokes"] += 1
    assert grade(args, left, right)["graded_sides"] == 2


@pytest.mark.parametrize(("rounds", "graded_count", "result", "reason"), [
    (1, 0, "HELD", "PGA_MINIMUM_HOLES_NOT_MET"),
    (2, 1, "W", None),
])
def test_tournament_placement_requires_event_length_eligibility(tmp_path, rounds, graded_count, result, reason):
    args, left, right = results_inputs(tmp_path, rounds=rounds)
    summary = grade(args, left, right)
    f, = args[3].glob("*.json")
    rows = _json(f.read_bytes())["rows"]
    assert summary["attempted_sides"] == 9
    assert summary["graded_sides"] == graded_count
    assert rows[0] == {"source_index": 0, "result": result, "reason": reason}
    assert rows[1]["reason"] == "PGA_REPLAY_ROW_HELD"  # No cut market.


def test_agreeing_nonprintable_provider_ids_cannot_settle(tmp_path):
    args, left, right = results_inputs(tmp_path)
    approval = _json(args[5].raw)
    left["players"][0]["player_id"] = "alpha\x00-0"
    approval["providers"]["alpha"]["players"]["p0"] = left["players"][0]["player_id"]
    args = (*args[:5], pin(approval, OBS))
    with pytest.raises(IntakeError, match="PGA_PLAYER_CROSSWALK_INVALID"):
        grade(args, left, right)
    assert not list(args[3].iterdir())
