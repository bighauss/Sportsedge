"""NWS (api.weather.gov) fallback when open-meteo is unavailable. PAPER / 0u.

open-meteo's free daily quota is per IP, and shared cloud egress IPs exhaust it (Dec 12 bowl run).
The fallback reads the NWS gridpoint series (public, no key, US venues) into the SAME two fields the
frozen model reads (windSpeed mph, precipitation_type), with the same game window and thresholds.
Any hour of the window not covered by wind, precipitation or snowfall fails closed (withheld).
"""
import datetime as dt, json, os, sys, unittest
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import cfb_run_it as R  # noqa: E402

KO = dt.datetime(2026, 12, 13, 20, 0, tzinfo=dt.timezone.utc)
POINTS = {"properties": {"forecastGridData": "https://api.weather.gov/gridpoints/OKX/30,46"}}


def grid(wind_kmh=16.0934, qpf=0.0, snow=0.0, qpf_until="2026-12-14T00:00:00+00:00"):
    # wind 16.0934 km/h = 10 mph; precipitation in 6 h blocks up to qpf_until
    return {"properties": {
        "windSpeed": {"uom": "wmoUnit:km_h-1", "values": [
            {"validTime": "2026-12-13T12:00:00+00:00/PT8H", "value": wind_kmh},
            {"validTime": "2026-12-13T20:00:00+00:00/PT2H", "value": wind_kmh * 2},
            {"validTime": "2026-12-13T22:00:00+00:00/PT6H", "value": wind_kmh}]},
        "quantitativePrecipitation": {"uom": "wmoUnit:mm", "values": [
            {"validTime": "2026-12-13T12:00:00+00:00/PT6H", "value": 0.0},
            {"validTime": "2026-12-13T18:00:00+00:00/PT6H", "value": qpf}] if qpf_until > "2026-12-13T22" else [
            {"validTime": "2026-12-13T12:00:00+00:00/PT6H", "value": 0.0}]},
        "snowfallAmount": {"uom": "wmoUnit:mm", "values": [
            {"validTime": "2026-12-13T12:00:00+00:00/PT6H", "value": 0.0},
            {"validTime": "2026-12-13T18:00:00+00:00/PT6H", "value": snow}]}}}


class NwsValues(unittest.TestCase):
    def test_same_fields_units_and_window(self):
        w = R.nws_values(grid(), KO)
        self.assertEqual(set(w), {"windSpeed", "precipitation_type", "isForecast"})
        self.assertEqual(w["windSpeed"], 20.0)           # max over window, km/h -> mph
        self.assertEqual(w["precipitation_type"], "none")

    def test_precip_prorated_into_open_meteo_thresholds(self):
        # 18-24Z block holds 12 mm; window 19-23Z overlaps 4 of 6 h -> 8 mm >= 6 -> heavy_rain
        self.assertEqual(R.nws_values(grid(qpf=12.0), KO)["precipitation_type"], "heavy_rain")
        self.assertEqual(R.nws_values(grid(qpf=1.5), KO)["precipitation_type"], "light")   # 1.0 mm
        # snowfall: open-meteo cm >= 0.5 == NWS mm >= 5; 9 mm * 4/6 = 6 mm -> snow
        self.assertEqual(R.nws_values(grid(snow=9.0), KO)["precipitation_type"], "snow")

    def test_window_not_covered_fails_closed(self):
        with self.assertRaises(R.Fail) as c:
            R.nws_values(grid(qpf_until="2026-12-13T18"), KO)     # precipitation ends before kickoff
        self.assertIn("FORECAST_HOUR_MISSING", str(c.exception))

    def test_unknown_unit_refused(self):
        g = grid(); g["properties"]["windSpeed"]["uom"] = "wmoUnit:m_s-1"
        with self.assertRaises(R.Fail):
            R.nws_values(g, KO)


class LiveFallback(unittest.TestCase):
    def setUp(self):
        self.calls, self.raw, self.receipts = [], {}, []

    def om_fail(self, url):
        self.calls.append(url); raise R.Fail("HTTP_429")

    def nws(self, docs):
        def get(url):
            self.calls.append(url); return json.dumps(docs[url]).encode()
        return get

    def test_open_meteo_failure_falls_back_to_nws_with_receipts(self):
        docs = {R.nws_points_url(40.8135, -74.0745): POINTS, POINTS["properties"]["forecastGridData"]: grid()}
        w = R.live_weather(40.8135, -74.0745, KO, 77, self.raw, self.receipts, om_get=self.om_fail, nws_get=self.nws(docs))
        self.assertEqual(w["source"], "api.weather.gov")
        self.assertEqual(w["windSpeed"], 20.0)
        self.assertEqual([r["provider"] for r in self.receipts], ["api.weather.gov", "api.weather.gov"])
        self.assertTrue(all(len(r["sha256"]) == 64 for r in self.receipts))
        self.assertIn("weather_game_77_nws_grid", self.raw)

    def test_open_meteo_ok_does_not_call_nws(self):
        om = {"hourly": {"time": ["2026-12-13T%02d:00" % h for h in range(18, 24)],
                         "wind_speed_10m": [5] * 6, "precipitation": [0] * 6, "snowfall": [0] * 6}}
        w = R.live_weather(1, 2, KO, 78, self.raw, self.receipts, om_get=lambda u: json.dumps(om).encode(),
                           nws_get=lambda u: self.fail("NWS must not be called"))
        self.assertEqual(w["source"], "open-meteo.com")
        self.assertEqual([r["provider"] for r in self.receipts], ["open-meteo.com"])

    def test_grid_url_off_host_refused(self):
        bad = {"properties": {"forecastGridData": "https://example.com/gridpoints/X/1,1"}}
        with self.assertRaises(R.Fail) as c:
            R.live_weather(40.8, -74.0, KO, 79, self.raw, self.receipts, om_get=self.om_fail,
                           nws_get=self.nws({R.nws_points_url(40.8, -74.0): bad}))
        self.assertIn("NWS_GRID_URL_UNEXPECTED", str(c.exception))

    def test_both_fail_raises_for_withhold(self):
        def boom(url): raise R.Fail("HTTP_503")
        with self.assertRaises(R.Fail):
            R.live_weather(40.8, -74.0, KO, 80, self.raw, self.receipts, om_get=self.om_fail, nws_get=boom)

    def test_duplicate_game_id_refused(self):
        self.raw["weather_game_81"] = b"x"
        with self.assertRaises(R.Fail):
            R.live_weather(1, 2, KO, 81, self.raw, self.receipts, om_get=self.om_fail, nws_get=self.om_fail)


if __name__ == "__main__":
    unittest.main()
