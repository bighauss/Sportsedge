"""Hostile verification suite for CFB weather and settlement integrity. PAPER / 0u.

Exercises malformed payloads, truncated weather windows, overlapping NWS intervals,
missing/invalid odds, malformed picks/lines, postponements/cancellations, tied finals,
neutral-site games, overtime (full-game vs 1H), and alt-line push settlement.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import cfb_run_it as R  # noqa: E402
import cfb_grading as G  # noqa: E402
import cfb_run_it_grade as RG  # noqa: E402
import cfb_ledger as ledger  # noqa: E402

KO = dt.datetime(2026, 12, 26, 20, 0, tzinfo=dt.timezone.utc)


def _espn_final(home, away):
    sys.path.insert(0, str(ROOT / "models" / "common"))
    import second_source as SS
    raw = json.dumps({"events": [{"id": "9001", "date": "2026-12-26T20:00Z", "competitions": [
        {"status": {"type": {"completed": True}},
         "competitors": [{"homeAway": "home", "score": str(home)},
                         {"homeAway": "away", "score": str(away)}]}]}]}).encode()
    return SS.espn_events([raw])


def _om_payload(hours=6, wind=10.0, rain=0.0, snow=0.0):
    return {
        "hourly": {
            "time": [f"2026-12-26T{18 + i:02d}:00" for i in range(hours)],
            "wind_speed_10m": [wind] * hours,
            "precipitation": [rain] * hours,
            "snowfall": [snow] * hours,
        }
    }


def _nws_grid(wind_vals=None, qpf_vals=None, snow_vals=None):
    return {
        "properties": {
            "windSpeed": {
                "uom": "wmoUnit:km_h-1",
                "values": wind_vals
                if wind_vals is not None
                else [{"validTime": "2026-12-26T18:00:00+00:00/PT8H", "value": 16.09344}],
            },
            "quantitativePrecipitation": {
                "uom": "wmoUnit:mm",
                "values": qpf_vals
                if qpf_vals is not None
                else [{"validTime": "2026-12-26T18:00:00+00:00/PT8H", "value": 0.0}],
            },
            "snowfallAmount": {
                "uom": "wmoUnit:mm",
                "values": snow_vals
                if snow_vals is not None
                else [{"validTime": "2026-12-26T18:00:00+00:00/PT8H", "value": 0.0}],
            },
        }
    }


class HostileWeatherIntegrity(unittest.TestCase):
    def test_open_meteo_truncated_window_fails_closed(self):
        # Kickoff is 20:00; only 18:00..22:00 (5h) covers 20,21,22 (missing 23:00!)
        for hrs in (3, 4, 5):  # 18..20, 18..21, 18..22 -> fewer than 4 kickoff hours
            with self.subTest(hrs=hrs):
                with self.assertRaisesRegex(R.Fail, "FORECAST_HOUR_MISSING"):
                    R.weather_values(_om_payload(hours=hrs), KO)

    def test_open_meteo_malformed_structure_fails_closed(self):
        for bad in (None, {}, {"hourly": None}, {"hourly": {"time": []}}):
            with self.subTest(bad=repr(bad)):
                with self.assertRaises(R.Fail):
                    R.weather_values(bad, KO)

    def test_open_meteo_null_bool_nan_inf_negative_values_fail_closed(self):
        for field in ("wind_speed_10m", "precipitation", "snowfall"):
            for bad_val in (None, True, False, float("nan"), float("inf"), float("-inf"), -1.0, "10"):
                with self.subTest(field=field, bad_val=repr(bad_val)):
                    p = _om_payload(hours=6)
                    p["hourly"][field][2] = bad_val
                    with self.assertRaises(R.Fail):
                        R.weather_values(p, KO)

    def test_open_meteo_short_series_fails_closed(self):
        p = _om_payload(hours=6)
        p["hourly"]["wind_speed_10m"] = [5.0, 5.0]
        with self.assertRaises(R.Fail):
            R.weather_values(p, KO)

    def test_nws_nan_inf_negative_values_fail_closed(self):
        for bad_val in (float("nan"), float("inf"), float("-inf"), -0.5, True):
            with self.subTest(bad_val=repr(bad_val)):
                g = _nws_grid(
                    wind_vals=[{"validTime": "2026-12-26T18:00:00+00:00/PT8H", "value": bad_val}]
                )
                with self.assertRaises(R.Fail):
                    R.nws_values(g, KO)

    def test_nws_overlapping_intervals_cannot_mask_uncovered_hour(self):
        # Window for precip is 19:00..23:00 (4h). Two duplicate 19:00..21:00 blocks sum to 4h
        # of overlap if summed naively, while 21:00..23:00 is completely uncovered!
        g = _nws_grid(
            qpf_vals=[
                {"validTime": "2026-12-26T19:00:00+00:00/PT2H", "value": 1.0},
                {"validTime": "2026-12-26T19:00:00+00:00/PT2H", "value": 1.0},
            ]
        )
        with self.assertRaisesRegex(R.Fail, "FORECAST_HOUR_MISSING"):
            R.nws_values(g, KO)

    def test_live_weather_falls_back_to_nws_when_open_meteo_truncated(self):
        raw, receipts = {}, []
        pts_url = R.nws_points_url(33.755, -84.400)
        grid_url = "https://api.weather.gov/gridpoints/FFC/50,86"
        docs = {
            pts_url: json.dumps({"properties": {"forecastGridData": grid_url}}).encode(),
            grid_url: json.dumps(_nws_grid()).encode(),
        }
        w = R.live_weather(
            33.755, -84.400, KO, 999, raw, receipts,
            om_get=lambda _u: json.dumps(_om_payload(hours=4)).encode(),
            nws_get=lambda u: docs[u],
        )
        self.assertEqual(w["source"], "api.weather.gov")
        self.assertEqual(w["windSpeed"], 10.0)


class HostilePaperCardSettlement(unittest.TestCase):
    def test_unknown_market_refused_never_falls_back_to_total(self):
        for mkt in ("TEAM_TOTAL", "ALT_SPREAD", "1H_SPREAD", "PROP", "", None):
            with self.subTest(mkt=repr(mkt)):
                with self.assertRaisesRegex(G.GradeRefused, "MARKET_UNSUPPORTED"):
                    G.side_results({"market": mkt, "line": 45.5}, margin=3, total=49)

    def test_tied_final_refused_never_awards_away_ml_win(self):
        with self.assertRaisesRegex(G.GradeRefused, "FINAL_TIED"):
            G.side_results({"market": "ML", "line": None}, margin=0, total=0)

    def test_postponed_or_cancelled_final_refused(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            lp = td / "ledger.jsonl"
            cards_dir = td / "cards"
            cards_dir.mkdir(mode=0o700); os.chmod(cards_dir, 0o700)
            card = {
                "frozen_utc": "2026-12-26T18:00:00Z",
                "games": [{
                    "cfbd_game_id": 401,
                    "home_team_id": 10,
                    "away_team_id": 20,
                    "kickoff_utc": "2026-12-26T20:00:00Z",
                    "neutralSite": True,
                    "status": "OK",
                    "reasons": [],
                    "market_status": "OK",
                    "quotes": [{"quote_id": "q1", "book": "DK", "market": "ML", "line": None}],
                }],
            }
            cpath = cards_dir / "card.json"
            raw_card = json.dumps(card).encode()
            cpath.write_bytes(raw_card)
            import hashlib
            csha = "sha256:" + hashlib.sha256(raw_card).hexdigest()
            ledger.append(lp, {"type": "CARD_FROZEN", "card_sha256": csha, "card_file": "card.json"},
                          now=dt.datetime(2026, 12, 26, 18, 5, tzinfo=dt.timezone.utc))

            for bad_final in (
                {"id": 401, "completed": True, "status": "postponed", "homeId": 10, "awayId": 20, "homePoints": 0, "awayPoints": 0},
                {"id": 401, "completed": True, "status": "cancelled", "homeId": 10, "awayId": 20, "homePoints": 7, "awayPoints": 7},
                {"id": 401, "completed": True, "homeId": 10, "awayId": 20, "homePoints": 21, "awayPoints": 21},
            ):
                with self.subTest(bad_final=bad_final):
                    fraw = json.dumps([bad_final]).encode()
                    frec = {
                        "provider": "cfbd",
                        "sha256": "sha256:" + hashlib.sha256(fraw).hexdigest(),
                        "captured_utc": "2026-12-27T02:00:00Z",
                    }
                    with self.assertRaises(G.GradeRefused):
                        G.grade(lp, cards_dir, fraw, frec, now=dt.datetime(2026, 12, 27, 2, 1, tzinfo=dt.timezone.utc))


class HostileRunItSettlement(unittest.TestCase):
    def _game(self, **kw):
        base = {
            "id": 9001,
            "completed": True,
            "neutralSite": True,
            "homeTeam": "Texas",
            "awayTeam": "Georgia",
            "homePoints": 35,
            "awayPoints": 28,
            "homeLineScores": [7, 7, 7, 7, 7],
            "awayLineScores": [7, 7, 7, 7, 0],
        }
        base.update(kw)
        return base

    def test_invalid_american_odds_fail_closed(self):
        for bad in (None, 0, -50, 50, -99, 99, "", "abc", True, False, float("nan"), float("inf")):
            with self.subTest(bad=repr(bad)):
                with self.assertRaises(ValueError):
                    RG.dec(bad)

    def test_malformed_pick_and_line_fail_closed(self):
        g = self._game()
        res, why = RG.result({"market": "Spread", "pick": "TexasNoLine"}, g, {})
        self.assertIsNone(res)
        self.assertEqual(why, "PICK_UNPARSED")

        res, why = RG.result({"market": "Spread", "pick": "Texas notanumber"}, g, {})
        self.assertIsNone(res)
        self.assertEqual(why, "LINE_INVALID")

        for bad_line in (None, "", "abc", float("nan"), float("inf"), True):
            with self.subTest(bad_line=repr(bad_line)):
                res, why = RG.result({"market": "Total", "pick": "Over 55.5", "line": bad_line}, g, {})
                self.assertIsNone(res)
                self.assertEqual(why, "LINE_INVALID")

    def test_invalid_scores_and_half_scores_fail_closed(self):
        for bad_pts in (-3, True, False, float("nan"), float("inf")):
            with self.subTest(bad_pts=repr(bad_pts)):
                res, why = RG.result({"market": "ML", "pick": "Texas"}, self._game(homePoints=bad_pts), {})
                self.assertIsNone(res)
                self.assertEqual(why, "SCORE_INVALID")

        for bad_ls in ([7, None, 0, 0], [-7, 14, 0, 0], [True, 7, 0, 0]):
            with self.subTest(bad_ls=repr(bad_ls)):
                res, why = RG.result(
                    {"market": "1H Total", "pick": "Over 24.5", "line": 24.5},
                    self._game(homeLineScores=bad_ls),
                    {},
                )
                self.assertIsNone(res)
                self.assertEqual(why, "NO_HALF_SCORES")

    def test_postponed_cancelled_suspended_game_not_graded(self):
        for st in ("postponed", "cancelled", "canceled", "suspended", "abandoned"):
            with self.subTest(status=st):
                res, why = RG.result({"market": "ML", "pick": "Texas"}, self._game(status=st), {})
                self.assertIsNone(res)
                self.assertEqual(why, "GAME_POSTPONED_OR_CANCELLED")

    def test_overtime_full_game_includes_ot_while_1h_excludes_ot(self):
        g = self._game()  # Q1-Q4 tied 28-28, OT 7-0 -> Final 35-28 (total 63), 1H 14-14 (total 28)
        self.assertEqual(RG.result({"market": "ML", "pick": "Texas"}, g, {}), ("W", None))
        self.assertEqual(RG.result({"market": "Spread", "pick": "Texas -7"}, g, {}), ("P", None))
        self.assertEqual(RG.result({"market": "Alt Spread", "pick": "Texas -6.5"}, g, {}), ("W", None))
        self.assertEqual(RG.result({"market": "Alt Total", "pick": "Over 63", "line": 63.0}, g, {}), ("P", None))
        self.assertEqual(RG.result({"market": "Total", "pick": "Over 60.5", "line": 60.5}, g, {}), ("W", None))
        self.assertEqual(RG.result({"market": "1H Spread", "pick": "Texas -0.5"}, g, {}), ("L", None))
        self.assertEqual(RG.result({"market": "1H Total", "pick": "Under 28.5", "line": 28.5}, g, {}), ("W", None))

    def test_grade_records_invalid_odds_as_ungraded_without_crashing(self):
        with tempfile.TemporaryDirectory() as td:
            lp = Path(td) / "ledger.jsonl"
            ledger.append(
                lp,
                {
                    "type": "CARD_FROZEN",
                    "source": "cfb_run_it",
                    "card_sha256": "sha256:abc",
                    "rows": [
                        {
                            "cfbd_game_id": 9001,
                            "market": "ML",
                            "pick": "Texas",
                            "line": None,
                            "odds": None,
                            "p_model": 0.6,
                            "p_market": 0.55,
                            "p_blend": 0.58,
                        },
                        {
                            "cfbd_game_id": 9001,
                            "market": "Spread",
                            "pick": "Texas -6.5",
                            "line": -6.5,
                            "odds": -110,
                            "p_model": 0.56,
                            "p_market": 0.52,
                            "p_blend": 0.54,
                        },
                    ],
                },
                now=dt.datetime(2026, 12, 26, 18, 0, tzinfo=dt.timezone.utc),
            )
            census = RG.grade(
                lp, [self._game(startDate="2026-12-26T20:00:00.000Z")], [], [],
                now=dt.datetime(2026, 12, 27, 2, 0, tzinfo=dt.timezone.utc),
                second_source=_espn_final(35, 28),
            )
            self.assertEqual(census.get("held:INVALID_ODDS"), 1)
            self.assertEqual(census.get("graded"), 1)


if __name__ == "__main__":
    unittest.main()
