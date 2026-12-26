"""Offline tests on synthetic drive pools with the actual D2 sampler."""
import unittest

import numpy as np

from research.nfl_drive_sim import drive_sim as D, opportunity_trace as T
from research.nfl_drive_sim import test_gross_trace
from research.nfl_usage_props.shared_joint_ledger import build, joint_price


def scenario(n, seed):
    ctx = test_gross_trace.GrossTrace().ctx()
    teams = ("AAA", "BBB")
    fixture = dict(home=teams[0], away=teams[1], game_id="audit")
    inputs = {}
    for i, t in enumerate(teams):
        q, p, r = (f"00-{10*i+k:07}" for k in (1, 2, 3))
        inputs[t] = dict(
            qb=dict(starter_binding=dict(gsis_id=q, game_id="audit", team=t),
                    roster_roles={q:"QB", p:"WR", r:"TE"}, inactive_ids=[], attempt_share=.8),
            reception_weights={p:.4, r:.4, None:.2},
            yards_per_reception={p:12, r:9, None:8}, td_weights={p:.1,r:.5,None:.4})
        for state in D.STATES:
            ctx["table"][t,state] = [(.25,"TD"),(.5,"FG"),(.95,"PUNT"),(1.,"OPPTD")]
        for cat in D.CATS:
            rec = ctx["pools"][t,cat][1][0]
            ctx["pools"][t,cat] = ([], [
                dict(rec, off_pts=7 if cat=="TD" else 0, def_pts=7 if cat=="OPPTD" else 0,
                     gross_pass_counts=(3,2,int(cat=="TD" and passing),20))
                for passing in (True,False)], 0.)
    rule = "both_possess"
    return ctx, fixture, inputs, T.simulate(ctx, n, seed, rule, gross_pass=True)


class Audit(unittest.TestCase):
    def test_seeded_conservation(self):
        n = 2048
        ctx, f, inputs, draws = scenario(n, 913)
        baseline = D.simulate(ctx, n, 913, "both_possess")
        self.assertTrue(any(d["ot"] for d in draws))
        self.assertTrue(any(sum(d["opp_tds"]) for d in draws))
        for a, b in zip(draws, baseline):
            self.assertEqual({k:v for k,v in a.items() if k not in ("gross_pass","opportunities")}, b)
        c = build(draws,f,inputs,913)
        eq = np.testing.assert_array_equal
        for i,t in enumerate(inputs):
            def col(k):
                return c[t,None,k]
            eq(col("points_FG"), col("points_1H")+col("points_2H"))
            eq(col("points_FG"), sum(col("points_Q"+str(q)) for q in range(1,5)))
            eq(col("points_Q4"), np.array([sum(d["pts"][i][3:]) for d in draws]))
            for stat, team_stat in (("receptions","completions"), ("receiving_yards","receiving_yards"),
                                    ("receiving_tds","pass_tds"),("touchdowns","offensive_tds")):
                named = sum(v for (tm,p,s),v in c.items() if tm==t and p and s==stat)
                eq(named+col("unassigned_"+stat),col("team_"+team_stat))
            for stat in ("attempts","completions","pass_tds"):
                q = inputs[t]["qb"]["starter_binding"]["gsis_id"]
                eq(c[t,q,stat]+col("unassigned_qb_"+stat),col("team_"+stat))
            for pid,role in inputs[t]["qb"]["roster_roles"].items():
                if role!="QB":
                    self.assertTrue(np.all(c[t,pid,"receiving_tds"] <= c[t,pid,"receptions"]))
        total = ("game",None,"total_FG")
        margin = ("game",None,"home_margin_FG")
        eq(c[total],c["AAA",None,"points"]+c["BBB",None,"points"])
        eq(c[margin],c["AAA",None,"points"]-c["BBB",None,"points"])
        p = joint_price(c, [(total,"ge",90),(margin,"le",0)])["probability"]
        self.assertEqual(p,np.mean((c[total]>=90)&(c[margin]<=0)))
        self.assertTrue(0 < p < 1)

    def test_defensive_td_count_cannot_be_negative(self):
        _, f, cfg, draws = scenario(1, 77)
        draws[0]["opp_tds"][0] = -1
        with self.assertRaisesRegex(ValueError, "JOINT_SCORE_INVALID"):
            build(draws, f, cfg, 77)

    def test_reject_stale_count_sequence(self):
        _, f, cfg, draws = scenario(1, 77)
        cfg["AAA"].pop("reception_weights")
        cfg["AAA"]["reception_counts"] = [{None:draws[0]["gross_pass"]["completions"][0]}]*2
        with self.assertRaisesRegex(ValueError, "JOINT_RECEIVER_ALIGNMENT"):
            build(draws,f,cfg,77)

    def test_residual_never_priceable(self):
        _, f, cfg, draws = scenario(1, 77)
        c = build(draws,f,cfg,77)
        with self.assertRaisesRegex(ValueError,"UNPRICED_RESIDUAL"):
            joint_price(c,[(("AAA",None,"unassigned_receptions"),"ge",1)])

    def test_other_team_stream_independent(self):
        _, f, cfg, draws = scenario(20, 66)
        a = build(draws, f, cfg, 66)
        cfg["AAA"].pop("reception_weights")
        cfg["AAA"]["reception_counts"] = [{None:d["gross_pass"]["completions"][0]} for d in draws]
        b = build(draws, f, cfg, 66)
        for key in a:
            if key[0] == "BBB":
                np.testing.assert_array_equal(a[key],b[key])
