"""Synthetic pinned field and board; no provider data."""
from pathlib import Path
from unittest.mock import patch

import pytest

from sportsedge.control_center import RunSpec
from sportsedge.control_center_nfl_grade import _hash, _write
from sportsedge.control_center_pipeline import IntakeError, _json, _pack

OBS = "2026-09-20T17:00:00Z"
CUT = "2026-09-20T18:00:00Z"
START = "2026-09-20T19:00:00Z"


def fixture(root, *, late=False, adversarial=False, event_id="synthetic-open", last_player_id="p5", reverse_rows=False, rounds=4):
    event = dict(event_id=event_id, first_tee_utc=START, rounds=rounds, cut_after=2 if rounds == 4 else None,
                 cut_size=2, course_par=72, common_sd=0.4)
    players = [dict(player_id=f"p{i}", source_status="PREGAME_VERIFIED", sg_ott=0.1*i,
                    sg_app=0.2, sg_arg=0.1, sg_putt=0.2, round_sd=1.4) for i in range(6)]
    players[-1]["player_id"] = last_player_id
    base = dict(player_id="p1", event_id=event["event_id"], source="DraftKings", captured_utc=OBS,
                start_utc=START, odds_american="+130", line="0", side="yes", round="tournament",
                source_hash="a"*64)
    board = [dict(base, market=market) for market in ("outright", "make_cut", "birdies", "round_score")]
    board += [dict(base, market="top5", player_id="absent"),
              dict(base, market="top10", source="other"), dict(base, market="top20", captured_utc=START)]
    board += [dict(base, market="miss_cut"), dict(base, market="miss_cut")]
    if adversarial:
        board += [dict(base, market="outright", source="DK", captured_utc="2026-09-20T16:59:00Z"),
                  dict(base, market="top5", captured_utc="2026-09-20T17:00:00.0000000Z")]
    if reverse_rows:
        players.reverse()
        board.reverse()
    data = {"event": _pack(event), "field": _pack(players), "odds": _pack(board),
            "pga_context": _pack({"observed":{"event":OBS,"field":START if late else OBS,"odds":OBS}})}
    stage, output = root/"stage", root/"reports"
    for path in (stage,output):
        path.mkdir(mode=0o700)
    model = (Path(__file__).resolve().parents[1]/"models/pga/tournament_sim.py").read_bytes()
    manifest = _pack({"schema":1, "model":{"file":"model.raw","sha256":_hash(model)},
                      "files":[{"source":k,"file":k+".raw","sha256":_hash(v)} for k,v in data.items()]})
    for name,raw in {"manifest.json":manifest, "model.raw":model, **{k+".raw":v for k,v in data.items()}}.items():
        _write(stage/name, raw)
    return stage,output,RunSpec("PGA","b"*40,_hash(model),_hash(data["odds"]),_hash(manifest),CUT)


def test_private_pga_census_and_retry(tmp_path):
    from sportsedge.control_center_pga_intake import run_pga_research
    stage,out,spec = fixture(tmp_path)
    with patch("sportsedge.control_center_pga_intake.check_checkout"):
        a = run_pga_research(spec,stage,out)
        assert run_pga_research(spec,stage,out) == a
    p, = out.glob("*.json")
    doc = _json(p.read_bytes())
    assert a["result_sha256"] == _hash(p.read_bytes())
    assert a["official_counted"] == 0 and a["attempted_sides"] == 9
    assert [r["source_index"] for r in doc["rows"]] == list(range(9))
    assert sum(r["status"] == "RESEARCH_MODEL_ONLY" for r in doc["rows"]) == 2
    assert all(r.get("probability") is None for r in doc["rows"][2:])
    assert "rows" not in a


def test_late_field_does_not_simulate(tmp_path):
    from sportsedge.control_center_pga_intake import run_pga_research
    stage,out,spec = fixture(tmp_path,late=True)
    with patch("sportsedge.control_center_pga_intake.check_checkout"), patch(
            "models.pga.tournament_sim.simulate") as sim:
        with pytest.raises(IntakeError,match="PGA_SOURCE_POST_FREEZE"):
            run_pga_research(spec,stage,out)
        sim.assert_not_called()
    assert not list(out.iterdir())


def test_alias_collision_and_noncanonical_clock_remain_in_census(tmp_path):
    from sportsedge.control_center_pga_intake import run_pga_research
    stage,out,spec = fixture(tmp_path,adversarial=True)
    with patch("sportsedge.control_center_pga_intake.check_checkout"):
        r = run_pga_research(spec,stage,out)
    assert r["attempted_sides"] == 11
    d = _json(next(out.iterdir()).read_bytes())
    for idx in (0,9):
        assert d["rows"][idx]["reasons"] == ["DUPLICATE_TOURNAMENT_OFFER"]
    assert d["rows"][10]["reasons"] == ["INVALID_CLOCK"]


@pytest.mark.parametrize(("kwargs", "reason"), [
    ({"event_id": "open\x00two"}, "PGA_EVENT_ID_INVALID"),
    ({"last_player_id": "p0\u200b"}, "PGA_FIELD_ID_INVALID"),
])
def test_nonprintable_ids_are_rejected_before_simulation(tmp_path, kwargs, reason):
    from sportsedge.control_center_pga_intake import run_pga_research

    stage, out, spec = fixture(tmp_path, **kwargs)
    with patch("sportsedge.control_center_pga_intake.check_checkout"), pytest.raises(IntakeError, match=reason):
        run_pga_research(spec, stage, out)
    assert not list(out.iterdir())


def test_field_and_board_reorder_preserve_projections_and_held_census(tmp_path):
    from sportsedge.control_center_pga_intake import run_pga_research

    def execute(name, reverse):
        root = tmp_path / name
        root.mkdir(mode=0o700)
        stage, out, spec = fixture(root, reverse_rows=reverse)
        with patch("sportsedge.control_center_pga_intake.check_checkout"):
            meta = run_pga_research(spec, stage, out)
        report = _json(next(out.iterdir()).read_bytes())
        return spec, meta, report["rows"]

    original, left, lrows = execute("original", False)
    reordered, right, rrows = execute("reordered", True)
    assert original.run_id != reordered.run_id  # Exact raw bytes remain distinct.
    assert left["attempted_sides"] == right["attempted_sides"] == 9
    assert left["offer_status_census"] == right["offer_status_census"] == {
        "RESEARCH_MODEL_ONLY": 2, "HELD": 7
    }
    assert [r["source_index"] for r in rrows] == list(range(9))

    def semantic_rows(rows):
        return [{k: v for k, v in r.items() if k != "source_index"} for r in rows]

    assert semantic_rows(lrows) == semantic_rows(reversed(rrows))
