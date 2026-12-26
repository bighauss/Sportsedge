"""The official CFB RUN IT path consumes the pregame forecast in the projection (not display only):
wind >= 15 mph and heavy rain/snow move the total by the frozen model's constants; domes skip the
fetch; a failed fetch withholds the game. SYNTHETIC fixture only."""
import datetime as dt, os, sys, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cfb_run_it as R                 # noqa: E402
import sportsedge_cfb_model as M       # noqa: E402
import test_cfb_run_it as F            # noqa: E402

NOW = dt.datetime.fromisoformat("2026-11-21T17:00:00+00:00")


def total(wx, cap=None):
    cap = cap or F.fixture()
    calls = []

    def fetch(lat, lon, ko, gid):
        calls.append(gid)
        if isinstance(wx, Exception):
            raise wx
        return dict(wx)
    _, projs, withheld, _ = R.run(F.INTAKE, cap, NOW, fetch)
    return (projs[0]["total"] if projs else None), calls, withheld


class WeatherConsumed(unittest.TestCase):
    calm = {"windSpeed": 5, "precipitation_type": "none", "isForecast": True}

    def test_wind_and_precip_move_the_projected_total(self):
        base, calls, _ = total(self.calm)
        self.assertEqual(calls, [1])
        windy, _, _ = total(dict(self.calm, windSpeed=22))
        snow, _, _ = total(dict(self.calm, precipitation_type="snow"))
        self.assertAlmostEqual(windy - base, M.WIND_PEN)
        self.assertAlmostEqual(snow - base, M.PRECIP_PEN["snow"])

    def test_dome_skips_weather_and_failed_fetch_withholds(self):
        cap = F.fixture()
        for v in cap["venues"]:
            if v["id"] == 10:
                v["dome"] = True
        _, calls, _ = total(dict(self.calm, windSpeed=30), cap=cap)
        self.assertEqual(calls, [])
        t, _, withheld = total(R.Fail("FORECAST_HOUR_MISSING"))
        self.assertIsNone(t)
        self.assertTrue(any("weather forecast unavailable" in b for _, b in withheld))

    def test_non_live_forecast_is_ignored(self):
        base, _, _ = total(self.calm)
        stale, _, _ = total(dict(self.calm, windSpeed=30, isForecast=False))
        self.assertAlmostEqual(stale, base)


if __name__ == "__main__":
    unittest.main()
