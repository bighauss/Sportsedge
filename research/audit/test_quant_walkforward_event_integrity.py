"""Synthetic-only event identity and matched-cohort walk-forward checks."""
import unittest
from quant_walkforward_baseline import run_walkforward_baseline

def row(sport="CBB", event="E1", day=10, **updates):
    r = dict(sport=sport,event_id=event,market="TOTAL",period="FG",side="over",
             line="45.5",book="DraftKings",settlement="FULL_GAME_INC_OT",
             game_start_utc=f"2026-11-{day:02d}T20:00:00Z",
             forecast_asof_utc=f"2026-11-{day:02d}T17:00:00Z",
             features_published_utc=f"2026-11-{day:02d}T16:00:00Z",
             fitted_until_utc="2026-11-09T00:00:00Z",
             final_published_utc=f"2026-11-{day:02d}T23:00:00Z",
             model_sha256="a"*64,result_source="synthetic",outcome="W",p_model=".6")
    r.update(updates)
    return r

class EventIntegrity(unittest.TestCase):
    def test_sport_namespaces_for_event_clusters(self):
        rows = [row(sport=s,event=e,day=d) for s in ("CBB","CFB","NFL")
                for e,d in (("prior",10),("same_id",11))]
        r = run_walkforward_baseline(rows,min_prior=1)
        self.assertEqual(r["evaluated_n"],3)
        self.assertEqual(r["unique_eval_events"],3)
        self.assertEqual(r["unique_model_matched_events"],3)
        self.assertIsNotNone(r["paired_brier_improvement_event_cluster95"])
    def test_conflicting_kickoff_all_copies_quarantined(self):
        a = row()
        b = row(line="46.5",game_start_utc="2026-11-10T21:00:00Z")
        r = run_walkforward_baseline([a,b,row(event="E2",day=11)],min_prior=1)
        self.assertEqual(r["conflicting_event_clock_rows_quarantined"],2)
        self.assertEqual(r["valid_decided_rows"],1)
        self.assertEqual(r["evaluated_n"],0)
    def test_equivalent_offsets_not_conflicting(self):
        rows = [row(),row(line="46.5",game_start_utc="2026-11-10T14:00:00-06:00"),
                row(event="E2",day=11)]
        r=run_walkforward_baseline(rows,min_prior=1)
        self.assertEqual(r["conflicting_event_clock_rows_quarantined"],0)
        self.assertEqual(r["evaluated_n"],1)
    def test_matched_baseline_report_not_all_baseline(self):
        r=run_walkforward_baseline([row(),row(event="E2",day=11,p_model=".5"),
            row(event="E3",day=12,p_model="",outcome="L")],min_prior=1)
        self.assertEqual(r["evaluated_n"],2)
        self.assertEqual(r["model_matched_n"],1)
        self.assertNotEqual(r["baseline_brier"],r["baseline_brier_on_matched"])
        self.assertAlmostEqual(r["baseline_brier_on_matched"],1/9,places=6)
        b=r["by_market_line"][0]
        self.assertEqual(b["baseline_brier_on_matched"],r["baseline_brier_on_matched"])
