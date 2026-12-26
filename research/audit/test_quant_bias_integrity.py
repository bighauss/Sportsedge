"""Synthetic numerical error audit: no historical or prospective records."""
import unittest
from quant_evidence import bias_analysis
from test_quant_evidence import BASE

def row(**changes):
    r=dict(BASE,market="total",line="145.5",side="over",actual_value="150",projected_mean="145",stat="score",unit="points")
    r.update(changes)
    return r

class BiasIntegrity(unittest.TestCase):
    def test_identical_alternate_line_copies_do_not_reweight(self):
        a=row()
        b=row(line="146.5",side="under",selection_id="B2")
        o=bias_analysis([a,b])
        self.assertEqual(o["accepted"],1)
        self.assertEqual(o["identical_projection_copies_excluded"],1)
    def test_conflicting_projections_quarantine_all(self):
        a=row()
        b=row(projected_mean="140",line="146.5")
        for rs in ([a,b],[b,a]):
            o=bias_analysis(rs)
            self.assertEqual(o["accepted"],0)
            self.assertEqual(o["conflicting_projection_rows"],2)
    def test_version_and_market_units_separate(self):
        a=row()
        b=row(model_sha256="b"*64)
        c=row(market="player_prop",player_id="p",stat="passing_yards",unit="yards",projected_mean="250",actual_value="200")
        o=bias_analysis([a,b,c])
        self.assertEqual(o["accepted"],3)
        g=[x for x in o["groups"] if x["dimension"]=="sport"]
        self.assertEqual(len(g),3)
        self.assertEqual({x["mean_error_actual_minus_model"] for x in g},{5.,-50.})
    def test_cross_sport_event_ids_no_cross_sport_pool(self):
        o=bias_analysis([row(sport="NFL"),row(sport="CFB"),row(sport="CBB")])
        self.assertEqual(o["independent_events"],3)
        g=[x for x in o["groups"] if x["dimension"]=="market"]
        self.assertEqual(len(g),3)
        self.assertTrue(all(x["distinct_events"]==1 for x in g))
    def test_event_clock_conflict_across_markets(self):
        a=row()
        b=row(market="spread",side="home",game_start_utc="2026-11-15T21:00:00Z")
        o=bias_analysis([a,b])
        self.assertEqual(o["accepted"],0)
        self.assertEqual(o["conflicting_event_clock_rows"],2)
    def test_training_and_result_times_require_valid_order(self):
        a=row(fitted_until_utc="2026-11-15T12:00:00Z")
        b=row(event_id="E2",settled_utc="2026-11-15T19:00:00Z")
        o=bias_analysis([a,b])
        self.assertEqual(o["accepted"],0)
    def test_no_pooling_unverified_and_complete_chronology(self):
        a=row(); b=row(event_id="E2"); b.pop("fitted_until_utc"); b.pop("settled_utc")
        o=bias_analysis([a,b])
        self.assertEqual(o["accepted"],2)
        self.assertEqual(o["missing_fit_or_final_clock_rows"],1)
        self.assertEqual(len([x for x in o["groups"] if x["dimension"]=="sport"]),2)
    def test_nonfinite_error_not_admitted(self):
        o=bias_analysis([row(actual_value="1e308",projected_mean="-1e308")])
        self.assertEqual(o["accepted"],0)
