"""Tests for CBB #333 cross-book reciprocal quote guard wrapper (frozen CBB model untouched). PAPER / 0u."""
from __future__ import annotations

import itertools
import json
import unittest

from models.cbb import cbb_reciprocal_quote_guard as G
from models.cbb import sportsedge_cbb_model as F


def _quote(
    gid="G1",
    market="spread",
    side="home",
    line=-4.5,
    price=-110,
    book="DK",
    period="FG",
    captured_utc="2026-12-23T18:00:00Z",
    settlement="REG_PLUS_OT",
    provider_event_id="ev-1",
    provider_market_id="mkt-1",
    **extra,
):
    row = {
        "game_id": gid,
        "market": market,
        "side": side,
        "line": line,
        "price_american": price,
        "book": book,
        "period": period,
        "captured_utc": captured_utc,
        "settlement": settlement,
        "provider_event_id": provider_event_id,
        "provider_market_id": provider_market_id,
    }
    row.update(extra)
    return row


class TestCbbReciprocalQuoteGuard(unittest.TestCase):
    def test_cross_book_pair_fails_closed(self):
        home = _quote(side="home", line=-4.5, price=-110, book="DK")
        away = _quote(side="away", line=4.5, price=-108, book="FD")
        # Confirm frozen captured_opposite alone accepts cross-book pair (#333)
        self.assertEqual(F.captured_opposite(home, [home, away]), -108)
        # Guarded wrapper must fail closed
        with self.assertRaises(ValueError) as ctx:
            G.captured_opposite_guarded(home, [home, away])
        self.assertEqual(str(ctx.exception), "MISSING_OR_AMBIGUOUS_SAME_BOOK_OPPOSITE")

    def test_same_book_same_context_succeeds_and_matches_frozen(self):
        home = _quote(side="home", line=-4.5, price=-110, book="dk")
        away = _quote(side="away", line=4.5, price=-108, book=" DK ")
        self.assertEqual(G.captured_opposite_guarded(home, [home, away]), -108)
        self.assertEqual(G.captured_opposite_guarded(away, [home, away]), -110)

    def test_missing_or_mismatched_identity_fields_fail_closed(self):
        base_h = _quote(side="home", line=-4.5, price=-110)
        base_a = _quote(side="away", line=4.5, price=-110)

        # Missing book
        with self.assertRaises(ValueError) as c1:
            G.captured_opposite_guarded(_quote(side="home", book=""), [base_a])
        self.assertEqual(str(c1.exception), "MISSING_BOOK")

        # Missing period
        with self.assertRaises(ValueError) as c2:
            G.captured_opposite_guarded(_quote(side="home", period=""), [base_a])
        self.assertEqual(str(c2.exception), "MISSING_PERIOD")

        # Period mismatch (FG vs H1)
        h1_a = _quote(side="away", line=4.5, price=-110, period="H1")
        with self.assertRaises(ValueError):
            G.captured_opposite_guarded(base_h, [base_h, h1_a])

        # Settlement mismatch
        reg_a = _quote(side="away", line=4.5, price=-110, settlement="REG_ONLY")
        with self.assertRaises(ValueError):
            G.captured_opposite_guarded(base_h, [base_h, reg_a])

        # Provider market ID mismatch
        mkt_a = _quote(side="away", line=4.5, price=-110, provider_market_id="mkt-2")
        with self.assertRaises(ValueError):
            G.captured_opposite_guarded(base_h, [base_h, mkt_a])

        # Capture timestamp missing or mismatched
        with self.assertRaises(ValueError) as c3:
            G.captured_opposite_guarded(_quote(side="home", captured_utc=""), [base_a])
        self.assertEqual(str(c3.exception), "MISSING_OR_INVALID_CAPTURE_TIME")

        late_a = _quote(side="away", line=4.5, price=-110, captured_utc="2026-12-23T18:01:00Z")
        with self.assertRaises(ValueError):
            G.captured_opposite_guarded(base_h, [base_h, late_a])

    def test_permutation_determinism_audit(self):
        rows = [
            _quote(gid="G1", market="spread", side="home", line=-4.5, price=-110, book="DK"),
            _quote(gid="G1", market="spread", side="away", line=4.5, price=-108, book="DK"),
            _quote(gid="G1", market="total", side="over", line=145.5, price=-112, book="DK"),
            _quote(gid="G1", market="total", side="under", line=145.5, price=-108, book="FD"),
        ]
        expected = json.dumps(G.audit_reciprocal_pairs(rows), sort_keys=True)
        for perm in itertools.permutations(rows):
            got = json.dumps(G.audit_reciprocal_pairs(list(perm)), sort_keys=True)
            self.assertEqual(got, expected)
        parsed = json.loads(expected)
        self.assertEqual(len(parsed["paired"]), 2)
        self.assertEqual(len(parsed["rejected"]), 2)


if __name__ == "__main__":
    unittest.main()
