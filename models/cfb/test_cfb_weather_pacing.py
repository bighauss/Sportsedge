"""CFB RUN IT weather fetch: pacing, one bounded retry, full forecast range (PAPER / 0u).

Dec 12 bowl paper run: 27 of 37 games were withheld because open-meteo returned 429 or reset
the connection (requests were sent back to back), and outdoor bowls more than 3 days out had
no forecast hour (forecast_days was 3). Offline: fake fetch, fake clock, fake sleep.
"""
import os
import sys
import unittest
import urllib.error
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cfb_run_it as R  # noqa: E402


class Clock:
    def __init__(self):
        self.t, self.slept = 0.0, []

    def now(self):
        return self.t

    def sleep(self, s):
        self.slept.append(s)
        self.t += s


def http_err(code):
    return urllib.error.HTTPError("https://api.open-meteo.com/v1/forecast", code, "x", {}, None)


class WeatherPacing(unittest.TestCase):
    def setUp(self):
        R._weather_last[0] = None
        self.c = Clock()

    def get(self, fetch):
        return R.weather_bytes("u", fetch=fetch, sleep=self.c.sleep, clock=self.c.now)

    def test_consecutive_requests_are_spaced(self):
        for _ in range(3):
            self.assertEqual(self.get(lambda u: b"{}"), b"{}")
        self.assertEqual(self.c.slept, [R.WEATHER_MIN_GAP_S, R.WEATHER_MIN_GAP_S])

    def test_429_retried_once_after_backoff(self):
        calls = []
        def fetch(u):
            calls.append(u)
            if len(calls) == 1:
                raise http_err(429)
            return b"ok"
        self.assertEqual(self.get(fetch), b"ok")
        self.assertEqual(len(calls), 2)
        self.assertIn(R.WEATHER_RETRY_SLEEP_S, self.c.slept)

    def test_second_429_raises_and_game_is_withheld(self):
        def fetch(u):
            raise http_err(429)
        with self.assertRaises(urllib.error.HTTPError):
            self.get(fetch)

    def test_client_error_not_retried(self):
        calls = []
        def fetch(u):
            calls.append(u)
            raise http_err(400)
        with self.assertRaises(urllib.error.HTTPError):
            self.get(fetch)
        self.assertEqual(len(calls), 1)


class ForecastRange(unittest.TestCase):
    def test_url_requests_full_open_meteo_range(self):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(R.weather_url(40.8, -74.1)).query)
        self.assertEqual(q["forecast_days"], [str(R.WEATHER_FORECAST_DAYS)])
        self.assertEqual(R.WEATHER_FORECAST_DAYS, 16)


class LeadTimeShown(unittest.TestCase):
    def test_card_weather_column_shows_lead(self):
        doc = {"card": {"eligibility": {"state": "RESEARCH_ONLY", "approved_stake_u": 0, "reasons": []},
                        "run_utc": "2026-12-12T19:00:00+00:00", "lines_captured": "x", "rows": [],
                        "withheld": [], "receipts": []},
               "model_projections": {"model_file_sha256": "0" * 64, "games": [{"game": "A @ B", "kickoff_ct": "1:00 PM CT", "pts_home": 30.0,
                                      "pts_away": 20.0, "margin": 10.0, "total": 50.0, "plays": 70.0,
                                      "weather": "none", "weather_lead_d": 6.4, "notes": []}]}}
        self.assertIn("none (forecast lead 6.4 d)", R.render(doc))


if __name__ == "__main__":
    unittest.main()
