from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import stat
from unittest import mock

import pytest

from tools import run_it_bridge as B
from tools import run_it_nfl_private as P

KICKOFF = "2026-12-13T18:00:00+00:00"
SCHEDULE = (b"game_id,season,game_type,week,gameday,gametime,away_team,home_team,away_score,home_score\n"
            b"2026_14_KC_CIN,2026,REG,14,2026-12-13,13:00,KC,CIN,,\n")
CAPTURE = "2026-12-13T16:00:00Z"


def setup(tmp_path, *, observed="2026-12-13T17:20:00Z", props=False, away="KC"):
    wh = tmp_path / "warehouse"
    P.WH.capture("schedules", SCHEDULE, observed, "https://example.invalid/games.csv", wh)
    doc = {"schema": B.SCHEMA, "request_id": "private-smoke", "sport": "NFL", "week": 14,
           "capture_source": "muse", "captured_utc": CAPTURE,
           "games_csv": "home,away,market,period,side,line,price_a,price_b\n"
                        f"CIN,{away},total,FG,game,41.5,-110,-110\n"}
    if props:
        doc["props_csv"] = "player,team,market,line,price_over,price_under\nTest Example,KC,receptions,3.5,-110,-110\n"
    raw = json.dumps(doc).encode()
    request = tmp_path / "request.json"
    request.write_bytes(raw)
    return request, hashlib.sha256(raw).hexdigest(), wh, tmp_path / "new_output"


@pytest.mark.parametrize("observed,now,props,away,code", [
    ("2026-12-13T17:30:00Z", "2026-12-13T17:30:00+00:00", False, "KC", "NO_PREGAME_SCHEDULE_RECEIPT"),
    ("2026-12-13T17:20:00Z", KICKOFF, False, "KC", "NFL_GAME_ALREADY_STARTED"),
    ("2026-12-13T17:20:00Z", "2026-12-13T17:30:00+00:00", False, "TEN", "NFL_SCHEDULE_IDENTITY_NOT_UNIQUE"),
    ("2026-12-13T17:20:00Z", "2026-12-13T17:30:00+00:00", True, "KC", "PRIVATE_PROP_ROSTER_GATE_NOT_WIRED"),
])
def test_private_launch_fails_before_running(tmp_path, observed, now, props, away, code):
    request, digest, wh, out = setup(tmp_path, observed=observed, props=props, away=away)
    with mock.patch.object(P, "run_model") as runner, pytest.raises(P.B.BridgeError, match=code):
        P.execute(request, digest, wh, out, datetime.fromisoformat(now))
    runner.assert_not_called()
    assert not out.exists()


def test_private_result_and_receipt_are_owner_only(tmp_path):
    request, digest, wh, out = setup(tmp_path)
    stamp = datetime(2026, 12, 13, 17, 30, tzinfo=timezone.utc)
    body = "Private card\n"
    def runner(acc, workdir, repo, *, frozen_nfl):
        assert frozen_nfl == (wh.resolve(), "2026-12-13T17:30:00Z")
        (workdir / "nfl_card.md").write_text(body)
        return body, []

    with pytest.raises(P.B.BridgeError, match="PRIVATE_REQUEST_HASH_MISMATCH"):
        P.execute(request, "0" * 64, wh, out, stamp)
    with mock.patch.object(P, "run_model", side_effect=runner):
        previous_mask = P.os.umask(0o077)
        try:
            result = P.execute(request, digest, wh, out, stamp)
        finally:
            P.os.umask(previous_mask)
    assert result["card_sha256"] == hashlib.sha256(body.encode()).hexdigest()
    assert stat.S_IMODE(out.stat().st_mode) == 0o700
    assert stat.S_IMODE((out / "nfl_card.md").stat().st_mode) == 0o600
    assert json.loads((out / "private_run_receipt.json").read_text()) == result
