"""Synthetic tests for PGA research-only market receipt admission."""
import unittest
from market_preflight import preflight, MARKETS

def row(**kw):
    x = dict(event_id="tournament-1", player_id="pga-1", market="outright",
             source="SYNTHETIC", captured_utc="2026-11-15T12:00:00Z",
             start_utc="2026-11-16T12:00:00Z", odds_american="+2500",
             line="0", side="yes", round="tournament", source_hash="a"*64)
    x.update(kw)
    return x

class TestPgaPreflight(unittest.TestCase):
    def test_valid_is_not_a_bet(self):
        r=preflight([row()])
        self.assertEqual(len(r["accepted"]),1)
        self.assertEqual(r["betting_status"],"PAPER_0U")
        self.assertEqual(r["model_status"],"NO_VALIDATED_PGA_MODEL")
    def test_all_markets_admitted(self):
        r=preflight([row(market=m) for m in sorted(MARKETS)])
        self.assertEqual(len(r["accepted"]),len(MARKETS))
    def test_future_capture_blocked(self):
        self.assertIn("NOT_PRESTART",preflight([row(captured_utc="2026-11-17T12:00:00Z")])["blocked"][0]["reasons"])
    def test_missing_receipt_blocked(self):
        self.assertIn("INVALID_SOURCE_HASH",preflight([row(source_hash="bad")])["blocked"][0]["reasons"])
    def test_bad_price_and_line(self):
        r=preflight([row(odds_american="0",line="nan")])
        self.assertEqual(set(r["blocked"][0]["reasons"]),{"INVALID_ODDS","INVALID_LINE"})
    def test_unsupported_market_blocked(self):
        self.assertIn("UNKNOWN_MARKET",preflight([row(market="imaginary")])["blocked"][0]["reasons"])
    def test_one_offer_written_two_ways_is_a_collision(self):
        """Regression: line 68.5 and 68.50 passed as two offers, both accepted at different prices."""
        a=row(market="round_score",line="68.5",round="R1",side="over",odds_american="-110")
        for other in (dict(line="68.50"),dict(line=68.5),dict(side="OVER"),dict(source="synthetic "),dict(round="r1"),
                      dict(player_id=" pga-1"),dict(captured_utc="2026-11-15T12:00:00.000Z")):
            r=preflight([a,{**a,"odds_american":"+140",**other}])
            self.assertEqual(r["accepted"],[],other)
            self.assertTrue(all("DUPLICATE_SNAPSHOT_COLLISION" in b["reasons"] for b in r["blocked"]))
        self.assertEqual(len(preflight([a,{**a,"line":"69.5"}])["accepted"]),2)
    def test_retains_all_blocked(self):
        r=preflight([row(market="fake"),row(odds_american="bad")])
        self.assertEqual(len(r["blocked"]),2)
    def test_fractional_price_not_truncated(self):
        for bad in (150.5, True, "150.5", " 150", "nan"):
            with self.subTest(bad=bad):
                self.assertIn("INVALID_ODDS", preflight([row(odds_american=bad)])["blocked"][0]["reasons"])
    def test_duplicate_collision_quarantines_both(self):
        a=row(odds_american="+2500")
        b=row(odds_american="+2300")
        for ordered in ([a,b], [b,a]):
            result=preflight(ordered)
            self.assertEqual(len(result["accepted"]),0)
            self.assertEqual(len(result["blocked"]),2)
            self.assertTrue(all("DUPLICATE_SNAPSHOT_COLLISION" in x["reasons"] for x in result["blocked"]))
    def test_distinct_capture_times_remain_separate(self):
        result=preflight([row(),row(captured_utc="2026-11-15T13:00:00Z")])
        self.assertEqual(len(result["accepted"]),2)
    def test_generator_input_cannot_bypass_admission_or_duplicates(self):
        items = [row(odds_american="+2500"), row(odds_american="+2300")]
        listed = preflight(items)
        streamed = preflight(iter(items))
        self.assertEqual(streamed, listed)
        self.assertEqual(len(streamed["accepted"]), 0)
        self.assertEqual(len(streamed["blocked"]), 2)

    def test_missing_and_malformed(self):
        self.assertEqual(len(preflight([None,{},row(captured_utc="2026-11-15T12:00:00")])["blocked"]),3)

    def test_unhashable_market_blocks_that_row_only(self):
        """Regression: a list-valued market raised TypeError and lost the whole batch."""
        out=preflight([row(),row(market=["top5"])])
        self.assertEqual(len(out["accepted"]),1)
        self.assertIn("UNKNOWN_MARKET",out["blocked"][0]["reasons"])

if __name__=="__main__":
    unittest.main()
