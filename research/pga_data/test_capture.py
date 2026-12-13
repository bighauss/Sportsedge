"""Synthetic fixtures shaped like the ESPN golf scoreboard JSON observed 2026-12-13.
No real player data. Run: python -m pytest research/pga_data -q"""
import json
import os
import stat
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import capture as cap  # noqa: E402


def _holes(n, strokes=4):
    return [{"value": float(strokes), "displayValue": str(strokes), "period": i + 1,
             "scoreType": {"displayValue": "E"}} for i in range(n)]


def _round(period, strokes, to_par, tee="Thu Apr 11 13:12:00 PDT 2024", holes=18):
    return {"value": float(strokes), "displayValue": to_par, "period": period,
            "linescores": _holes(holes),
            "statistics": {"categories": [{"stats": [{"value": 6.0, "displayValue": "6"},
                                                     {"displayValue": tee}]}]}}


def _fixture(rounds_b=2):
    comps = [
        {"id": "900001", "type": "athlete", "order": 1, "score": "-3",
         "athlete": {"displayName": "Synthetic A"},
         "linescores": [_round(1, 70, "-2"), _round(2, 71, "-1")]},
        {"id": "900002", "type": "athlete", "order": 2, "score": "+5",
         "athlete": {"displayName": "Synthetic B"},
         "linescores": [_round(1, 77, "+5"), {"period": 2}][:rounds_b]},
    ]
    return json.dumps({
        "leagues": [{"calendar": [{"id": "E1", "label": "Synthetic Open",
                                   "startDate": "2024-04-11T08:00Z", "endDate": "2024-04-14T08:00Z"}]}],
        "season": {"type": 2, "year": 2024},
        "events": [{"id": "E1", "name": "Synthetic Open", "date": "2024-04-11T04:00Z",
                    "status": {"type": {"name": "STATUS_FINAL", "completed": True}},
                    "competitions": [{"id": "E1", "competitors": comps}]},
                   {"id": "E2", "name": "Opposite Field", "competitions": [{"competitors": []}]}],
    }).encode()


def test_tee_time_to_utc():
    assert cap.tee_time_utc("Thu Apr 11 13:12:00 PDT 2024") == "2024-04-11T20:12:00Z"
    assert cap.tee_time_utc("Thu Dec 10 08:55:00 PST 2026") == "2026-12-10T16:55:00Z"
    assert cap.tee_time_utc("Thu Apr 11 13:12:00 XYZ 2024") is None
    assert cap.tee_time_utc(None) is None


def test_player_rounds_normalized():
    rows = cap.player_rounds(_fixture(), "E1")
    assert [(r["player_id"], r["round"], r["strokes"], r["to_par"]) for r in rows] == [
        ("900001", 1, 70, -2), ("900001", 2, 71, -1), ("900002", 1, 77, 5), ("900002", 2, None, None)]
    r = rows[0]
    assert r["holes_reported"] == 18 and r["tee_time_utc"] == "2024-04-11T20:12:00Z"
    assert r["tee_time_raw"] == "Thu Apr 11 13:12:00 PDT 2024"
    # ESPN scoreboard carries no CUT/WD/DQ field: never inferred.
    assert all(r["player_status"] == "UNREPORTED" for r in rows)
    assert all(r["course_par"] == "NO_DATA" for r in rows)
    assert rows[3]["rounds_with_strokes"] == 1


def test_wrong_event_and_duplicates_fail_closed():
    with pytest.raises(ValueError, match="EVENT_NOT_IN_RESPONSE"):
        cap.player_rounds(_fixture(), "NOPE")
    dup = json.loads(_fixture())
    comps = dup["events"][0]["competitions"][0]["competitors"]
    comps.append(dict(comps[0]))
    with pytest.raises(ValueError, match="DUPLICATE_PLAYER"):
        cap.player_rounds(json.dumps(dup).encode(), "E1")
    noid = json.loads(_fixture())
    del noid["events"][0]["competitions"][0]["competitors"][0]["id"]
    with pytest.raises(ValueError, match="PLAYER_ID_MISSING"):
        cap.player_rounds(json.dumps(noid).encode(), "E1")
    with pytest.raises(ValueError, match="ORIGINAL_DUPLICATE_JSON_KEY"):
        cap.player_rounds(b'{"events": [], "events": []}', "E1")


def test_calendar():
    cal = cap.calendar(_fixture())
    assert cal == [{"event_id": "E1", "label": "Synthetic Open", "start_utc": "2024-04-11T08:00Z",
                    "end_utc": "2024-04-14T08:00Z", "query_date": "20240411"}]


def test_store_private_with_hash(tmp_path):
    raw = _fixture()
    m = cap.store(raw, url="https://site.api.espn.com/x?dates=20240411", out_dir=tmp_path / "priv",
                  observed_utc="2026-12-13T00:00:00Z")
    body = Path(m["path"])
    assert body.read_bytes() == raw
    assert m["sha256"] == cap.hashlib.sha256(raw).hexdigest()
    assert stat.S_IMODE(os.stat(body).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(tmp_path / "priv").st_mode) == 0o700
    man = json.loads(Path(m["manifest_path"]).read_text())
    assert man["observed_utc"] == "2026-12-13T00:00:00Z" and man["source"] == "espn_site_api_golf_scoreboard"
    cap.verify(m["manifest_path"])
    body.chmod(0o600)
    body.write_bytes(raw + b" ")
    with pytest.raises(ValueError, match="ORIGINAL_SHA_MISMATCH"):
        cap.verify(m["manifest_path"])


def test_store_refuses_repo_dir():
    with pytest.raises(ValueError, match="OUT_DIR_INSIDE_REPO"):
        cap.store(b"{}", url="u", out_dir=cap.REPO_ROOT / "tmp_capture", observed_utc="2026-12-13T00:00:00Z")
