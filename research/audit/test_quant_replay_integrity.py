"""Synthetic replay tests: event namespaces, event clocks, and paired scoring."""
import unittest
from quant_evidence import replay
from test_quant_evidence import BASE,H

def paired(**changes):
    r=dict(BASE,market_p_no_vig=".5",paired_quote_sha256=H,paired_price_american="-110",
           paired_captured_utc=BASE["captured_utc"],paired_event_id=BASE["event_id"],
           paired_book="DK",paired_period="FG",paired_market="spread",paired_side="away",paired_line="3.5")
    r.update(changes)
    return r

class ReplayIntegrity(unittest.TestCase):
    def test_cross_sport_equal_event_ids_separate_clusters(self):
        rows=[dict(BASE,sport=s,selection_id=f"synthetic-{s}") for s in ("NFL","CFB","CBB")]
        out=replay(rows)
        self.assertEqual(out["eligible"],3)
        self.assertEqual(out["overall"]["events"],3)
        self.assertIsNotNone(out["overall"]["roi_event_cluster95"])
    def test_conflicting_kickoffs_quarantine_every_qualified_copy(self):
        a=dict(BASE)
        b=dict(BASE,selection_id="B2",line="-4.5",game_start_utc="2026-11-15T21:00:00Z")
        out=replay([a,b])
        self.assertEqual(out["eligible"],0)
        self.assertEqual(out["conflicting_event_clock_rows_quarantined"],2)
    def test_equivalent_offsets_do_not_hold_distinct_markets(self):
        a=dict(BASE)
        b=dict(BASE,selection_id="B2",line="-4.5",game_start_utc="2026-11-15T14:00:00-06:00")
        out=replay([a,b])
        self.assertEqual(out["eligible"],2)
        self.assertEqual(out["conflicting_event_clock_rows_quarantined"],0)
    def test_bad_duplicate_cannot_leave_good_row_as_winner(self):
        a=dict(BASE,p_model="NaN")
        b=dict(BASE,selection_id="B2")
        for rows in ([a,b],[b,a]):
            out=replay(rows)
            self.assertEqual(out["eligible"],0)
            self.assertEqual(out["raw_qualified_duplicate_rows"],2)
    def test_model_market_brier_same_decided_cohort(self):
        out=replay([paired(),dict(BASE,event_id="E2",selection_id="B2",outcome="L")])
        o=out["overall"]
        self.assertEqual(o["market_baseline_matched_n"],1)
        self.assertAlmostEqual(o["model_brier_on_market_matched"],.16)
        self.assertAlmostEqual(o["paired_brier_model_minus_market"],-.09)
        self.assertNotEqual(o["brier"],o["model_brier_on_market_matched"])
    def test_settlement_order_separate_from_kickoff_ledger(self):
        a=dict(BASE,outcome="W",selection_id="B1",settled_utc="2026-11-16T00:00:00Z")
        b=dict(BASE,outcome="L",event_id="E2",selection_id="B2",settled_utc="2026-11-15T23:00:00Z")
        c=dict(BASE,outcome="L",event_id="E3",selection_id="B3",settled_utc="2026-11-15T23:00:00Z")
        out=replay([a,b,c])
        self.assertEqual(out["settlement_time_grouped_max_drawdown_units"],2.0)
        self.assertEqual(out["drawdown_order"],"LEGACY_KICKOFF_SELECTION_ORDER_NOT_SETTLEMENT_ORDER")
    def test_cross_sport_market_pair_delta_cluster(self):
        out=replay([paired(sport="NFL",selection_id="B1"),paired(sport="CBB",selection_id="B2")])
        o=out["overall"]
        self.assertEqual(o["market_baseline_matched_events"],2)
        self.assertEqual(o["paired_brier_model_minus_market_cluster95"],[-.09,-.09])
    def test_signed_zero_and_whitespace_cannot_duplicate(self):
        a=dict(BASE,market="ml",line="-0.0")
        b=dict(a,event_id=BASE["event_id"]+" ",selection_id="B2",line="")
        out=replay([a,b])
        self.assertEqual(out["eligible"],0)
    def test_push_conditioning_matches_two_way_market(self):
        r=paired(line="-3",paired_line="3",p_model=".4",p_push=".2")
        out=replay([r])
        o=out["overall"]
        self.assertEqual(o["market_baseline_matched_n"],1)
        self.assertAlmostEqual(o["model_brier_on_market_matched"],.25)
        self.assertAlmostEqual(o["paired_brier_model_minus_market"],0.)
    def test_missing_integer_push_mass_not_scored_as_binary(self):
        r=paired(line="-3",paired_line="3")
        o=replay([r])["overall"]
        self.assertEqual(o["n"],1)
        self.assertEqual(o["binary_scored_n"],0)
        self.assertEqual(o["missing_push_probability_rows"],1)
        self.assertIsNone(o["market_brier"])
    def test_invalid_push_mass_refused(self):
        self.assertEqual(replay([dict(BASE,p_push=".8")])["eligible"],0)
    def test_nfl_moneyline_missing_push_mass_labelled(self):
        r=dict(BASE,sport="NFL",market="ML",line="")
        self.assertEqual(replay([r])["overall"]["missing_push_probability_rows"],1)
