"""Unit tests for v3.py (CPOE and 4th-down terms, synthetic data only)."""
import copy
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import evaluate as E  # noqa: E402
import test_features as TF  # noqa: E402
import v2  # noqa: E402
import v3  # noqa: E402


def v3_play(gid, date, off, de, **kw):
    base = {
        "game_id": gid,
        "game_date": date,
        "posteam": off,
        "defteam": de,
        "down": 1,
        "ydstogo": 10,
        "play_type": "pass",
        "cpoe": None,
        "qb_dropback": 1,
        "half_seconds_remaining": 600,
        "fourth_down_converted": 0,
        "fourth_down_failed": 0,
        "qtr": 1,
    }
    base.update(kw)
    return base


class V3CountTests(unittest.TestCase):
    def test_cpoe_counts_and_nan_exclusion(self):
        plays = [
            v3_play("g1", "2024-09-08", "A", "B", cpoe=5.0, qb_dropback=1),
            v3_play("g1", "2024-09-08", "A", "B", cpoe=-3.0, qb_dropback=1),
            v3_play("g1", "2024-09-08", "A", "B", cpoe=None, qb_dropback=1),
            v3_play("g1", "2024-09-08", "A", "B", cpoe=float("nan"), qb_dropback=1),
            v3_play("g1", "2024-09-08", "A", "B", cpoe=9.0, qb_dropback=0),
        ]
        c = v3.v3_team_game_counts(plays)[("g1", "A")]["off"]
        self.assertEqual(c["cpoe_n"], 2.0)
        self.assertAlmostEqual(c["cpoe_sum"], 2.0)

    def test_go_rate_excludes_final_two_minutes_and_no_play(self):
        plays = [
            v3_play("g1", "2024-09-08", "A", "B", down=4, ydstogo=2, play_type="pass", half_seconds_remaining=500),
            v3_play("g1", "2024-09-08", "A", "B", down=4, ydstogo=4, play_type="punt", half_seconds_remaining=121),
            v3_play("g1", "2024-09-08", "A", "B", down=4, ydstogo=1, play_type="run", half_seconds_remaining=120),
            v3_play("g1", "2024-09-08", "A", "B", down=4, ydstogo=5, play_type="punt", half_seconds_remaining=500),
            v3_play("g1", "2024-09-08", "A", "B", down=4, ydstogo=2, play_type="no_play", half_seconds_remaining=500),
            v3_play("g1", "2024-09-08", "A", "B", down=4, ydstogo=3, play_type="field_goal", half_seconds_remaining=400),
        ]
        c = v3.v3_team_game_counts(plays)[("g1", "A")]["off"]
        # Valid decisions: pass (500s), punt (121s), field_goal (400s) -> 1 go / 3 decisions
        self.assertEqual(c["go4_n"], 3.0)
        self.assertEqual(c["go4_go"], 1.0)

    def test_fourth_conv_counts_only_attempts(self):
        plays = [
            v3_play("g1", "2024-09-08", "A", "B", down=4, fourth_down_converted=1, fourth_down_failed=0),
            v3_play("g1", "2024-09-08", "A", "B", down=4, fourth_down_converted=0, fourth_down_failed=1),
            v3_play("g1", "2024-09-08", "A", "B", down=4, fourth_down_converted=0, fourth_down_failed=0),
        ]
        c = v3.v3_team_game_counts(plays)[("g1", "A")]["off"]
        self.assertEqual(c["conv4_n"], 2.0)
        self.assertEqual(c["conv4_made"], 1.0)


class V3LeakageAndModelTests(unittest.TestCase):
    def _sample_plays(self):
        return [
            v3_play("g1", "2024-09-08", "A", "B", cpoe=4.0, down=4, ydstogo=2, play_type="pass", fourth_down_converted=1),
            v3_play("g1", "2024-09-08", "B", "A", cpoe=-2.0, down=4, ydstogo=2, play_type="punt"),
            v3_play("g2", "2024-09-15", "A", "B", cpoe=10.0, down=4, ydstogo=1, play_type="run", fourth_down_failed=1),
            v3_play("g2", "2024-09-15", "B", "A", cpoe=0.0, down=4, ydstogo=3, play_type="field_goal"),
            v3_play("g3", "2024-09-22", "A", "B", cpoe=-8.0, down=4, ydstogo=2, play_type="punt"),
            v3_play("g3", "2024-09-22", "B", "A", cpoe=6.0, down=4, ydstogo=2, play_type="pass", fourth_down_converted=1),
        ]

    def test_strict_point_in_time_no_leakage(self):
        plays = self._sample_plays()
        base = {
            st: v3.v3_rolling_features(v3.v3_team_game_counts(plays), st, window=10, k=15.0)
            for st in v3.V3_STAT_KEYS
        }
        tampered = copy.deepcopy(plays)
        for r in tampered:
            if r["game_id"] in ("g2", "g3"):
                r["cpoe"] = 999.0
                r["play_type"] = "pass"
                r["fourth_down_converted"] = 1
                r["fourth_down_failed"] = 0
        after = {
            st: v3.v3_rolling_features(v3.v3_team_game_counts(tampered), st, window=10, k=15.0)
            for st in v3.V3_STAT_KEYS
        }
        for st in v3.V3_STAT_KEYS:
            # g1 has no prior games -> None
            self.assertIsNone(base[st][("g1", "A")]["off"][st])
            # g2 depends ONLY on g1 -> unchanged by tampering g2 and g3
            self.assertEqual(base[st][("g2", "A")], after[st][("g2", "A")])
            # g3 depends on g1 and g2 -> changed by tampering g2
            self.assertNotEqual(base[st][("g3", "A")], after[st][("g3", "A")])

    def test_merge_v3_features_combines_distinct_windows(self):
        tg = v3.v3_team_game_counts(self._sample_plays())
        f1 = v3.v3_rolling_features(tg, "cpoe_off", window=10, k=150.0)
        f2 = v3.v3_rolling_features(tg, "go_rate_off", window=32, k=15.0)
        merged = v3.merge_v3_features({"cpoe_off": f1, "go_rate_off": f2})
        self.assertEqual(merged[("g2", "A")]["off"]["cpoe_off"], f1[("g2", "A")]["off"]["cpoe_off"])
        self.assertEqual(merged[("g2", "A")]["off"]["go_rate_off"], f2[("g2", "A")]["off"]["go_rate_off"])

    def test_manifest_verification_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            f = d / "sample.bin"
            f.write_bytes(b"abc")
            m = d / "MANIFEST_V3.json"
            m.write_text(json.dumps({"files": [{"file": "sample.bin", "sha256": hashlib.sha256(b"abc").hexdigest()}]}))
            v3.verify_v3_manifest(d, manifest=m)
            f.write_bytes(b"tampered")
            with self.assertRaises(ValueError):
                v3.verify_v3_manifest(d, manifest=m)

    def test_v3_term_model_huge_ridge_reduces_to_r2(self):
        g1, g2 = TF.ModelTests.games(None), TF.ModelTests.games(None)
        rng = np.random.default_rng(7)
        feats = {
            (g["game_id"], t): {"off": {st: float(rng.normal()) for st in v3.V3_STAT_KEYS}}
            for g in g1
            for t in (g["home_team"], g["away_team"])
        }
        terms = [[(st, "off", "team")] for st in v3.V3_STAT_KEYS]
        a = E.walk_forward(g1, lambda: v2.TermModel(E.R2_CFG, feats, terms, 1e12), 2022, 2022)
        b = E.G.walk_forward(g2, E.R2_CFG, 2022, 2022)
        for (_, pa), (_, pb) in zip(a, b):
            self.assertAlmostEqual(pa["home"], pb["home"], places=6)


if __name__ == "__main__":
    unittest.main()
