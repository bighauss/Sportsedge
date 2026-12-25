import unittest
from research.nfl_drive_sim import opportunity_trace as T

class GrossTrace(unittest.TestCase):
    def ctx(self):
        D=T.D
        rec=dict(off_pts=7,def_pts=0,pass_yds=10,rush_yds=5,first_downs=1,
                 fg_dist=30,fg_made=1,opportunity_counts=(3,2,3),gross_pass_counts=(3,2,1,20))
        return dict(home="AAA",away="BBB",
                 table={(t,st):[(1.0,"TD")] for t in ("AAA","BBB") for st in D.STATES},
                 pools={(t,c):([],[rec],0.0) for t in ("AAA","BBB") for c in D.CATS},
                 elapsed={(c,s):[100.0] for c in D.CATS for s in D.STATES},
                 fg_make={b:1.0 for b in range(15)},rates={})
    def test_same_draws(self):
        c=self.ctx()
        a=T.simulate(c,10,13,"both_possess")
        b=T.simulate(c,10,13,"both_possess",gross_pass=True)
        self.assertEqual(a,[{k:v for k,v in d.items() if k!="gross_pass"} for d in b])
        for d in b:
            g=d["gross_pass"]
            self.assertEqual(g["attempts"],d["opportunities"]["att"])
            self.assertEqual(g["yards"],tuple(x*20 for x in g["pass_tds"]))
            self.assertEqual(g["completions"],tuple(x*2 for x in g["pass_tds"]))
    def test_missing_gross_holds(self):
        c=self.ctx()
        for _,p,_ in c["pools"].values():
            p[0].pop("gross_pass_counts",None)
        with self.assertRaisesRegex(T.D.NoData,"GROSS_PASS_UNBOUND"):
            T.simulate(c,1,13,"both_possess",gross_pass=True)
