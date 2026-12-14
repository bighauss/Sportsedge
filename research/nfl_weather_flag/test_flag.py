import json
from research.nfl_weather_flag import flag as F

def om(wind, rain=0.0):
    hrs = [f"2026-12-13T{h:02d}:00" for h in range(24)]
    return json.dumps({"hourly": {"time": hrs, "wind_speed_10m": [wind]*24,
                                  "precipitation": [rain]*24, "snowfall": [0.0]*24}}).encode()

ROW = {"game_id": "g1", "kickoff_utc": "2026-12-13T18:00:00Z", "roof": "outdoors", "lat": "41.86", "lon": "-87.62"}

def test_indoor_no_fetch():
    def boom(u): raise AssertionError("fetched")
    r = F.game_flag({**ROW, "roof": "dome"}, {}, [], om_get=boom, nws_get=boom)
    assert r["status"] == "INDOOR"

def test_wind_and_rain_flagged_with_receipt():
    rec = []
    r = F.game_flag(ROW, {}, rec, om_get=lambda u: om(20, 0.5))
    assert r["status"] == "OK" and "WIND 20mph" in r["flags"] and "LIGHT" in r["flags"]
    assert rec and rec[0]["sha256"]

def test_calm_no_flags():
    assert F.game_flag(ROW, {}, [], om_get=lambda u: om(5))["flags"] == ""

def test_fetch_failure_fails_closed():
    def bad(u): raise OSError("down")
    r = F.game_flag(ROW, {}, [], om_get=bad, nws_get=bad)
    assert r["status"] == "NO_DATA"

def test_missing_coordinates():
    assert F.game_flag({**ROW, "lat": ""}, {}, [])["status"] == "NO_DATA"

def test_retractable_is_roof_unknown_not_indoor():
    def boom(u): raise AssertionError("fetched")
    for roof in ("retractable", "open-retractable", "Retractable "):
        r = F.game_flag({**ROW, "roof": roof}, {}, [], om_get=boom, nws_get=boom)
        assert r["status"] == "ROOF_UNKNOWN", roof

def test_blank_or_unrecognized_roof_is_roof_unknown():
    def boom(u): raise AssertionError("fetched")
    for roof in ("", None, "  ", "tbd"):
        r = F.game_flag({**ROW, "roof": roof}, {}, [], om_get=boom, nws_get=boom)
        assert r["status"] == "ROOF_UNKNOWN", roof

def test_known_indoor_roofs():
    for roof in ("dome", "closed", "fixed"):
        assert F.game_flag({**ROW, "roof": roof}, {}, [])["status"] == "INDOOR"
