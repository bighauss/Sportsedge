"""Synthetic benchmark and calibration contract tests, no historical holdout."""
import unittest
from paired_forecast_benchmark import benchmark
from chronological_calibration import evaluate,metrics
from test_chronological_calibration import event

A="a"*64; B="b"*64
class ForecastIntegrity(unittest.TestCase):
    def test_whitespace_duplicate_rejected(self):
        a=event(1,"2026-01-01",.6,1)
        b=event(" 1 ","2026-01-01",.6,1)
        with self.assertRaises(ValueError): benchmark([a,b],["model","market"])
    def test_future_fit_and_feature_rejected(self):
        for field in ("fitted_until_utc","feature_available_utc"):
            a=event(1,"2026-01-01",.6,1)
            a["forecasts"]["model"][field]="2026-01-01T11:30:00Z"
            with self.subTest(field=field),self.assertRaises(ValueError):
                benchmark([a],["model","market"])
    def test_version_change_not_pooled(self):
        a=event(1,"2026-01-01",.6,1)
        b=event(2,"2026-01-03",.7,0)
        a["forecasts"]["model"]["model_sha256"]=A
        b["forecasts"]["model"]["model_sha256"]=B
        r=benchmark([a,b],["model","market"])["sports"]["CBB"]
        self.assertEqual(r["paired_events"],2)
        self.assertIsNone(r["scores"]["model"])
        self.assertEqual(len(r["by_source_version"]),2)
        c=evaluate([a,b],"model","market","2026-01-02T00:00Z",min_sigmoid=2,min_isotonic=2)["sports"]["CBB"]
        self.assertIsNone(c["raw"])
        self.assertEqual(c["pooled_status"],"WITHHELD_MIXED_SOURCE_VERSIONS")
    def test_nfl_legacy_tie_basis_not_scoreable(self):
        a=event(1,"2026-01-01",.4,0);a["sport"]="NFL"
        r=benchmark([a],["model","market"])["sports"]["NFL"]
        self.assertEqual(r["paired_events"],0)
        self.assertEqual(r["unverified_outcome_basis_events"],1)
    def test_condition_nfl_win_prob_and_exclude_tie(self):
        a=event(1,"2026-01-01",.4,1);a["sport"]="NFL";a["outcome_basis"]="decided_or_push"
        a["forecasts"]["model"].update(probability_basis="unconditional_win",p_push=.2)
        a["forecasts"]["market"].update(probability_basis="conditional_on_decision")
        b=event(2,"2026-01-03",.4,"P");b["sport"]="NFL";b["outcome_basis"]="decided_or_push"
        b["forecasts"]["model"].update(probability_basis="unconditional_win",p_push=.2)
        b["forecasts"]["market"].update(probability_basis="conditional_on_decision")
        r=benchmark([a,b],["model","market"])["sports"]["NFL"]
        self.assertEqual(r["paired_events"],1)
        self.assertEqual(r["push_events"],1)
        self.assertAlmostEqual(r["scores"]["model"]["brier"],.25)
        c=evaluate([a,b],"model","market","2026-01-02T00:00Z",min_sigmoid=2,min_isotonic=2)["sports"]["NFL"]
        self.assertEqual(c["train_events"],1)
        self.assertEqual(c["holdout_events"],0)
        self.assertEqual(c["push_events"],1)
    def test_consistent_logloss_at_endpoints(self):
        a=event(1,"2026-01-01",0,1)
        x=benchmark([a],["model","market"])["sports"]["CBB"]["scores"]["model"]["log_loss"]
        self.assertAlmostEqual(x,metrics([(0,1)])["log_loss"])
    def test_nfl_explicit_outcome_but_missing_forecast_basis(self):
        a=event(1,"2026-01-01",.4,1);a["sport"]="NFL";a["outcome_basis"]="decided_or_push"
        r=benchmark([a],["model","market"])["sports"]["NFL"]
        self.assertEqual(r["paired_events"],0)
        self.assertEqual(r["unverified_probability_basis_by_source"],{"model":1,"market":1})
    def test_legacy_versions_and_clocks_reported(self):
        a=event(1,"2026-01-01",.6,1)
        r=benchmark([a],["model","market"])["sports"]["CBB"]
        self.assertEqual(r["unpinned_version_by_source"],{"model":1,"market":1})
        self.assertEqual(r["missing_release_clock_by_source"],{"model":1,"market":1})
    def test_fit_order_invariance(self):
        r=[event(i,"2026-01-01",p,y) for i,(p,y) in enumerate([(.1,0),(.2,1),(.7,0),(.8,1)])]
        r.append(event(8,"2026-01-03",.6,1))
        def run(rows):
            return evaluate(rows,"model","market","2026-01-02T00:00Z",min_sigmoid=2,min_isotonic=2)
        self.assertEqual(run(r),run(list(reversed(r))))
