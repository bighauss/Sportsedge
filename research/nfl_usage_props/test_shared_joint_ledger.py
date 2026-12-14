import unittest
import numpy as np
from research.nfl_usage_props.shared_joint_ledger import build,joint_price

class Joint(unittest.TestCase):
    def test_integrated(self):
        fixture=dict(home="GB",away="BUF",game_id="g")
        inputs={}
        for t,p,q in (("GB","00-0000001","00-0000002"),("BUF","00-0000003","00-0000004")):
            inputs[t]=dict(qb=dict(starter_binding=dict(gsis_id=q,game_id="g",team=t), roster_roles={q:"QB",p:"WR"},inactive_ids=[],attempt_share=1),
                reception_counts=[{p:2,None:0}]*2,yards_per_reception={p:10,None:10},td_weights={p:1,None:0})
        draws=[dict(gross_pass=dict(attempts=(3,3),completions=(2,2),pass_tds=(1,0),yards=(20,20)),pts=((7,0,0,0,0),(0,0,0,0,0)),tds=(1,0),opp_tds=(0,0),first_td=0)]*2
        c=build(draws,fixture,inputs,1)
        self.assertEqual(c[("GB","00-0000001","receiving_yards")].tolist(),[20,20])
        self.assertEqual(c[("GB","00-0000002","attempts")].tolist(),[3,3])
        self.assertEqual(c[("GB","00-0000001","touchdowns")].tolist(),[1,1])
        p=joint_price(c,[(("GB","00-0000001","touchdowns"),"ge",1),(("GB",None,"points"),"ge",7),(("BUF",None,"points"),"le",0)],4)
        self.assertEqual(p["boosted_decimal"],5.5)
        self.assertEqual(p["probability"],1)
        self.assertEqual(c[("game",None,"total_FG")].tolist(),[7,7])
        self.assertEqual(c[("game",None,"home_margin_1H")].tolist(),[7,7])
        self.assertEqual(c[("GB",None,"unassigned_touchdowns")].tolist(),[0,0])
        with self.assertRaisesRegex(ValueError,"BOOST_INELIGIBLE"):
            joint_price(c,[(("GB",None,"points"),"ge",1),(("GB",None,"points"),"ge",2),(("GB",None,"points"),"ge",3)],4)
    def test_actual_d2_trace_wires_joint(self):
        from research.nfl_drive_sim.test_gross_trace import GrossTrace
        from research.nfl_usage_props.shared_joint_ledger import simulate_joint
        fixture=dict(home="AAA",away="BBB",game_id="g")
        inputs={}
        for t,p,q in (("AAA","00-0000001","00-0000002"),("BBB","00-0000003","00-0000004")):
            inputs[t]=dict(qb=dict(starter_binding=dict(gsis_id=q,game_id="g",team=t), roster_roles={q:"QB",p:"WR"},inactive_ids=[],attempt_share=1),
                reception_weights={p:1,None:0},yards_per_reception={p:10,None:10},td_weights={p:1,None:0})
        c=simulate_joint(GrossTrace().ctx(),fixture,inputs,10,13,"both_possess")
        self.assertEqual(len(c[("AAA","00-0000001","receiving_yards")]),10)
        np.testing.assert_array_equal(c[("AAA","00-0000001","receptions")],c[("AAA","00-0000002","completions")])
        np.testing.assert_array_equal(c[("AAA","00-0000001","touchdowns")],c[("AAA","00-0000002","pass_tds")])
    def test_unknown_receivers_hold(self):
        from research.nfl_drive_sim.test_gross_trace import GrossTrace
        from research.nfl_usage_props.shared_joint_ledger import simulate_joint
        fixture=dict(home="AAA",away="BBB",game_id="g")
        inputs={}
        for t,p,q in (("AAA","00-0000001","00-0000002"),("BBB","00-0000003","00-0000004")):
            inputs[t]=dict(qb=dict(starter_binding=dict(gsis_id=q,game_id="g",team=t),roster_roles={q:"QB",p:"WR"},inactive_ids=[p],attempt_share=1),
                reception_weights={p:1,None:0},yards_per_reception={p:10,None:10},td_weights={p:1,None:0})
        with self.assertRaisesRegex(ValueError,"UNBOUND_OR_INACTIVE"):
            simulate_joint(GrossTrace().ctx(),fixture,inputs,10,13,"both_possess")
    def test_joint_not_product(self):
        c={"a":np.array([1,0]),"b":np.array([0,1])}
        self.assertEqual(joint_price(c,[("a","ge",1),("b","ge",1)])["probability"],0)

    def test_non_pass_td_without_scoring_play_stays_unassigned(self):
        fixture = dict(home="GB", away="BUF", game_id="g")
        inputs = {}
        for t,p,q in (("GB","00-0000001","00-0000002"),("BUF","00-0000003","00-0000004")):
            inputs[t] = dict(qb=dict(starter_binding=dict(gsis_id=q,game_id="g",team=t),
                roster_roles={q:"QB",p:"WR"},inactive_ids=[],attempt_share=1),
                reception_counts=[{p:1,None:0}]*2,yards_per_reception={p:10,None:10},
                td_weights={p:1,None:0})
        draw = dict(gross_pass=dict(attempts=(2,2),completions=(1,1),pass_tds=(0,0),yards=(10,10)),
                    pts=((7,0,0,0,0),(0,0,0,0,0)),tds=(1,0),opp_tds=(0,0),first_td=0)
        known_pass = {**draw, "gross_pass": {**draw["gross_pass"], "pass_tds": (1,0)}}
        columns = build([known_pass, draw], fixture, inputs, 31)
        self.assertEqual(columns[("GB",None,"unassigned_touchdowns")].tolist(), [0,1])
        self.assertEqual(columns[("GB","00-0000001","receiving_tds")].tolist(), [1,0])
        self.assertNotIn(("GB","00-0000001","touchdowns"), columns)

    def test_touchdown_score_bound_does_not_double_count_pass_and_catch(self):
        fixture = dict(home="GB", away="BUF", game_id="g")
        inputs = {}
        for t,p,q in (("GB","00-0000001","00-0000002"),("BUF","00-0000003","00-0000004")):
            inputs[t] = dict(qb=dict(starter_binding=dict(gsis_id=q,game_id="g",team=t),
                roster_roles={q:"QB",p:"WR"},inactive_ids=[],attempt_share=1),
                reception_counts=[{p:2,None:0}]*2,yards_per_reception={p:10,None:10},
                td_weights={p:1,None:0})
        draw = dict(gross_pass=dict(attempts=(3,3),completions=(2,2),pass_tds=(2,0),yards=(20,20)),
                    pts=((6,6,0,0,0),(0,0,0,0,0)),tds=(2,0),opp_tds=(0,0),first_td=0)
        impossible = {**draw, "pts": ((6,5,0,0,0),(0,0,0,0,0))}
        cols = build([draw, draw], fixture, inputs, 31)
        self.assertEqual(cols[("GB","00-0000002","pass_tds")].tolist(), [2,2])
        self.assertEqual(cols[("GB","00-0000001","receiving_tds")].tolist(), [2,2])
        self.assertEqual(joint_price(cols, [(("GB","00-0000001","touchdowns"),"ge",2),
                                            (("GB",None,"points"),"le",11)])["probability"], 0)
        with self.assertRaisesRegex(ValueError, "TDS_EXCEED_TEAM_SCORE"):
            build([draw, impossible], fixture, inputs, 31)
