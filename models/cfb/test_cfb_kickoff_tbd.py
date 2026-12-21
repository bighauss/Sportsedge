"""CFBD startTimeTBD: a placeholder kickoff never drives a CFB card. PAPER / 0u.

CFBD's /games schema types startTimeTBD as a non-null boolean. When it is True, startDate is a
placeholder, so the line-vintage, kicked-off and forecast-window checks would run on a made-up
time. Bowls are the games most often posted this way. Synthetic teams and odds only.
"""
import copy
import datetime as dt
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cfb_dk_csv_intake as C  # noqa: E402
import cfb_run_it as R  # noqa: E402
import test_cfb_run_it as TR  # noqa: E402  existing synthetic fixture
from test_cfb_dk_csv_intake import GAMES, row  # noqa: E402

NOW = dt.datetime.fromisoformat("2026-11-21T17:00:00+00:00")
LABEL = "UCLA @ Michigan"


def run(tbd, weather_calls=None):
    fx = TR.fixture()
    for g in fx["games"]:
        if g["homeTeam"] == "Michigan":
            if tbd == "absent":
                g.pop("startTimeTBD", None)
            else:
                g["startTimeTBD"] = tbd

    def weather(lat, lon, kickoff_utc, game_id):
        if weather_calls is not None:
            weather_calls.append(game_id)
        return fx["_weather"]

    return R.run(copy.deepcopy(TR.INTAKE), copy.deepcopy(fx), NOW, weather)


def michigan(out):
    """Projections for the game under test (run() returns card, projections, withheld, ctx)."""
    return [p for p in out[1] if p["home"] == "Michigan"]


def reasons(out):
    return [why for label, why in out[2] if label == LABEL]


class Runner(unittest.TestCase):
    def test_confirmed_kickoff_is_priced(self):
        out = run(False)
        self.assertTrue(michigan(out))
        self.assertFalse([w for w in reasons(out) if "KICKOFF_TIME_TBD" in w])

    def test_absent_flag_keeps_existing_behaviour(self):
        # fixtures and stored snapshots written before the flag was read stay comparable
        a, b = run("absent"), run(False)
        self.assertEqual([r["pick"] for r in a[0]], [r["pick"] for r in b[0]])
        self.assertEqual([p["total"] for p in michigan(a)], [p["total"] for p in michigan(b)])

    def test_tbd_kickoff_is_withheld_before_any_forecast(self):
        calls = []
        out = run(True, calls)
        self.assertEqual(michigan(out), [])
        self.assertIn("KICKOFF_TIME_TBD: CFBD has no confirmed kickoff time", reasons(out))
        self.assertNotIn(1, calls)  # no forecast fetched for a made-up kickoff hour

    def test_tbd_game_leaves_other_games_alone(self):
        base, tbd = run(False), run(True)
        others = lambda o: sorted(w for w in o[2] if w[0] != LABEL)  # noqa: E731
        self.assertEqual(others(base), others(tbd))
        self.assertEqual([r for r in tbd[0] if r["game"] == LABEL], [])

    def test_unreadable_flag_fails_closed(self):
        for bad in ("false", "true", 0, 1, None):
            with self.subTest(flag=bad):
                out = run(bad)
                self.assertEqual(michigan(out), [])
                self.assertIn("KICKOFF_TIME_TBD: CFBD startTimeTBD is not a boolean", reasons(out))

    def test_helper(self):
        self.assertIsNone(R.kickoff_tbd({}))
        self.assertIsNone(R.kickoff_tbd({"startTimeTBD": False}))
        self.assertTrue(R.kickoff_tbd({"startTimeTBD": True}).startswith("KICKOFF_TIME_TBD"))


class Intake(unittest.TestCase):
    def rows(self):
        return [row("Alpha @ Beta", "Spread", "-3.5", "-110", "-110"),
                row("Gamma @ Miami", "Spread", "2.5", "-105", "-115")]

    def games(self, flag):
        gs = copy.deepcopy(GAMES)
        gs[0]["startTimeTBD"] = flag
        return gs

    def test_tbd_game_reported_and_left_out(self):
        lines, rep = C.convert(self.rows(), self.games(True), "2026-12-12")
        self.assertEqual([(L["awayTeam"], L["homeTeam"]) for L in lines], [("Gamma", "Miami")])
        self.assertIn(("Alpha @ Beta", "KICKOFF_TIME_TBD"), rep)

    def test_unreadable_flag_left_out(self):
        for bad in ("false", 0, 1, None):
            with self.subTest(flag=bad):
                lines, rep = C.convert(self.rows(), self.games(bad), "2026-12-12")
                self.assertIn(("Alpha @ Beta", "KICKOFF_TIME_TBD"), rep)

    def test_confirmed_or_absent_flag_converts(self):
        for flag in (False, "absent"):
            with self.subTest(flag=flag):
                gs = copy.deepcopy(GAMES)
                if flag != "absent":
                    gs[0]["startTimeTBD"] = flag
                lines, rep = C.convert(self.rows(), gs, "2026-12-12")
                self.assertEqual(len(lines), 2)
                self.assertNotIn(("Alpha @ Beta", "KICKOFF_TIME_TBD"), rep)


if __name__ == "__main__":
    unittest.main()
