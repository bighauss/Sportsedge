"""Synthetic-only paired ablation census, cohort and identity regressions."""
import unittest
from quant_evidence import paired_ablation

def row(**updates):
    r = dict(sport="CBB",event_id="e1",period="FG",market="TOTAL",
             selection="over",line="145.5",outcome="1",
             feature_available_utc="2026-11-10T11:00:00Z",
             forecast_asof_utc="2026-11-10T12:00:00Z",
             game_start_utc="2026-11-10T20:00:00Z",
             baseline_model_sha256="a"*64,candidate_model_sha256="b"*64,
             baseline_probability=".5",candidate_probability=".7")
    r.update(updates)
    return r

class AblationIntegrity(unittest.TestCase):
    def test_duplicate_all_copies_not_input_order(self):
        a=row(); b=row(outcome="0",candidate_probability=".8")
        for rs in ([a,b],[b,a]):
            out=paired_ablation(rs)
            self.assertEqual(out["n"],0)
            self.assertEqual(len(out["excluded"]),2)
            self.assertEqual(out["duplicate_rows_quarantined"],2)
    def test_alias_duplicate_and_bad_first_row(self):
        a=row(candidate_probability="NaN")
        b=row(market="totals",selection=" OVER ",line="145.50")
        out=paired_ablation([a,b])
        self.assertEqual(out["n"],0)
        self.assertEqual(out["duplicate_rows_quarantined"],2)
    def test_distinct_period_line_and_subject(self):
        rows=[row(),row(period="1H",line="70.5"),row(line="146.5"),
              row(market="team_total",team_id="A",line="70.5"),
              row(market="team_total",team_id="B",line="70.5")]
        out=paired_ablation(rows)
        self.assertEqual(out["n"],5)
        self.assertEqual(out["events"],1)
    def test_distinct_sport_ids_and_pairs_not_pooled(self):
        rows=[row(),row(sport="CFB",baseline_model_sha256="c"*64)]
        out=paired_ablation(rows)
        self.assertEqual(out["n"],2)
        self.assertEqual(out["events"],2)
        self.assertIsNone(out["baseline_brier"])
        self.assertEqual(out["pooled_comparison_status"],"WITHHELD_MIXED_MODEL_OR_SPORT_COHORTS")
        self.assertEqual(len(out["by_model_pair"]),2)
    def test_mixed_candidate_versions_not_pooled(self):
        rows=[row(),row(event_id="e2",candidate_model_sha256="c"*64)]
        out=paired_ablation(rows)
        self.assertEqual(out["n"],2)
        self.assertIsNone(out["delta_brier_positive_is_candidate_better"])
        self.assertEqual(len(out["by_model_pair"]),2)
    def test_empty_event_or_conflicting_clock(self):
        a=row()
        b=row(line="146.5",game_start_utc="2026-11-10T21:00:00Z")
        out=paired_ablation([a,b,row(event_id=" ")])
        self.assertEqual(out["n"],0)
        self.assertEqual(out["conflicting_event_clock_rows_quarantined"],2)
    def test_legacy_identity_explicitly_unbound(self):
        a=row(); a.pop("sport"); a.pop("line"); a.pop("period")
        out=paired_ablation([a])
        self.assertEqual(out["n"],1)
        self.assertEqual(out["legacy_unbound_identity_rows"],1)
        self.assertFalse(out["source_authenticated"])
    def test_partial_legacy_schema_not_pooled_with_modern(self):
        legacy=row(event_id="e2"); legacy.pop("period")
        out=paired_ablation([row(),legacy])
        self.assertEqual(out["n"],2)
        self.assertIsNone(out["baseline_brier"])
        self.assertEqual(out["legacy_unbound_identity_rows"],1)
        self.assertEqual(len(out["by_model_pair"]),2)
    def test_future_fit_or_impossible_final_refused(self):
        rows=[row(baseline_fitted_until_utc="2026-11-10T12:00:00Z"),
              row(event_id="e2",final_published_utc="2026-11-10T19:00:00Z")]
        out=paired_ablation(rows)
        self.assertEqual(out["n"],0)
        self.assertEqual(len(out["excluded"]),2)
    def test_shuffled_order_and_paired_cluster_draws(self):
        a=row(baseline_probability=".4",candidate_probability=".6")
        b=row(event_id="e2",baseline_probability=".6",candidate_probability=".4",outcome="0")
        # Both absolute Brier improvements are .2; paired resampling
        # must preserve the difference exactly for every event draw.
        forward=paired_ablation([a,b])
        reverse=paired_ablation([b,a])
        self.assertEqual(forward["delta_event_cluster95"],[.2,.2])
        self.assertEqual(forward["by_model_pair"],reverse["by_model_pair"])
    def test_identical_duplicates_and_market_attrition(self):
        a=row()
        b=row(market="team_total",team_id="a",line="70.5")
        out=paired_ablation([a,a,b])
        self.assertEqual(out["n"],1)
        self.assertEqual(out["duplicate_rows_quarantined"],2)
        census={(r["sport"],r["market"]):r for r in out["market_census"]}
        self.assertEqual(census[("CBB","total")]["excluded"],2)
        self.assertEqual(census[("CBB","teamtotal")]["independent_events"],1)
