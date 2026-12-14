import csv
import hashlib
import io
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from models.cbb.test_cbb_run_it import BOARD, NOW, OBS, espn, provider
from models.cbb import cbbd_paper_synthetic as syn
from sportsedge.control_center import RunRegistry, RunSpec
from sportsedge.control_center_cbb_worker import run_cbb_once
from sportsedge.control_center_pipeline import _pack, read_accepted_receipt


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _fixture(root, board_seen=OBS):
    stage = root / "stage"
    stage.mkdir(mode=0o700)
    board = io.StringIO()
    writer = csv.DictWriter(board, list(BOARD[0]), extrasaction="ignore")
    writer.writeheader()
    writer.writerows(BOARD)
    games, boxes = provider()
    ratings = syn.ratings_body()
    model = (Path(__file__).resolve().parents[1]/"models/cbb/cbbd_native_score_model.py").read_bytes()
    inputs = {"dk_board":board.getvalue().encode(),"cbbd_ratings_adjusted":ratings,
              "cbbd_games":_pack(games),"cbbd_games_teams":_pack(boxes),"espn_scoreboard":_pack(espn())}
    ctx = {"season":syn.SEASON,"totals_order_verified":False,"ratings_receipt":syn.receipt(ratings),
           "observed":{k:(board_seen if k=="dk_board" else syn.RATINGS_OBSERVED
                          if k=="cbbd_ratings_adjusted" else OBS) for k in inputs}}
    inputs["cbb_context"] = _pack(ctx)
    doc = {"schema":1,"model":{"file":"model.raw","sha256":_sha(model)},
           "files":[{"source":k,"file":k+".raw","sha256":_sha(v)} for k,v in inputs.items()]}
    m = _pack(doc)
    for name,raw in {"manifest.json":m,"model.raw":model,**{k+".raw":v for k,v in inputs.items()}}.items():
        p=stage/name
        p.write_bytes(raw)
        p.chmod(0o600)
    return stage,RunSpec("CBB","a"*40,_sha(model),_sha(inputs["dk_board"]),_sha(m),NOW.isoformat())


def test_real_cbb_builder_through_worker_synthetic_only():
    with tempfile.TemporaryDirectory() as tmp:
        r=Path(tmp)
        stage,spec=_fixture(r)
        reg=RunRegistry(r); reg.submit("Run it CBB",[spec])
        checkout=Path(__file__).resolve().parents[1]
        with patch("sportsedge.control_center_cbb_worker.check_checkout"):
            assert run_cbb_once(reg,spec.run_id,stage,checkout,"cbb")=="ACCEPTED_PAPER_REPLAY"
        assert len(read_accepted_receipt(RunRegistry(r),spec.run_id,r)["artifacts"])==3
        card = json.loads((r/spec.run_id/"1"/"outputs"/"cbb_card.json").read_text())
        assert card["priced_market_rows"] > 0
        assert card["approved_stake_u"] == card["official_counted"] == 0
        assert not list(r.rglob("*.jsonl"))


def test_future_capture_is_blocked_before_launch():
    with tempfile.TemporaryDirectory() as tmp:
        r=Path(tmp); stage,spec=_fixture(r, "2026-11-21T15:00:00.000001Z")
        reg=RunRegistry(r); reg.submit("Run it CBB",[spec])
        checkout=Path(__file__).resolve().parents[1]
        with patch("sportsedge.control_center_cbb_worker.check_checkout"),patch(
            "sportsedge.control_center_cbb_worker.subprocess.run") as launch:
            assert run_cbb_once(reg,spec.run_id,stage,checkout,"cbb")=="INPUT_REJECTED"
            launch.assert_not_called()
