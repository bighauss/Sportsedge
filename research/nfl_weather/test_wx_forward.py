"""Adversarial tests for the W1/W2 forward scripts (WG1). Synthetic forecast rows only; no prices."""
import json, os, subprocess, sys
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import wxguard

P = dict(a0=0.912, b_wind=-0.4651, b_cold=-0.2048, b_precip=-6.1393)


def row(**k):
    r = dict(home="DEN", away="MIA", kickoff_utc="2026-12-06T21:05:00Z", status="OK", fetched_utc="2026-12-06T19:00:00Z",
             wind="12 to 18 mph", temp_f=30, precip_pct=80, short="Light Snow", raw_sha256="x")
    r.update(k); return r


def run_w1(tmp_path, rows):
    e1 = dict(as_of_utc="t", games=[dict(game_id="g", home="DEN", away="MIA", e1_total=40.0)])
    for n, d in (("e1", e1), ("snap", dict(rows=rows)), ("p", P)):
        json.dump(d, open(tmp_path / f"{n}.json", "w"))
    subprocess.run([sys.executable, os.path.join(HERE, "w1_forward.py"), *(str(tmp_path / f"{n}.json") for n in ("e1", "snap", "p")),
                    str(tmp_path / "o.json")], check=True, capture_output=True)
    return json.load(open(tmp_path / "o.json"))["rows"][0]


def run_w2(tmp_path, rows):
    fam = dict(families=dict(passing_yards=dict(b_wind=-0.01, b_cold=0.0, b_precip=-0.1)))
    json.dump(dict(rows=rows), open(tmp_path / "s.json", "w")); json.dump(fam, open(tmp_path / "f.json", "w"))
    subprocess.run([sys.executable, os.path.join(HERE, "w2_forward.py"), str(tmp_path / "s.json"), str(tmp_path / "f.json"),
                    str(tmp_path / "o.json")], check=True, capture_output=True)
    return json.load(open(tmp_path / "o.json"))["rows"][0]


def test_ok_row_uses_max_wind_and_frozen_coefficients(tmp_path):
    r = run_w1(tmp_path, [row()])
    assert r["wx_status"] == "OK" and r["wind_x"] == 8 and r["cold_x"] == 10 and r["precip"] == 1.0
    assert r["e1w_total"] == round(40 + 0.912 - 0.4651 * 8 - 0.2048 * 10 - 6.1393, 2)


@pytest.mark.parametrize("fetched", ["2026-12-06T21:05:00Z", "2026-12-06T22:00:00Z", None, "garbage"])
def test_forecast_at_or_after_kickoff_never_counts(tmp_path, fetched):
    assert run_w1(tmp_path, [row(fetched_utc=fetched)])["e1w_total"] is None
    r2 = run_w2(tmp_path, [row(fetched_utc=fetched)])
    assert r2["wx_status"] == "FORECAST_NOT_PRE_KICKOFF" and r2["multipliers"] is None


def test_wrong_game_for_same_home_team_is_rejected(tmp_path):
    r = run_w1(tmp_path, [row(away="KC")])
    assert r["wx_status"] == "SNAPSHOT_GAME_MISMATCH" and r["e1w_total"] is None


@pytest.mark.parametrize("wind,temp", [("Calm", 30), ("", 30), (None, 30), ("10 mph", None)])
def test_unparseable_weather_is_missing_not_crash(tmp_path, wind, temp):
    r = run_w1(tmp_path, [row(wind=wind, temp_f=temp)])
    assert r["wx_status"] == "WEATHER_MISSING" and r["adj"] == round(P["a0"], 2)
    assert run_w2(tmp_path, [row(wind=wind, temp_f=temp)])["wx_status"] == "WEATHER_MISSING"


def test_chance_wording_and_low_pop_are_not_wet(tmp_path):
    assert run_w1(tmp_path, [row(short="Chance Light Snow")])["precip"] == 0.0
    assert run_w1(tmp_path, [row(precip_pct=40)])["precip"] == 0.0
    assert run_w1(tmp_path, [row(precip_pct=None)])["precip"] == 0.0
    assert run_w1(tmp_path, [row(short=None)])["precip"] == 0.0


def test_dome_and_fetch_failed(tmp_path):
    assert run_w1(tmp_path, [row(status="NOT_APPLICABLE_DOME", fetched_utc=None)])["wx_status"] == "INDOOR"
    assert run_w1(tmp_path, [row(status="FETCH_FAILED", fetched_utc=None)])["wx_status"] == "WEATHER_MISSING"


def test_no_snapshot_row(tmp_path):
    assert run_w1(tmp_path, [row(home="SEA")])["wx_status"] == "NO_FORECAST_SNAPSHOT"


def test_committed_wk13_outputs_reproduce_exactly(tmp_path):
    snap = os.path.join(HERE, "snapshots", "nws_wk13_20261206T1500Z.json")
    subprocess.run([sys.executable, os.path.join(HERE, "w1_forward.py"), os.path.join(HERE, "..", "nfl_epa", "forward", "e1_2026_wk13_predictions.json"),
                    snap, os.path.join(HERE, "results", "w1_dev_20261206_params.json"), str(tmp_path / "w1.json")], check=True, capture_output=True)
    subprocess.run([sys.executable, os.path.join(HERE, "w2_forward.py"), snap, os.path.join(HERE, "results", "w2_dev_20261206.json"),
                    str(tmp_path / "w2.json")], check=True, capture_output=True)
    assert open(tmp_path / "w1.json", "rb").read() == open(os.path.join(HERE, "forward", "e1w_2026_wk13_predictions.json"), "rb").read()
    assert open(tmp_path / "w2.json", "rb").read() == open(os.path.join(HERE, "forward", "w2_2026_wk13_multipliers.json"), "rb").read()
