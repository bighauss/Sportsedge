"""Synthetic normal-entry checks for typed venue-roof admission; no provider calls."""
from copy import deepcopy
import datetime as dt
import unittest

import cfb_run_it as R
from test_cfb_run_it import fixture, INTAKE


class DomeAdmission(unittest.TestCase):
    now = dt.datetime(2026, 11, 21, 15, tzinfo=dt.timezone.utc)

    def test_malformed_roof_holds_only_affected_game_before_forecast(self):
        missing = object()
        for value in ("false", "true", "unknown", 0, 1, None, missing):
            with self.subTest(value=repr(value)):
                cap = fixture()
                if value is missing:
                    del cap["venues"][0]["dome"]
                else:
                    cap["venues"][0]["dome"] = value
                calls = []
                def forecast(lat, lon, kickoff, gid):
                    calls.append(gid)
                    return cap["_weather"]
                intake = deepcopy(INTAKE)
                intake["lines"] = intake["lines"][:2]
                intake["props"] = []
                rows, projections, withheld, _ = R.run(intake, cap, self.now, forecast)
                self.assertEqual([p["game"]["id"] for p in projections], [2])
                self.assertEqual(calls, [2])
                self.assertTrue(any("VENUE_DOME_UNVERIFIED" in why for _, why in withheld))
                self.assertFalse(any(row["game"] == "UCLA @ Michigan" for row in rows))

    def test_boolean_dome_skips_forecast(self):
        cap = fixture()
        cap["venues"][0]["dome"] = True
        intake = dict(INTAKE, lines=INTAKE["lines"][:1], props=[])
        calls = []
        def forecast(*args):
            calls.append(args)
            raise AssertionError("indoor fixture should not fetch weather")
        _, projections, _, _ = R.run(intake, cap, self.now, forecast)
        self.assertEqual([p["game"]["id"] for p in projections], [1])
        self.assertEqual(calls, [])

    def test_boolean_outdoor_requires_forecast(self):
        cap = fixture()
        intake = dict(INTAKE, lines=INTAKE["lines"][:1], props=[])
        calls = []
        def forecast(lat, lon, kickoff, gid):
            calls.append(gid)
            raise OSError("offline test forecast unavailable")
        _, projections, withheld, _ = R.run(intake, cap, self.now, forecast)
        self.assertFalse(projections)
        self.assertEqual(calls, [1])
        self.assertTrue(any("weather forecast unavailable" in why for _, why in withheld))
