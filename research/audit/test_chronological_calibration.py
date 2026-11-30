import copy
import unittest
from chronological_calibration import evaluate, fit_sigmoid, fit_isotonic, isotonic_predict, metrics


def event(i, date, p, y):
    return {"sport":"CBB","event_id":str(i),"cutoff_utc":date+"T12:00:00Z",
            "start_utc":date+"T13:00:00Z","outcome_utc":date+"T15:00:00Z",
            "outcome":y,"forecasts":{"model":{"p":p,"observed_utc":date+"T11:00:00Z"},
                                     "market":{"p":.5,"observed_utc":date+"T11:00:00Z"}}}


class ChronologicalCalibrationTests(unittest.TestCase):
    def setUp(self):
        self.rows=[event(i,"2026-01-01",p,y) for i,(p,y) in
                   enumerate([(.1,0),(.2,0),(.3,1),(.7,0),(.8,1),(.9,1)])]
        self.rows.extend([event(7,"2026-01-03",.25,0),event(8,"2026-01-03",.75,1)])
        self.split="2026-01-02T00:00:00Z"

    def evaluate(self, rows=None, **kwargs):
        return evaluate(self.rows if rows is None else rows,"model","market",self.split,
                        **({"min_sigmoid":2,"min_isotonic":4}|kwargs))["sports"]["CBB"]

    def test_chronological_common_holdout(self):
        r=self.evaluate()
        self.assertEqual((r["train_events"],r["holdout_events"]),(6,2))
        self.assertEqual(r["sigmoid"]["status"],"RESEARCH_ONLY")
        self.assertEqual(r["isotonic"]["status"],"RESEARCH_ONLY")
        self.assertEqual(r["raw"]["n"],r["market"]["n"])
        self.assertEqual(r["sigmoid"]["holdout"]["n"],r["isotonic"]["holdout"]["n"])

    def test_holdout_outcome_does_not_change_fit(self):
        a=self.evaluate()
        rows=copy.deepcopy(self.rows)
        rows[-1]["outcome"]=0
        b=self.evaluate(rows)
        self.assertEqual(a["sigmoid"]["slope"],b["sigmoid"]["slope"])
        self.assertEqual(a["sigmoid"]["intercept"],b["sigmoid"]["intercept"])
        self.assertEqual(a["isotonic"]["blocks"],b["isotonic"]["blocks"])

    def test_missing_and_embargo_census(self):
        rows=copy.deepcopy(self.rows)
        missing=event(10,"2026-01-03",.5,1)
        del missing["forecasts"]["market"]
        embargo=event(11,"2026-01-01",.5,1)
        embargo["outcome_utc"]="2026-01-02T01:00:00Z"
        rows.extend([missing,embargo])
        r=self.evaluate(rows)
        self.assertEqual((r["input_events"],r["missing_source_events"],r["embargoed_events"]),(10,1,1))
        self.assertEqual((r["train_events"],r["holdout_events"]),(6,2))

    def test_floors_are_explicit(self):
        r=self.evaluate(min_sigmoid=10,min_isotonic=20)
        self.assertEqual(r["sigmoid"]["status"],"INSUFFICIENT_DATA")
        self.assertEqual(r["isotonic"]["status"],"INSUFFICIENT_DATA")

    def test_duplicate_rejected(self):
        with self.assertRaises(ValueError):
            self.evaluate(self.rows+[self.rows[0]])

    def test_isotonic_pools_ties_and_adjacent_violators(self):
        b=fit_isotonic([(.1,1),(.1,0),(.2,0),(.9,1)])
        self.assertEqual(b,[(.2,1/3),(.9,1.)])
        self.assertEqual(isotonic_predict(b,.05),1/3)
        self.assertEqual(isotonic_predict(b,1),1)

    def test_sigmoid_nonnegative_slope(self):
        a,b=fit_sigmoid([(.1,1),(.2,1),(.8,0),(.9,0)]*20)
        self.assertGreaterEqual(a,0)
        self.assertAlmostEqual(a,0,places=6)

    def test_extreme_predictions_have_finite_metrics(self):
        r=metrics([(0,1),(1,0)])
        self.assertEqual(r["brier"],1)
        self.assertGreater(r["log_loss"],10)


if __name__=="__main__":
    unittest.main()
