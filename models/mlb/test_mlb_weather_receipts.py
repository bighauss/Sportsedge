"""MLB pregame weather receipts -> frozen model inputs (opt-in). SYNTHETIC receipts only."""
import copy, json

import pytest

from models.mlb import mlb_weather_receipts as W, shared_inning_run, sportsedge_mlb_model as N

ASOF = "2026-09-20T22:00:00Z"
GAME = {"game_id": "G1", "away": "AAA", "home": "BBB", "park": "Park B", "roof": "open", "temp_f": "",
        "wind_mph": "", "wind_dir": "out", "start_utc": "2026-09-20T23:05:00Z"}


def rep(**kw):
    r = {"sport": "MLB", "source_local_capture_utc": "2026-09-20T20:00:00Z", "event_start_utc": "2026-09-20T23:05:00Z",
         "event_hour_forecast": {"temperature_2m": 88.0, "wind_speed_10m": 11.0}, "roof_status_owner_claim": "OPEN",
         "source_raw_sha256": "sha256:" + "a" * 64}
    r.update(kw)
    return r


def test_fills_blank_cells_and_board_values_win():
    out, notes = W.apply_weather_reports([GAME], {"G1": rep()}, ASOF)
    assert (out[0]["temp_f"], out[0]["wind_mph"]) == ("88.0", "11.0") and "temp_f,wind_mph" in notes[0]
    out, notes = W.apply_weather_reports([dict(GAME, temp_f="61")], {"G1": rep()}, ASOF)
    assert out[0]["temp_f"] == "61" and out[0]["wind_mph"] == "11.0"


def test_filled_temperature_moves_the_frozen_run_environment():
    cold, _ = W.apply_weather_reports([GAME], {"G1": rep(event_hour_forecast={"temperature_2m": 45.0, "wind_speed_10m": 0.0})}, ASOF)
    hot, _ = W.apply_weather_reports([GAME], {"G1": rep(event_hour_forecast={"temperature_2m": 95.0, "wind_speed_10m": 0.0})}, ASOF)
    inp = {"parks": {}}
    assert N.environment_mult(inp, hot[0], {})[0] > N.environment_mult(inp, cold[0], {})[0]


@pytest.mark.parametrize("change,why", [
    ({"source_local_capture_utc": "2026-09-20T22:00:01Z"}, "captured after asof"),
    ({"source_local_capture_utc": "2026-09-20T23:05:00Z"}, "captured after asof"),
    ({"roof_status_owner_claim": "RETRACTABLE_UNCONFIRMED"}, "roof not confirmed open"),
    ({"sport": "NFL"}, "not for MLB"),
    ({"event_start_utc": "2026-09-21T23:05:00Z"}, "differs from receipt"),
    ({"event_hour_forecast": {"temperature_2m": float("nan"), "wind_speed_10m": 5}}, "out of range"),
    ({"event_hour_forecast": {"temperature_2m": 70, "wind_speed_10m": float("inf")}}, "out of range"),
    ({"event_hour_forecast": {"temperature_2m": 70}}, "malformed"),
    ({"source_local_capture_utc": "2026-09-20T20:00:00"}, "malformed"),
])
def test_refusals_fail_closed_with_a_note(change, why):
    out, notes = W.apply_weather_reports([GAME], {"G1": rep(**change)}, ASOF)
    assert out[0]["temp_f"] == "" and out[0]["wind_mph"] == "" and why in notes[0]


@pytest.mark.parametrize("game", [dict(GAME, roof="dome"), dict(GAME, roof="closed"), dict(GAME, roof=""),
                                  dict(GAME, start_utc=""), dict(GAME, start_utc="2026-09-20T19:05:00")])
def test_game_side_refusals(game):
    out, notes = W.apply_weather_reports([game], {"G1": rep()}, ASOF)
    assert out[0]["temp_f"] == "" and "weather not used" in notes[0]


def test_wind_without_direction_is_flagged_as_no_effect():
    _, notes = W.apply_weather_reports([dict(GAME, wind_dir="")], {"G1": rep()}, ASOF)
    assert any("wind has no effect" in n for n in notes)


def test_cli_flag_applies_receipts(tmp_path, capsys):
    from models.mlb import make_samples
    old = make_samples.OUT; make_samples.OUT = str(tmp_path / "s")
    try:
        make_samples.main()
    finally:
        make_samples.OUT = old
    capsys.readouterr()                                   # drop make_samples output
    wx = tmp_path / "wx.json"; wx.write_text(json.dumps({"G1": rep()}))
    shared_inning_run.main([str(tmp_path / "s"), "--draws", "8", "--summary", "--weather", str(wx), "--asof-utc", ASOF])
    out = json.loads(capsys.readouterr().out)
    assert out["weather_notes"] == ["G1: weather not used (game start_utc missing or differs from receipt)"]
    with pytest.raises(SystemExit):
        shared_inning_run.main([str(tmp_path / "s"), "--weather", str(wx)])
