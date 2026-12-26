"""Unit tests for research/nfl_pbp_features (synthetic plays only; no live data)."""
import ast
import copy
import json
import random
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import features as F  # noqa: E402
import evaluate as E  # noqa: E402


def play(gid, date, off, de, **kw):
    r = {"game_id": gid, "game_date": date, "posteam": off, "defteam": de, "down": 1, "pass": 0,
         "rush": 1, "play_type": "run", "success": 1.0, "yards_gained": 4.0, "xpass": 0.5,
         "yardline_100": 60.0, "fixed_drive": 1.0, "fixed_drive_result": "Punt"}
    r.update(kw)
    return r


def season_plays():
    """Team A plays B, C, B on three dates; each game gets a few plays per side."""
    out = []
    sched = [("g1", "2022-09-11", "A", "B"), ("g2", "2022-09-18", "A", "C"), ("g3", "2022-09-25", "B", "A")]
    for gid, d, h, a in sched:
        for off, de in ((h, a), (a, h)):
            out.append(play(gid, d, off, de, success=0.0))
            out.append(play(gid, d, off, de, **{"pass": 1, "rush": 0, "play_type": "pass",
                                                 "yards_gained": 25.0, "xpass": 0.6}))
            out.append(play(gid, d, off, de, yardline_100=15.0, fixed_drive=2.0,
                            fixed_drive_result="Touchdown", yards_gained=12.0))
    return out


class CountTests(unittest.TestCase):
    def test_counts_and_definitions(self):
        tg = F.team_game_counts(season_plays())
        a1 = tg[("g1", "A")]["off"]
        self.assertEqual(a1["ed_n"], 3)
        self.assertEqual(a1["ed_succ"], 2)
        self.assertEqual(a1["rush_n"], 2)
        self.assertEqual(a1["rush_expl"], 1)   # the 12-yard run
        self.assertEqual(a1["db_n"], 1)
        self.assertEqual(a1["pass_expl"], 1)   # 25-yard pass
        self.assertAlmostEqual(a1["proe_sum"], (0 - .5) + (1 - .6) + (0 - .5))
        self.assertEqual(a1["rz_trips"], 1)
        self.assertEqual(a1["rz_td"], 1)
        # defense side of the opponent mirrors the offense
        self.assertEqual(tg[("g1", "B")]["def"], a1)

    def test_non_scrimmage_and_alias(self):
        p = [play("g", "2022-09-11", "OAK", "KC", play_type="no_play"),
             play("g", "2022-09-11", "OAK", "KC", play_type="punt")]
        tg = F.team_game_counts(p)
        self.assertIn(("g", "LV"), tg)
        self.assertEqual(tg[("g", "LV")]["off"]["ed_n"], 0)


class LeakageTests(unittest.TestCase):
    def test_feature_cannot_see_its_own_game(self):
        plays = season_plays()
        base = F.rolling_features(F.team_game_counts(plays))
        tampered = copy.deepcopy(plays)
        for r in tampered:
            if r["game_id"] == "g2":   # A vs C on 2022-09-18
                r.update(success=1.0, yards_gained=99.0, xpass=0.0, **{"pass": 1, "rush": 0,
                         "play_type": "pass"}, fixed_drive_result="Touchdown", yardline_100=1.0)
        feat2 = F.rolling_features(F.team_game_counts(tampered))
        for key in (("g2", "A"), ("g2", "C"), ("g1", "A"), ("g1", "B")):
            self.assertEqual(base[key], feat2[key], f"own-game plays leaked into {key}")
        self.assertNotEqual(base[("g3", "A")], feat2[("g3", "A")], "later game should see g2")

    def test_same_date_other_game_not_visible(self):
        plays = season_plays() + [play("gx", "2022-09-18", "B", "D", yards_gained=50.0)]
        f1 = F.rolling_features(F.team_game_counts(plays))
        plays2 = season_plays() + [play("gx", "2022-09-18", "B", "D", yards_gained=1.0, success=0.0)]
        f2 = F.rolling_features(F.team_game_counts(plays2))
        # league prior for g2 (same date as gx) must not include gx
        self.assertEqual(f1[("g2", "A")], f2[("g2", "A")])

    def test_first_date_missing_and_shrinkage(self):
        f = F.rolling_features(F.team_game_counts(season_plays()))
        self.assertIsNone(f[("g1", "A")]["off"]["ed_sr"])
        # g2 for C: no prior team games -> equals league rate from g1
        lg = 4 / 6
        self.assertAlmostEqual(f[("g2", "C")]["off"]["ed_sr"], lg)
        # g2 for A: one prior game with 2/3 success, k=100
        self.assertAlmostEqual(f[("g2", "A")]["off"]["ed_sr"], (2 + 100 * lg) / (3 + 100))

    def test_window_limits_history(self):
        plays = []
        for i in range(15):
            d = f"2022-{9 + i // 28:02d}-{1 + i % 28:02d}"
            plays.append(play(f"w{i}", d, "A", "B", success=1.0 if i < 3 else 0.0))
        f = F.rolling_features(F.team_game_counts(plays), window=10)
        tg = F.team_game_counts(plays)
        # game 14 pools games 4..13, all zero successes
        lg = sum(tg[(f"w{i}", "A")]["off"]["ed_succ"] for i in range(14)) / 14
        self.assertAlmostEqual(f[("w14", "A")]["off"]["ed_sr"], (0 + 100 * lg) / (10 + 100))


class ModelTests(unittest.TestCase):
    def games(self):
        rnd = random.Random(1)
        teams = ["A", "B", "C", "D"]
        out = []
        for s in (2021, 2022):
            for wk in range(1, 7):
                d = f"{s}-09-{wk * 4:02d}"
                for h, a in ((teams[wk % 4], teams[(wk + 1) % 4]), (teams[(wk + 2) % 4], teams[(wk + 3) % 4])):
                    out.append({"game_id": f"{s}_{wk}_{a}_{h}", "season": s, "week": wk, "gameday": d,
                                "gametime": "13:00", "home_team": h, "away_team": a,
                                "home_score": rnd.randint(10, 35), "away_score": rnd.randint(10, 35),
                                "home_rest": 7, "away_rest": 7, "neutral": False, "indoor": True,
                                "wind": None, "temp": None, "home_qb_new": 0, "away_qb_new": 0})
        return out

    def test_baseline_walk_forward_matches_r2(self):
        g1, g2 = self.games(), self.games()
        mine = E.walk_forward(g1, lambda: E.G.Model(E.R2_CFG), 2022, 2022)
        ref = E.G.walk_forward(g2, E.R2_CFG, 2022, 2022)
        self.assertEqual([(g["game_id"], p) for g, p in mine], [(g["game_id"], p) for g, p in ref])

    def test_pbp_model_missing_features_equals_r2(self):
        g1, g2 = self.games(), self.games()
        mine = E.walk_forward(g1, lambda: E.PBPModel(E.R2_CFG, {}, ["EDSR", "RZ"]), 2022, 2022)
        ref = E.G.walk_forward(g2, E.R2_CFG, 2022, 2022)
        for (ga, pa), (gb, pb) in zip(mine, ref):
            self.assertAlmostEqual(pa["home"], pb["home"], places=9)

    def test_r2_cfg_matches_runit(self):
        src = (HERE.parents[1] / "models" / "nfl" / "runit_nfl.py").read_text()
        node = next(n for n in ast.parse(src).body if isinstance(n, ast.Assign)
                    and getattr(n.targets[0], "id", "") == "R2_CFG")
        self.assertEqual(ast.literal_eval(node.value), E.R2_CFG)


class StatsTests(unittest.TestCase):
    def test_holm(self):
        adj = E.holm({"a": 0.01, "b": 0.04, "c": 0.03})
        self.assertAlmostEqual(adj["a"], 0.03)
        self.assertAlmostEqual(adj["c"], 0.06)
        self.assertAlmostEqual(adj["b"], 0.06)

    def test_compare_identical_and_clustered(self):
        base = {f"g{i}": (5.0, 6.0, 7.0, 8.0) for i in range(50)}
        r = E.compare(base, dict(base), b=200)
        self.assertEqual(r["team_score"]["delta"], 0.0)
        self.assertEqual(r["n_games"], 50)
        better = {k: (v[0] - 1, v[1] - 1, v[2], v[3]) for k, v in base.items()}
        r = E.compare(base, better, b=200)
        self.assertAlmostEqual(r["team_score"]["delta"], 1.0)
        self.assertGreater(r["team_score"]["ci95"][0], 0)
        self.assertAlmostEqual(r["team_score"]["p"], 1 / 200)

    def test_manifest_rejects_tampered(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "x.csv").write_text("a")
            m = Path(d) / "m.json"
            m.write_text(json.dumps({"files": [{"file": "x.csv", "sha256": "0" * 64}]}))
            with self.assertRaises(ValueError):
                F.verify_manifest(d, m)
            m.write_text(json.dumps({"files": [{"file": "x.csv", "sha256": F.sha256(Path(d) / "x.csv")}]}))
            F.verify_manifest(d, m)


if __name__ == "__main__":
    unittest.main()
