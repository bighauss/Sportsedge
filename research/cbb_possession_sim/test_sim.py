"""Synthetic constants and games only: no provider rows, no fitted parameters."""
import copy
import os
import sys
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
import matchup as MU  # noqa: E402
import players as P  # noqa: E402
import ratings as R  # noqa: E402
import score as SC  # noqa: E402
import sim as S  # noqa: E402
from sportsedge.sim import Leg  # noqa: E402

RATES = {"tov": .16, "rim_share": .36, "three_share": .38, "rim_pct": .59, "mid_pct": .39, "three_pct": .34,
         "oreb": .29, "dfoul": .18, "ft_pct": .72}


def const():
    q = np.linspace(4, 30, 64)
    cells = S.N_T * S.N_M
    dur = [(np.minimum(q / 45, 1) if S.T_EDGES[i // S.N_M] <= S.FRACTION_BELOW else q).tolist() for i in range(cells)]
    return {"mean": {"dfoul": .18}, "first": {"tov": 0., "three": 0., "rim": 0., "trip": .07},
            "second": {"tov": -.3, "three": -.4, "rim": .5, "trip": .09},
            "after": {k: {"stop": 0., "score": 0.} for k in ("tov", "rim", "make")},
            "common_foul": {"none": .09, "bonus": .10}, "three_shot_foul": .04,
            "and_one": {"rim": .10, "mid": .05, "three": .01}, "oreb_by_miss": {"rim": .3, "mid": -.1, "three": -.1, "ft": -1.},
            "dur_first": [dur, dur], "dur_second": [dur[i * S.N_M] for i in range(S.N_T)],
            "cell": {k: [0.] * cells for k in ("foul", "tov", "three", "make2", "make3")},
            "sd": {"tempo": .03, "foul": .1}, "chase": 0., "half_foul": [1., 1.], "half_tov": [0., 0.], "half_make": [0., 0.]}


def rates(G=1, **kw):
    return {k: np.full((G, 2), kw.get(k, v)) for k, v in RATES.items()}


def margins(o):
    p = o["PTS"][0].astype(int)
    return p[:, 0, :2].sum(1) - p[:, 1, :2].sum(1), p


class Sim(unittest.TestCase):
    def test_every_point_is_accounted_for_and_overtime_only_after_a_tie(self):
        o = S.simulate(rates(2), np.ones(2), const(), 3000, 1)
        pts = o["PTS"].astype(int).sum(3)
        self.assertTrue((pts == 2 * o["FG2M"] + 3 * o["FG3M"] + o["FTM"]).all())
        self.assertTrue((pts[..., 0] != pts[..., 1]).all())
        reg = o["PTS"][..., :2].astype(int).sum(3)
        self.assertTrue(((reg[..., 0] == reg[..., 1]) == (o["N_OT"] > 0)).all())
        self.assertTrue((o["PTS"][..., 2][o["N_OT"] == 0] == 0).all())
        for m, a in (("FG2M", "FG2A"), ("FG3M", "FG3A"), ("FTM", "FTA")):
            self.assertTrue((o[m] <= o[a]).all())
        self.assertTrue((o["HALF"]["FTA"] <= o["FTA"]).all())
        self.assertGreater((o["N_OT"] > 0).mean(), .02)

    def test_same_seed_same_draws(self):
        a, b, c = (S.simulate(rates(), np.ones(1), const(), 500, s) for s in (4, 4, 5))
        self.assertTrue((a["PTS"] == b["PTS"]).all())
        self.assertFalse((a["PTS"] == c["PTS"]).all())

    def test_seventh_foul_is_one_and_one_and_tenth_is_two_shots(self):
        c = const()
        c["common_foul"] = {"none": 1., "bonus": 1.}                    # a common foul every chance
        c["sd"]["foul"] = 0.
        for k in ("first", "second"):
            c[k]["trip"] = 0.
        c["and_one"] = dict.fromkeys(c["and_one"], 0.)
        c["oreb_by_miss"] = dict.fromkeys(c["oreb_by_miss"], -30.)
        o = S.simulate(rates(ft_pct=1e-9), np.ones(1), c, 400, 2)       # nobody ever makes one
        h, poss = o["HALF"], o["HALF"]["POSS"]
        # possessions 7, 8, 9 give one attempt each, every later one two
        self.assertTrue((h["FTA"] == np.where(poss > 9, 3 + 2 * (poss - 9), np.clip(poss - 6, 0, 3))).all())

    def test_chase_pulls_the_margin_in_and_leaves_its_mean(self):
        c = const()
        kw = dict(shift=np.array([[.15, -.15]]))
        m0, p0 = margins(S.simulate(rates(), np.ones(1), c, 12000, 3, exp_margin=np.array([9.]), **kw))
        c2 = copy.deepcopy(c)
        c2["chase"] = .01
        m1, _ = margins(S.simulate(rates(), np.ones(1), c2, 12000, 3, exp_margin=np.array([m0.mean()]), **kw))
        self.assertLess(m1.std(), m0.std() - 1)
        self.assertLess(abs(m1.mean() - m0.mean()), .5)

    def test_shared_and_opposite_make_shifts(self):
        base = S.simulate(rates(), np.ones(1), const(), 8000, 3)["PTS"][0].astype(int).sum(2)
        both = S.simulate(rates(), np.ones(1), const(), 8000, 3, sd_common=np.array([.3]))["PTS"][0].astype(int).sum(2)
        edge = S.simulate(rates(), np.ones(1), const(), 8000, 3, sd_edge=np.array([.3]))["PTS"][0].astype(int).sum(2)
        r = [np.corrcoef(x.T)[0, 1] for x in (edge, base, both)]
        self.assertLess(r[0], r[1])
        self.assertLess(r[1], r[2])

    def test_shift_hits_the_target_and_the_contract_reconciles(self):
        r = MU.clip_rates(rates(3))
        target = np.array([[1.10, .95], [1.0, 1.0], [.9, 1.15]])
        s = MU.solve_shift(r, const(), target)
        self.assertTrue(np.allclose(MU.analytic_ppp(r, const(), s), target, atol=1e-4))
        o = S.simulate(r, np.ones(3), const(), 2000, 1, shift=s)
        jd = MU.to_joint(o, 2, event_id="E", seed=1, model_version="t", asof_utc="2026-01-01T00:00:00Z", inputs_sha256="0" * 64)
        for t in ("HOME", "AWAY"):
            jd.reconcile((t, "POINTS", "FG"), [(t, "POINTS", "1H"), (t, "POINTS", "2H")])
        self.assertLess(jd.price(Leg("ML", "HOME"))["p_win"], .3)
        two = jd.joint([Leg("ML", "AWAY"), Leg("SPREAD", "AWAY", -5.5)])
        self.assertGreater(two["p_all_win"], two["p_independent"])

    def test_spread_of_a_group(self):
        cal = {"gp_edges": [0, 3], "var_common": [.04, .01], "var_edge": [.09, 0.], "var_common_mismatch": 0.,
               "var_edge_mismatch": .01}
        c, e = MU.spread(cal, np.array([2, 3, 9]), np.array([0., -16., 5.]))
        self.assertTrue(np.allclose(c, [.2, .1, .1]))
        self.assertTrue(np.allclose(e, [.3, .2, 0.]))


class Players(unittest.TestCase):
    PAR = {"min_b": [0, 1, 0, 0, 0], "cv_edges": [0, 5, 10, 15, 20, 25, 30, 41], "cv": [.8, .6, .5, .4, .3, .2, .15],
           "min_scale": 1., "blowout": .01, "other_min": 6., "sd_use": .2, "sd_shot": .1, "sd_ft": .3, "sd_reb": .2, "sd_ast": .2,
           "credit": {"OREB": .9, "DREB": .95}, "league": dict(fg2=.09, fg3=.037, ftm=.063, oreb=.045, dreb=.115, ast=.065)}

    def lines(self, active=None, n=4000):
        o = S.simulate(rates(), np.ones(1), const(), n, 1)
        team = {k: o[k][0, :, 0] for k in ("FG2M", "FG3M", "FTM", "OREB", "DREB")}
        fin = o["PTS"][0].astype(int).sum(2)
        mu = np.array([34, 32, 30, 27, 25, 18, 14, 10, 6.])
        r = np.tile([self.PAR["league"][k] for k in P.ALLOC], (9, 1))
        r[0, :3] *= 1.6
        x = P.allocate(team, mu, np.ones(9) if active is None else active, r, fin[:, 0] - fin[:, 1], o["N_OT"][0], self.PAR,
                       np.random.default_rng(3))
        return o, team, x, mu

    def test_players_and_other_sum_to_the_team_in_every_draw(self):
        o, team, x, _ = self.lines()
        jd = MU.to_joint(o, 0, event_id="E", seed=1, model_version="t", asof_utc="2026-01-01T00:00:00Z", inputs_sha256="0" * 64)
        P.add_to_joint(jd, "HOME", range(9), x)
        self.assertTrue((x["POINTS"].sum(0) == o["PTS"][0].astype(int).sum(2)[:, 0]).all())
        self.assertTrue((x["REBOUNDS"].sum(0) <= team["OREB"] + team["DREB"]).all())
        self.assertTrue((x["ASSISTS"].sum(0) <= team["FG2M"] + team["FG3M"]).all())
        self.assertTrue(np.allclose(x["MIN"].sum(0), 200 + 25 * o["N_OT"][0]))
        # a star's points and the team's points move together
        over = jd.joint([Leg("OU", "OVER", 17.5, subject="0"), Leg("TEAM_TOTAL", "OVER", 73.5, subject="HOME")])
        self.assertGreater(over["p_all_win"], over["p_independent"])

    def test_a_missing_teammate_raises_the_others(self):
        _, _, full, _ = self.lines()
        act = np.ones(9)
        act[0] = 0
        _, _, less, _ = self.lines(act)
        self.assertEqual(less["POINTS"][0].sum(), 0)
        self.assertGreater(less["POINTS"][1].mean(), full["POINTS"][1].mean() + .5)

    def test_starters_lose_minutes_in_one_sided_games(self):
        mu, rng = np.array([33., 33, 33, 30, 28, 16, 12, 8, 5]), np.random.default_rng(1)
        m = P.minutes_draws(mu, np.ones(9), np.repeat([0, 35], 4000), np.zeros(8000, int), self.PAR, rng)
        self.assertLess(m[0, 4000:].mean(), m[0, :4000].mean() - 2)
        self.assertGreater(m[8, 4000:].mean(), m[8, :4000].mean())

    def test_features_use_earlier_games_only(self):
        rng = np.random.default_rng(0)
        r = pd.DataFrame([{"game_id": g, "season": 2025, "date": pd.Timestamp("2024-11-05") + pd.Timedelta(days=g), "team_id": 1, "athlete_id": a,
                           "starter": a < 3, "minutes": 20. + a, "min40": 20. + a, "played": 1., **{k: float(rng.integers(0, 6)) for k in P.ALLOC}}
                          for g in range(8) for a in range(5)])
        f, _ = P.features(r, **P.FEATURES, league=self.PAR["league"])
        z = r.copy()
        z.loc[z.game_id >= 5, list(P.ALLOC) + ["min40"]] += 9
        h, _ = P.features(z, **P.FEATURES, league=self.PAR["league"])
        c = ["min_slow", "min_fast", "p_play", "r_fg2", "r_ast"]
        self.assertTrue(np.array_equal(f.loc[r.game_id <= 5, c].to_numpy(), h.loc[r.game_id <= 5, c].to_numpy(), equal_nan=True))
        self.assertFalse(np.allclose(f.loc[r.game_id == 6, c].to_numpy(), h.loc[r.game_id == 6, c].to_numpy()))


class Ratings(unittest.TestCase):
    def rows(self, seed=0):
        rng = np.random.default_rng(seed)
        out = []
        for d in range(40):
            a, b = rng.choice(np.arange(1, 9), 2, replace=False)
            for o, f, s in ((a, b, -.5), (b, a, .5)):
                out.append((2025, pd.Timestamp("2024-11-05") + pd.Timedelta(days=d // 2), o, f, s,
                            1 + .02 * o - .01 * f + .03 * s + rng.normal(0, .01), 70.))
        return pd.DataFrame(out, columns=["season", "date", "off", "def", "site", "y", "w"])

    def test_predictions_never_see_the_same_or_a_later_day(self):
        r, start = self.rows(), {"level": 1., "edge": 0., "off": {}, "def": {}}
        p, _ = R.walk(r, "y", "w", R.Ridge(50, 50), start=start)
        cut = r.date.unique()[10]
        z = r.copy()
        z.loc[z.date >= cut, "y"] += 5
        q, _ = R.walk(z, "y", "w", R.Ridge(50, 50), start=start)
        before = (r.date <= cut).to_numpy()
        self.assertTrue(np.array_equal(p[before], q[before]))
        self.assertFalse(np.allclose(p[~before], q[~before]))

    def test_strong_offense_is_found(self):
        _, f = R.walk(self.rows(), "y", "w", R.Ridge(5, 5, lam_edge=5))
        o = f[2025]["off"]
        self.assertGreater(o[8], o[1])
        self.assertGreater(f[2025]["edge"], 0)


class Score(unittest.TestCase):
    def test_crps_of_draws_matches_the_normal_formula(self):
        x = np.random.default_rng(0).normal(3, 10, (1, 40000))
        z = (12 - 3) / 10
        want = 10 * (z * (2 * SC.phi(z) - 1) + 2 * np.exp(-z * z / 2) / np.sqrt(2 * np.pi) - 1 / np.sqrt(np.pi))
        self.assertAlmostEqual(float(SC.crps_draws(x, np.array([12.]))[0]), float(want), delta=.08)


if __name__ == "__main__":
    unittest.main()
