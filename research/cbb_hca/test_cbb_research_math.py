import unittest
from research.cbb_hca.cbb_distribution_audit import probabilities,t_cdf,reliability
from research.cbb_hca.paired_score_audit import bootstrap,score_pairs
from research.cbb_hca.cbb_score_factorial import VARIANTS

class ResearchMath(unittest.TestCase):
    def test_common_zero_location(self):
        p=probabilities([8.,9.,10.,11.,12.],0.)
        for f in ("normal","student_t","empirical"):self.assertAlmostEqual(p[f],.5)
    def test_shift_invariance(self):
        a=probabilities([-2.,-1.,0.,1.,2.],1.);b=probabilities([8.,9.,10.,11.,12.],1.)
        for f in ("normal","student_t","empirical"):self.assertAlmostEqual(a[f],b[f])
    def test_explicit_prior_mean(self):
        p=probabilities([8.,9.,10.,11.,12.],0.,use_mean_location=True)
        self.assertEqual(p["location"],10.)
        self.assertTrue(all(p[f]>.5 for f in ("normal","student_t","empirical")))
    def test_degenerate_hold(self):
        with self.assertRaisesRegex(ValueError,"DEGENERATE"):probabilities([1.]*6,2.)
    def test_t_symmetry(self):self.assertAlmostEqual(t_cdf(2.,5.)+t_cdf(-2.,5.),1.)
    def test_t_small_nonzero(self):self.assertAlmostEqual(t_cdf(1e-12,5.),.5)
    def test_bootstrap_reproducible(self):self.assertEqual(bootstrap({"a":1.,"b":2.}),bootstrap({"a":1.,"b":2.}))
    def test_single_event_no_interval(self):self.assertIsNone(bootstrap({"a":1.})["ci95"])
    def test_calibration_bounds(self):self.assertEqual(sum(x["n"] for x in reliability([0.,1.],[0,1])),2)
    def test_calibration_mismatch_rejected(self):
        with self.assertRaises(ValueError):reliability([.5],[])
    def row(self):
        return dict(event_id="synthetic",actual=dict(home_points=80.,away_points=70.,possessions=70.),
                    forecasts={v:dict(home_points=80.+x,away_points=70.,possessions=70.) for v,x in zip(VARIANTS,(4.,3.,2.,0.))})
    def test_paired_interaction(self):
        r=score_pairs([self.row()]);self.assertEqual(r["loss_interaction"]["margin"]["mean"],-1.)
    def test_duplicate_pairs_rejected(self):
        with self.assertRaisesRegex(ValueError,"UNIQUE"):score_pairs([self.row(),self.row()])

class SeasonalPace(unittest.TestCase):
    def fixture(self):
        from datetime import date
        out=[]
        for s in (2019,2020,2023,2024):
            for month,shift in ((11,2.),(3,-2.)):
                for i in range(60):
                    p=64.+i%12
                    e=1.8+(i%7)*.06
                    actual_p=p+shift
                    actual_e=e-.04*shift
                    out.append(dict(season=s,day=date(s-1 if month==11 else s,month,1),
                                    neutral=False,pp=p,ap=actual_p,pe=e,ae=actual_e,
                                    pt=p*e,at=actual_p*actual_e,pm=4.,am=4.,hca=2.))
        return out
    def test_seasonal_effect_is_incremental_and_train_only(self):
        from research.cbb_hca.public_pace_efficiency_challenger import seasonal_residual_audit
        r=seasonal_residual_audit(self.fixture(),shrink=0)
        self.assertAlmostEqual(r["train_month_effects"][11]["pace"],2.)
        self.assertAlmostEqual(r["train_month_effects"][3]["pace"],-2.)
        self.assertLess(r["common_sample_metrics"]["all"]["month_joint"]["total_mae"],
                        r["common_sample_metrics"]["all"]["global"]["total_mae"])
        rows=self.fixture()
        for x in rows:
            if x["season"]>=2023: x["ap"]+=5.
        self.assertEqual(r["train_month_effects"],seasonal_residual_audit(rows,shrink=0)["train_month_effects"])
    def test_missing_month_has_no_effect(self):
        from research.cbb_hca.public_pace_efficiency_challenger import seasonal_residual_audit
        rows=[r for r in self.fixture() if r["season"]>=2023 or r["day"].month==11]
        r=seasonal_residual_audit(rows)
        self.assertNotIn(3,r["train_month_effects"])
        m=r["common_sample_metrics"]["3"]
        self.assertEqual(m["global"],m["month_joint"])
    def test_shrinkage_reduces_effect(self):
        from research.cbb_hca.public_pace_efficiency_challenger import seasonal_residual_audit
        a=seasonal_residual_audit(self.fixture(),shrink=0)
        b=seasonal_residual_audit(self.fixture(),shrink=200)
        self.assertLess(abs(b["train_month_effects"][11]["pace"]),abs(a["train_month_effects"][11]["pace"]))

    def test_paired_week_interval_reproducible_and_weighted(self):
        from research.cbb_hca.public_pace_efficiency_challenger import paired_week_interval
        blocks={(2024,1):[-1.,-1.],(2024,2):[2.]}
        result=paired_week_interval(blocks,draws=200)
        self.assertEqual(result,paired_week_interval(blocks,draws=200))
        self.assertEqual(result["n"],3)
        self.assertEqual(result["weeks"],2)
        self.assertAlmostEqual(result["delta_mae"],0.)
        self.assertLess(result["ci95"][0],0.)
        self.assertGreater(result["ci95"][1],0.)
    def test_single_week_interval_withheld(self):
        from research.cbb_hca.public_pace_efficiency_challenger import paired_week_interval
        self.assertIsNone(paired_week_interval({(2024,1):[-1.]})["ci95"])

if __name__=="__main__":unittest.main()
