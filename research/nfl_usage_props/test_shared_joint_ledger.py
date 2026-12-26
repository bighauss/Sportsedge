import unittest
import numpy as np
from research.nfl_usage_props.shared_joint_ledger import build, joint_price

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

    def _residual_fixture(self):
        fixture=dict(home="GB",away="BUF",game_id="g")
        inputs={}
        for t,p,q in (("GB","00-0000001","00-0000002"),("BUF","00-0000003","00-0000004")):
            inputs[t]=dict(qb=dict(starter_binding=dict(gsis_id=q,game_id="g",team=t),
                roster_roles={q:"QB",p:"WR"},inactive_ids=[],attempt_share=.5),
                reception_counts=[{p:1,None:1}]*10,yards_per_reception={p:10,None:10},
                td_weights={p:0,None:1})
        draws=[dict(gross_pass=dict(attempts=(3,5),completions=(2,2),pass_tds=(1,0),yards=(20,18)),
                    pts=((7,0,0,0,0),(0,0,0,0,0)),tds=(1,0),opp_tds=(0,0),first_td=0)]*10
        return fixture,inputs,draws

    def test_joint_columns_conserve_residual_budgets(self):
        f,inputs,draws=self._residual_fixture()
        c=build(draws,f,inputs,42)
        for i,(t,p,q) in enumerate((("GB","00-0000001","00-0000002"),("BUF","00-0000003","00-0000004"))):
            for stat in ("attempts","completions","pass_tds"):
                np.testing.assert_array_equal(c[t,q,stat]+c[t,None,"unassigned_qb_"+stat],
                                              c[t,None,"team_"+stat])
                np.testing.assert_array_equal(c[t,None,"team_"+stat],[d["gross_pass"][stat][i] for d in draws])
            np.testing.assert_array_equal(c[t,p,"receptions"]+c[t,None,"unassigned_receptions"],
                                          c[t,None,"team_completions"])
            np.testing.assert_array_equal(c[t,p,"receiving_yards"]+c[t,None,"unassigned_receiving_yards"],
                                          c[t,None,"team_receiving_yards"])
            np.testing.assert_array_equal(c[t,p,"receiving_tds"]+c[t,None,"unassigned_receiving_tds"],
                                          c[t,None,"team_pass_tds"])
            np.testing.assert_array_equal(c[t,p,"touchdowns"]+c[t,None,"unassigned_touchdowns"],
                                          c[t,None,"team_offensive_tds"])
            self.assertTrue(np.all(c[t,None,"unassigned_receptions"]==1))

    def test_same_player_cannot_be_bound_to_both_teams(self):
        fixture,inputs,draws=self._residual_fixture()
        inputs["BUF"]["qb"]["roster_roles"]["00-0000001"]="WR"
        with self.assertRaisesRegex(ValueError,"JOINT_PLAYER_ON_BOTH_TEAMS"):
            build(draws,fixture,inputs,42)
