import unittest
from forward_eval import evaluate

def row(**kw):
    x=dict(event_id="pga-event-1",market="make_cut",player_id="golfer-1",
           asof_utc="2026-11-14T12:00:00Z",event_start_utc="2026-11-15T12:00:00Z",
           probability=0.6,outcome=1,source_sha256="a"*64,model_sha256="b"*64)
    x.update(kw)
    return x

class ForwardEvalTests(unittest.TestCase):
    def test_brier_and_log_loss(self):
        r=evaluate([row()])
        self.assertAlmostEqual(r["metrics"]["make_cut"]["brier"],0.16)
        self.assertEqual(r["unit_status"],"PAPER_0U")
        self.assertTrue(r["metrics"]["make_cut"]["small_sample"])
    def test_collision_both_blocked(self):
        r=evaluate([row(probability=0.1),row(probability=0.9)])
        self.assertEqual(r["accepted"],0)
        self.assertEqual(len(r["blocked"]),2)
    def test_different_snapshots_distinct(self):
        r=evaluate([row(),row(asof_utc="2026-11-14T13:00:00Z")])
        self.assertEqual(r["accepted"],2)
    def test_post_start_blocked(self):
        self.assertIn("NOT_PREGAME",evaluate([row(asof_utc="2026-11-16T12:00:00Z")])["blocked"][0]["reasons"])
    def test_nonfinite_blocked(self):
        self.assertIn("INVALID_PROBABILITY",evaluate([row(probability=float("nan"))])["blocked"][0]["reasons"])
    def test_bad_outcome_blocked(self):
        self.assertIn("INVALID_OUTCOME",evaluate([row(outcome=True)])["blocked"][0]["reasons"])
    def test_invalid_hash_blocked(self):
        self.assertIn("INVALID_SOURCE_SHA256",evaluate([row(source_sha256="bad")])["blocked"][0]["reasons"])
    def test_bad_row_retained(self):
        self.assertEqual(len(evaluate([None,{}])["blocked"]),2)

    def test_blank_market_or_player_id_blocked(self):
        r1 = evaluate([row(market="   ")])
        self.assertEqual(r1["accepted"], 0)
        self.assertIn("INVALID_MARKET", r1["blocked"][0]["reasons"])
        r2 = evaluate([row(player_id="")])
        self.assertEqual(r2["accepted"], 0)
        self.assertIn("INVALID_PLAYER_ID", r2["blocked"][0]["reasons"])

    def test_metrics_order_deterministic_under_row_permutation(self):
        r_a = row(event_id="e1", market="top10", player_id="p1", probability=0.3, outcome=0)
        r_b = row(event_id="e1", market="make_cut", player_id="p1", probability=0.7, outcome=1)
        out1 = evaluate([r_a, r_b])
        out2 = evaluate([r_b, r_a])
        self.assertEqual(list(out1["metrics"].keys()), ["make_cut", "top10"])
        self.assertEqual(list(out2["metrics"].keys()), ["make_cut", "top10"])
        self.assertEqual(out1["metrics"], out2["metrics"])

    def test_one_pass_iterator_keeps_the_denominator(self):
        """Regression: a generator was consumed by the duplicate scan, so every row vanished
        (accepted 0, blocked []) with no reason."""
        rows = [row(), row(event_id="e2", outcome=5)]
        self.assertEqual(evaluate(iter(rows)), evaluate(rows))
        self.assertEqual((evaluate(iter(rows))["accepted"], len(evaluate(iter(rows))["blocked"])), (1, 1))

    def test_one_golfer_cannot_both_make_and_miss_the_cut(self):
        """Regression: two snapshots of one bet with outcomes 1 and 0 were both scored."""
        out = evaluate([row(outcome=1), row(asof_utc="2026-11-14T13:00:00Z", outcome=0), row(player_id="golfer-2")])
        self.assertEqual(out["accepted"], 1)
        self.assertEqual([b["reasons"] for b in out["blocked"]], [["OUTCOME_CONTRADICTS_ITSELF"]]*2)
        bad = evaluate([row(outcome=1), row(asof_utc="2026-11-14T13:00:00Z", outcome=None)])
        self.assertEqual(bad["accepted"], 1)

    def test_same_moment_written_two_ways_is_a_collision(self):
        """Regression: 12:00:00Z and 12:00:00.000Z were two snapshots, so one forecast counted twice."""
        for other in ("2026-11-14T12:00:00.000Z", "2026-11-14T12:00Z"):
            out = evaluate([row(), row(asof_utc=other)])
            self.assertEqual((out["accepted"], len(out["blocked"])), (0, 2))
        self.assertEqual(evaluate([row(), row(player_id=" golfer-1")])["accepted"], 0)

    def test_unhashable_identity_blocks_that_row_only(self):
        """Regression: one list-valued id raised TypeError and lost the whole ledger."""
        out = evaluate([row(), row(event_id=["e2"])])
        self.assertEqual(out["accepted"], 1)
        self.assertIn("INVALID_EVENT", out["blocked"][0]["reasons"])

if __name__=="__main__":
    unittest.main()
