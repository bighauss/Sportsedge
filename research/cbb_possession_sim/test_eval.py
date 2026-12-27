"""Synthetic schedule, prices and box rows only: no provider rows and no real DraftKings price."""
import os
import sys
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
import ablate_game as AB  # noqa: E402
import board as BO  # noqa: E402
import dk as DK  # noqa: E402
import evaluate_game as EG  # noqa: E402
import run_players as RP  # noqa: E402
import test_sim as T  # noqa: E402
import matchup as MU  # noqa: E402
import sim as S  # noqa: E402

SCHED = pd.DataFrame([{"game_id": 1, "home_id": 10, "away_id": 20, "home_location": "Duke", "away_location": "Kansas",
                       "start_date": "2026-12-10T00:00Z", "neutral_site": False},
                      {"game_id": 2, "home_id": 30, "away_id": 40, "home_location": "Purdue", "away_location": "Iowa",
                       "start_date": "2026-12-10T01:00Z", "neutral_site": True}])


def row(**kw):
    return {"sport": "CBB", "book": "DK", "game": "Kansas @ 4 Duke", "player": "", "team": "", "market": "Spread", "raw_market": "",
            "period": "FG", "line": -3.5, "price_a": -110., "price_b": -110., "capture_utc": "2026-12-09T15:00:00+00:00", "headed": True, "source_file": "a.csv", **kw}


class Join(unittest.TestCase):
    def join(self, *rows):
        return DK.join(pd.DataFrame(rows), SCHED)

    def test_last_capture_before_tip_wins_and_late_rows_are_refused(self):
        d, why = self.join(row(), row(line=-4.5, capture_utc="2026-12-09T22:00:00+00:00"),
                           row(line=-9.5, capture_utc="2026-12-10T00:30:00+00:00"))
        self.assertEqual(d.line.tolist(), [-4.5])
        self.assertIn("NO_SINGLE_GAME_AFTER_CAPTURE", why)

    def test_side_a_is_turned_to_the_schedules_home_team(self):
        d, _ = self.join(row(game="Purdue @ Iowa", line=2.5, price_a=105., price_b=-125.),
                         row(game="Purdue @ Iowa", market="Team Total", team="Iowa", line=70.5),
                         row(game="Purdue @ Iowa", market="Total", line=141.5, price_a=-105.))
        s = d.set_index("market")
        self.assertEqual((s.line["Spread"], s.price_a["Spread"], s.price_b["Spread"]), (-2.5, -125., 105.))
        self.assertEqual(s.subject["Team Total"], "AWAY")
        self.assertEqual((s.line["Total"], s.price_a["Total"]), (141.5, -105.))

    def test_a_file_that_lists_the_away_team_first_is_turned_round(self):
        tt = [row(market="Team Total", team=t, line=x) for t, x in (("Duke", 80.5), ("Kansas", 74.5))]
        d, _ = self.join(row(line=6.5, price_a=-105., price_b=-115.), *tt)
        s = d[d.market == "Spread"].iloc[0]
        self.assertEqual((s.line, s.price_a, s.price_b), (-6.5, -115., -105.))
        self.assertEqual(d[d.market == "Team Total"].set_index("subject").line.to_dict(), {"HOME": 80.5, "AWAY": 74.5})
        d, _ = self.join(row(line=-6.5), *tt)
        self.assertEqual(d[d.market == "Spread"].line.tolist(), [-6.5])

    def test_a_football_total_drops_the_game(self):
        d, _ = self.join(row(), row(market="Total", line=46.5))
        self.assertEqual(len(d), 0)

    def test_no_vig(self):
        self.assertAlmostEqual(float(DK.no_vig(pd.DataFrame([row(price_a=-120., price_b=100.)]))[0]), .5217, places=4)


class Board(unittest.TestCase):
    def test_actual_result_of_every_team_market(self):
        g = pd.DataFrame([{"game_id": 1, "home_score": 80, "away_score": 75, "home_1h": 30, "away_1h": 40}])
        spec = [("Moneyline", "FG", "", np.nan, 5), ("Spread", "FG", "", -6.5, -1.5), ("Total", "1H", "", 68.5, 1.5),
                ("Team Total", "FG", "AWAY", 74.5, .5), ("Alt Spread", "1H", "", 10, 0)]
        d = pd.DataFrame([{"game_id": 1, "market": m, "period": p, "subject": s, "line": x, "played": np.nan} for m, p, s, x, _ in spec])
        self.assertEqual(BO.actual(d, g, None).tolist(), [x[-1] for x in spec])

    def test_rows_price_through_the_shared_board(self):
        o = S.simulate(T.rates(), np.ones(1), T.const(), 4000, 1)
        jd = MU.to_joint(o, 0, event_id="1", seed=1, model_version="t", asof_utc="2026-01-01T00:00:00Z", inputs_sha256="0" * 64)
        d = pd.DataFrame([{"game_id": 1, "market": m, "period": p, "subject": s, "line": x, "price_a": -110., "price_b": -110.}
                          for m, p, s, x in (("Moneyline", "FG", "", np.nan), ("Spread", "1H", "", 3.5), ("Alt Total", "FG", "", 140.),
                                             ("Team Total", "1H", "HOME", 30.5), ("Alt Team Total", "FG", "AWAY", 70.5))])
        p, c = BO.price_rows(d, {"1": jd})
        self.assertEqual(c["PRICED"], 5)
        tot = jd.col("HOME", "POINTS") + jd.col("AWAY", "POINTS")
        self.assertAlmostEqual(p[2], (tot > 140).mean() / (tot != 140).mean(), places=9)


class Eval(unittest.TestCase):
    def test_cluster_bootstrap_sees_a_constant_gain(self):
        r = EG.boot(np.r_[np.full(50, -.1), np.full(50, -.2)], np.repeat(np.arange(10), 10), 200)
        self.assertAlmostEqual(r["mean"], -.15)
        self.assertLess(r["ci95"][1], 0)
        self.assertLess(r["p"], .001)

    def test_negative_binomial_cdf(self):
        x = np.random.default_rng(0).negative_binomial(3, 3 / (3 + 7.), 200000)
        self.assertAlmostEqual(float(RP.nb_cdf([7.], 3, [5])[0]), float((x <= 5).mean()), delta=.005)

    def test_rest_classes(self):
        g = pd.DataFrame({"season": 2025, "game_id": [1, 2, 3], "date": pd.to_datetime(["2024-11-05", "2024-11-06", "2024-11-11"]),
                          "home_id": [1, 1, 2], "away_id": [2, 3, 1]})
        h, a = AB.rest_columns(g)
        self.assertEqual(h.tolist(), [[0, 0, 1], [1, 0, 0], [0, 1, 0]])       # season opener, next day, six days
        self.assertEqual(a.tolist(), [[0, 0, 1], [0, 0, 1], [0, 1, 0]])


if __name__ == "__main__":
    unittest.main()
