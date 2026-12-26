"""Unit tests for v2.py (synthetic data only)."""
import copy
import sys
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import features as F  # noqa: E402
import evaluate as E  # noqa: E402
import v2  # noqa: E402
import test_features as TF  # noqa: E402
play, season_plays = TF.play, TF.season_plays


def synth_games():
    return TF.ModelTests.games(None)


def synth_feats(games, seed=3):
    rng = np.random.default_rng(seed)
    out = {}
    for g in games:
        for t in (g["home_team"], g["away_team"]):
            out[(g["game_id"], t)] = {sd: {st: float(rng.normal()) for st in F.ALL_STATS} for sd in ("off", "def")}
    return out


class V2ModelTests(unittest.TestCase):
    def setUp(self):
        self.games = synth_games

    def test_level_terms_reproduce_v1_model(self):
        g1, g2 = self.games(), self.games()
        feats = synth_feats(g1)
        fams = ["EDSR", "PROE", "EXPL", "RZ"]
        a = E.walk_forward(g1, lambda: v2.TermModel(E.R2_CFG, feats, v2.terms_for(fams, "level")), 2022, 2022)
        b = E.walk_forward(g2, lambda: E.PBPModel(E.R2_CFG, feats, fams), 2022, 2022)
        for (_, pa), (_, pb) in zip(a, b):
            self.assertAlmostEqual(pa["home"], pb["home"], places=8)

    def test_huge_term_ridge_reduces_to_r2(self):
        g1, g2 = self.games(), self.games()
        feats = synth_feats(g1)
        a = E.walk_forward(g1, lambda: v2.TermModel(E.R2_CFG, feats, v2.OFFENSE_TERMS["OFF3_composite"], 1e12),
                           2022, 2022)
        b = E.G.walk_forward(g2, E.R2_CFG, 2022, 2022)
        for (_, pa), (_, pb) in zip(a, b):
            self.assertAlmostEqual(pa["home"], pb["home"], places=6)

    def test_matchup_terms_shape(self):
        t = v2.terms_for(["EDSR", "EXPL"], "matchup")
        self.assertEqual(t, [[("ed_sr", "off", "team"), ("ed_sr", "def", "opp")],
                             [("expl_rush", "off", "team"), ("expl_rush", "def", "opp")],
                             [("expl_pass", "off", "team"), ("expl_pass", "def", "opp")]])


class ModelFreeStatTests(unittest.TestCase):
    def test_yards_success_and_neutral_pass(self):
        p = [play("g", "2022-09-11", "A", "B", down=1, ydstogo=10, yards_gained=4.0, score_differential=0, qtr=1),
             play("g", "2022-09-11", "A", "B", down=2, ydstogo=10, yards_gained=5.0, score_differential=-3, qtr=2,
                  **{"pass": 1, "rush": 0, "play_type": "pass"}),
             play("g", "2022-09-11", "A", "B", down=1, ydstogo=10, yards_gained=9.0, score_differential=14, qtr=4)]
        c = F.team_game_counts(p)[("g", "A")]["off"]
        self.assertEqual((c["edy_n"], c["edy_succ"]), (3, 2))   # 4>=4 yes, 5>=6 no, 9>=4 yes
        self.assertEqual((c["npr_n"], c["npr_pass"]), (2, 1))   # third play not neutral

    def test_model_free_leakage(self):
        plays = [dict(r, ydstogo=10, score_differential=0, qtr=1) for r in season_plays()]
        base = F.rolling_features(F.team_game_counts(plays), stats=F.ALL_STATS)
        tam = copy.deepcopy(plays)
        for r in tam:
            if r["game_id"] == "g2":
                r.update(yards_gained=99.0, **{"pass": 1, "rush": 0, "play_type": "pass"})
        t = F.rolling_features(F.team_game_counts(tam), stats=F.ALL_STATS)
        self.assertEqual(base[("g2", "A")], t[("g2", "A")])
        self.assertNotEqual(base[("g3", "A")]["off"]["npr"], t[("g3", "A")]["off"]["npr"])

    def test_window_and_k_scale_params(self):
        tg = F.team_game_counts(season_plays())
        lg = 4 / 6
        f = F.rolling_features(tg, window=10, k_scale=0.5)
        self.assertAlmostEqual(f[("g2", "A")]["off"]["ed_sr"], (2 + 50 * lg) / (3 + 50))


if __name__ == "__main__":
    unittest.main()
