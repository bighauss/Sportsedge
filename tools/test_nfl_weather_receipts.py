import contextlib
import io
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import nfl_weather_receipts as W

OM = W.OM


def forecast(data, *, now=None, terms_reviewed=False, opener=None):
    """Synthetic Open-Meteo body covering the next 48 hours; no network."""
    t0 = now.replace(minute=0, second=0, microsecond=0)
    hourly = {k: [float(i) for i in range(48)] for k in OM.FIELDS}
    hourly["time"] = [(t0 + timedelta(hours=i)).strftime("%Y-%m-%dT%H:00") for i in range(48)]
    return json.dumps({"latitude": data["latitude"], "longitude": data["longitude"], "utc_offset_seconds": 0,
                       "timezone": "GMT", "hourly_units": dict(OM.UNITS, time="iso8601"), "hourly": hourly}).encode()


class Requests(unittest.TestCase):
    def test_outdoor_only_and_reasons(self):
        games = [{"away": "BUF", "home": "NE", "kickoff_utc": "2026-12-27T18:00:00Z"},
                 {"away": "KC", "home": "LV", "kickoff_utc": "2026-12-27T21:00:00Z"},
                 {"away": "MIA", "home": "NYJ"},
                 {"away": "X", "home": "ZZZ", "kickoff_utc": "2026-12-27T18:00:00Z"},
                 {"away": "LA", "home": "SEA", "neutral": True, "kickoff_utc": "2026-12-27T18:00:00Z"}]
        todo, skipped = W.requests_for(games)
        self.assertEqual([k for k, _ in todo], ["BUF@NE"])
        req = todo[0][1]
        self.assertEqual((req["roof_status"], req["purpose"]), ("OPEN", "PERSONAL_NONCOMMERCIAL_RESEARCH"))
        self.assertNotIn("@", req["event_id"])
        reasons = dict(skipped)
        self.assertIn("roof", reasons["KC@LV"])
        self.assertEqual(reasons["MIA@NYJ"], "no kickoff_utc")
        self.assertIn("UNKNOWN_TEAM", reasons["X@ZZZ"])
        self.assertEqual(reasons["LA@SEA"], "neutral site unmapped")

    def run_main(self, d, out, side_effect=forecast):
        ko = datetime.now(timezone.utc) + timedelta(hours=20)
        board = Path(d) / "board.json"
        board.write_text(json.dumps({"games": [{"away": "CHI", "home": "GB",
                                                "kickoff_utc": ko.strftime("%Y-%m-%dT%H:15:00Z")}]}))
        with mock.patch.object(OM, "fetch_forecast", side_effect=side_effect), \
                contextlib.redirect_stdout(io.StringIO()):
            rc = W.main(["--board", str(board), "--out", str(out)])
        return rc, json.loads((Path(out) / "weather.json").read_text())

    def test_main_writes_a_receipt_into_a_new_private_folder(self):
        """The receipts folder was never created, so every game was skipped and weather.json was always {}."""
        with tempfile.TemporaryDirectory() as d:
            rc, w = self.run_main(d, Path(d) / "out")
            self.assertEqual((rc, list(w)), (0, ["CHI@GB"]))
            # the kickoff hour is taken in UTC: hour 20 of the synthetic forecast
            self.assertEqual(w["CHI@GB"]["event_hour_forecast"]["wind_speed_10m"], 20.0)
            self.assertEqual((Path(d) / "out" / "receipts").stat().st_mode & 0o777, 0o700)

    def test_main_fails_loudly_when_no_game_was_captured(self):
        def down(*a, **k):
            raise OM.ForecastSourceError("SOURCE_HTTP_UNAVAILABLE")
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(self.run_main(d, Path(d) / "out", down), (2, {}))


if __name__ == "__main__":
    unittest.main()
