"""Synthetic Open-Meteo hourly-clock checks. No network, historical rows, prices or outcomes."""
import datetime as dt
import unittest
from zoneinfo import ZoneInfo
import cfb_run_it as R

U = dt.timezone.utc

def payload(hours):
    n = len(hours)
    return {"hourly": {"time": list(hours), "wind_speed_10m": [8] * n,
                       "precipitation": [0] * n, "snowfall": [0] * n}}

def labels(t):
    t = t.astimezone(U).replace(minute=0, second=0, microsecond=0)
    return [(t + dt.timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M") for i in range(4)]

class AdmittedForecastWindow(unittest.TestCase):
    when = dt.datetime(2026, 12, 31, 23, 45, tzinfo=U)

    def test_utc_four_hours_at_year_boundary(self):
        hours = labels(self.when)
        d = payload(hours)
        d.update(timezone="GMT", utc_offset_seconds=0)
        self.assertTrue(R.weather_values(d, self.when)["isForecast"])

    def test_gap_duplicate_reverse_and_wrong_date_are_refused(self):
        a,b,c,d = labels(self.when)
        for tag,hours in [("gap",[a,c,d,"2027-01-01T03:00"]),("duplicate",[a,a,b,c]),
                           ("reverse",[a,"2026-12-31T22:00","2026-12-31T21:00","2026-12-31T20:00"]),
                           ("wrong_date",[a,b,c,"2027-01-02T02:00"]),("half_hour",[a,b,c,"2027-01-01T02:30"])]:
            with self.subTest(tag=tag), self.assertRaises(R.Fail):
                R.weather_values(payload(hours), self.when)

    def test_duplicate_relevant_hour_outside_selected_slice_refused(self):
        h=labels(self.when)
        for x in h:
            with self.subTest(x=x),self.assertRaises(R.Fail):
                R.weather_values(payload(h+[x]),self.when)

    def test_offset_kickoff_never_selects_local_clock_as_utc(self):
        kickoff = dt.datetime(2026,12,31,17,45,tzinfo=dt.timezone(dt.timedelta(hours=-6)))
        self.assertTrue(R.weather_values(payload(labels(kickoff)), kickoff)["isForecast"])
        wrong = payload(labels(kickoff.replace(tzinfo=U)))
        with self.assertRaises(R.Fail):
            R.weather_values(wrong,kickoff)

    def test_dst_folds_bind_distinct_absolute_hours(self):
        for fold in (0,1):
            k=dt.datetime(2026,11,1,1,30,tzinfo=ZoneInfo("America/New_York"),fold=fold)
            with self.subTest(fold=fold):
                self.assertTrue(R.weather_values(payload(labels(k)),k)["isForecast"])
                with self.assertRaises(R.Fail):R.weather_values(payload(labels(k.replace(tzinfo=U))),k)

    def test_naive_kickoff_refused(self):
        with self.assertRaises(R.Fail):
            R.weather_values(payload(labels(self.when)),self.when.replace(tzinfo=None))

    def test_non_utc_response_metadata_refused(self):
        for extra in ({"utc_offset_seconds":3600},{"utc_offset_seconds":False},
                      {"utc_offset_seconds":"0"},{"utc_offset_seconds":None},
                      {"timezone":"Europe/Paris"},{"timezone":None}):
            d=payload(labels(self.when));d.update(extra)
            with self.subTest(extra=extra),self.assertRaises(R.Fail):
                R.weather_values(d,self.when)

    def test_misaligned_series_cannot_reuse_clock(self):
        for field in ("wind_speed_10m","precipitation","snowfall"):
            d=payload(labels(self.when)); d["hourly"][field].insert(0,0)
            with self.subTest(field=field),self.assertRaises(R.Fail):
                R.weather_values(d,self.when)

    def test_correct_subwindow_among_other_distinct_hours(self):
        h=["2026-12-31T22:00"]+labels(self.when)+["2027-01-01T03:00"]
        d=payload(h);d["hourly"]["wind_speed_10m"]=[99,9,10,17,12,99]
        self.assertEqual(R.weather_values(d,self.when)["windSpeed"],17.0)

    def test_explicit_offset_labels_not_silently_reinterpreted(self):
        h=[x+"-05:00" for x in labels(self.when)]
        with self.assertRaises(R.Fail):R.weather_values(payload(h),self.when)
