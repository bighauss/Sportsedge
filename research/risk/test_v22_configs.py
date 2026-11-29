import os, sys, unittest
from decimal import Decimal
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import v22_configs as v


def nfl(gap, family="SPREAD"):
    return dict(market_family=family, model_line=-3 + gap, market_line=-3,
                p_model=0.55, p_market_novig=0.5, event_id="G1")


def gen(model, market=0.5, **kw):
    return dict(p_model=model, p_market_novig=market, ratings_half_present=True, **kw)


class Configs(unittest.TestCase):
    def test_separate_and_versioned(self):
        self.assertEqual(set(v.ACTIVE), {"GENERAL_V22_20261115", "NFL_V22_20261123"})
        self.assertEqual(v.NFL_V22["label"], "MARKET_ANCHORED")
        self.assertNotEqual(v.GENERAL_V22["independence"], "INDEPENDENT")
        self.assertNotEqual(v.NFL_V22["independence"], "INDEPENDENT")

    def test_no_game_cap_anywhere_active(self):
        for p in v.ACTIVE.values():
            self.assertIsNone(p["game_cap_u"])
            self.assertEqual(p["same_game"], "CLUSTER_LABEL_ONLY")
        self.assertIsNone(v.evaluate(nfl(1))["game_cap_u"])
        labels = v.cluster_labels([{"event_id": "G1"}] * 9)
        self.assertEqual(labels["G1"]["size"], 9)
        self.assertIsNone(labels["G1"]["unit_cap_u"])

    def test_historical_2u_preserved_not_active(self):
        self.assertEqual(v.HISTORICAL_STRICT_2U["game_cap_u"], Decimal("2"))
        self.assertEqual(v.HISTORICAL_STRICT_2U["status"], "SUPERSEDED_AUDIT_ONLY")
        self.assertNotIn(v.HISTORICAL_STRICT_2U["policy_id"], v.ACTIVE)

    def test_nfl_6pt_boundary(self):
        for fam in ("SPREAD", "TOTAL"):
            self.assertEqual(v.evaluate_nfl(nfl(6.0, fam))["holds"], [])
            self.assertIn("NFL_GAP_HOLD_GT_6PTS", v.evaluate_nfl(nfl(6.01, fam))["holds"])
            self.assertIn("NFL_GAP_HOLD_GT_6PTS", v.evaluate_nfl(nfl(-6.01, fam))["holds"])

    def test_nfl_6pt_not_applied_to_ml_or_props(self):
        for fam in ("ML", "PLAYER_PASS_YDS"):
            r = v.evaluate_nfl(dict(market_family=fam, p_model=0.55, p_market_novig=0.5))
            self.assertEqual(r["holds"], [])

    def test_general_12pp_boundary(self):
        self.assertEqual(v.evaluate_general(gen(0.62))["holds"], [])
        self.assertIn("GAP_HOLD_GT_12PP", v.evaluate_general(gen(0.6201))["holds"])
        self.assertIn("GAP_HOLD_GT_12PP", v.evaluate_general(gen(0.3799))["holds"])

    def test_raw_gap_not_hidden_by_shrink(self):
        r = v.evaluate_general(dict(p_model=0.70, p_market_novig=0.5, ratings_half_present=False))
        self.assertIn("GAP_HOLD_GT_12PP", r["holds"])
        self.assertEqual(Decimal(r["effective_model_p"]), Decimal("0.60"))

    def test_units_not_mixed(self):
        # 7 pts off is an NFL hold but says nothing about the 12pp probability rule
        both = v.evaluate(dict(nfl(7), ratings_half_present=True))
        self.assertIn("NFL_GAP_HOLD_GT_6PTS", both["nfl"]["holds"])
        self.assertNotIn("GAP_HOLD_GT_12PP", both["general"]["holds"])

    def test_dog_ml_boundary(self):
        r199 = v.evaluate_general(gen(0.36, 0.33, market_family="ML", price_american=199))
        r200 = v.evaluate_general(gen(0.36, 0.33, market_family="ML", price_american=200))
        self.assertNotIn("dog_ml_max_u", r199)
        self.assertEqual(r200["dog_ml_max_u"], "0.25")
        self.assertTrue(any("PENDING_NEW_OWNER_CRITERION" in f for f in r200["flags"]))

    def test_blend_and_zero_stake(self):
        r = v.evaluate_nfl(nfl(1))
        self.assertEqual(Decimal(r["rank_p"]), Decimal("0.30") * Decimal("0.55") + Decimal("0.70") * Decimal("0.5"))
        out = v.evaluate(nfl(1))
        self.assertEqual(out["approved_stake_u"], 0)
        self.assertEqual(out["general"]["approved_stake_u"], 0)
        self.assertEqual(out["nfl"]["approved_stake_u"], 0)

    def test_bad_inputs_hold(self):
        self.assertIn("MISSING_MARKET_FAMILY", v.evaluate_nfl({})["holds"])
        self.assertEqual(v.evaluate_general(gen(1.2))["status"], "HOLD_0U")
        self.assertEqual(v.evaluate_general(gen(True))["status"], "HOLD_0U")


if __name__ == "__main__":
    unittest.main(verbosity=2)
