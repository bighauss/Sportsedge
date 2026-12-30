"""Regression tests for the independent NOT PASS on PR #883 at 6bedc0fa (#687 comment 8222199669).

Seven controls failed there: future provider updates marked pregame (2), a single-event request that includes
prohibited alternates and alternate-only rows that yield a paper candidate (2), stale/future observations that
yield a candidate (2), and differing event IDs with identical labels/start joined (1). All data is invented; no network.
"""
import copy, json, os, sys, unittest
from datetime import datetime, timezone
from unittest import mock

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]
import book_check as K  # noqa: E402
import odds_feed as F  # noqa: E402

START = "2027-01-02T00:00:00Z"
CAPTURED = "2027-01-01T18:00:00.000000Z"
NOW = datetime(2027, 1, 1, 18, 5, tzinfo=timezone.utc)
BOOKS = ("draftkings", "fanduel", "betmgm", "bovada")


def spread_market(key="spreads", seen="2027-01-01T18:00:00Z", home=-110, away=-110, line=3.5):
    return {"key": key, "last_update": seen, "outcomes": [
        {"name": "Blue Jays", "price": away, "point": -line}, {"name": "Red Hawks", "price": home, "point": line}]}


def event(markets_by_book, event_id="e1", book_seen="2027-01-01T18:00:00Z"):
    return {"id": event_id, "sport_key": "basketball_ncaab", "commence_time": START,
            "home_team": "Red Hawks", "away_team": "Blue Jays",
            "bookmakers": [{"key": k, "title": k, "last_update": book_seen, "markets": copy.deepcopy(v)}
                           for k, v in markets_by_book.items()]}


def candidate_board(dk_id="e1", other_id="e1", seen="2027-01-01T18:00:00Z", dk_key="spreads", other_key="spreads"):
    """DraftKings +108 on the home side against three books at -110: a candidate when everything else is sound."""
    dk = event({"draftkings": [spread_market(dk_key, seen, home=108, away=-130)]}, dk_id)
    others = event({b: [spread_market(other_key, seen)] for b in BOOKS[1:]}, other_id)
    merged = dict(dk, bookmakers=dk["bookmakers"] + others["bookmakers"])
    return merged, dk, others


def statuses(dk_events, other_events, now=NOW):
    dk, _, _ = F.rows(dk_events, "dk.json")
    _, others, _ = F.rows(other_events, "others.json")
    return [r["status"] for r in K.check(dk, others, now)[0]]


class Service:
    def __init__(self, doc):
        self.doc, self.calls = doc, []

    def __call__(self, path, params, key):
        self.calls.append((path, params))
        if params is None:
            return b"[]", {"remaining": 438, "used": 62, "last": 0}
        return json.dumps(self.doc).encode(), {"remaining": 420, "used": 80, "last": 1}


class Review883(unittest.TestCase):
    def stamped(self, ev, captured=CAPTURED):
        return F.stamped_rows([ev], "CBB", captured, "0" * 64)

    # --- future provider updates marked pregame (2) ---
    def test_market_update_after_capture_is_never_pregame(self):
        rows, left = self.stamped(event({"draftkings": [spread_market(seen="2027-01-01T18:30:00Z")]}))
        self.assertEqual(rows, [])
        self.assertEqual([x["reason"] for x in left], ["OBSERVED_AFTER_CAPTURE"])

    def test_book_update_after_capture_is_never_pregame(self):
        rows, left = self.stamped(event({"draftkings": [spread_market()]}, book_seen="2027-01-01T18:30:00Z"))
        self.assertEqual(rows, [])
        self.assertEqual([x["reason"] for x in left], ["OBSERVED_AFTER_CAPTURE"])

    # --- alternates (2) ---
    def test_single_event_request_never_asks_for_alternates(self):
        for sport in ("CBB", "CFB", "NFL"):
            svc = Service(dict(event({"draftkings": [spread_market()]}), id="abc123"))
            with self.subTest(sport=sport), mock.patch.dict(os.environ, {"ODDS_API_KEY": "test-only", "GITHUB_ACTIONS": "false"}):
                import tempfile
                with tempfile.TemporaryDirectory() as d:
                    try:
                        F.fetch(sport, d + "/p", "abc123", get=svc, owner_request="run it")
                    except F.QuotaStop:
                        pass
            asked = svc.calls[1][1]["markets"].split(",")
            self.assertFalse([m for m in asked if "alternate" in m], (sport, asked))
        self.assertFalse([m for m in F.ONE_GAME if "alternate" in m])

    def test_alternate_only_rows_never_yield_a_candidate(self):
        merged, dk, others = candidate_board(dk_key="alternate_spreads", other_key="alternate_spreads")
        self.assertNotIn("CANDIDATE", statuses([dk], [others]))
        rows, left = self.stamped(merged)
        self.assertEqual(rows, [])
        self.assertTrue(left and all("NO_ALTS" in x["reason"] for x in left), left)
        # book_check itself refuses a row labelled as an alternate line
        base = dict(sport="CBB", event_id="e1", game="Blue Jays @ Red Hawks", start_utc=START, market="alternate spreads",
                    side_a="Red Hawks", line_a="+3.5", price_a="108", side_b="Blue Jays", line_b="-3.5", price_b="-130",
                    seen_utc="2027-01-01T18:00:00Z", screenshot="x")
        alt_dk = [base]
        alt_others = [dict(base, market="Alt Spread", price_a="-110", price_b="-110", book=b) for b in BOOKS[1:]]
        res, dropped = K.check(alt_dk, alt_others, NOW)
        self.assertNotIn("CANDIDATE", [r["status"] for r in res])

    # --- stale / future observations yield a candidate (2) ---
    def test_stale_observations_never_yield_a_candidate(self):
        _, dk, others = candidate_board(seen="2027-01-01T17:00:00Z")     # 65 minutes before evaluation
        self.assertNotIn("CANDIDATE", statuses([dk], [others]))

    def test_future_observations_never_yield_a_candidate(self):
        _, dk, others = candidate_board(seen="2027-01-01T18:30:00Z")     # 25 minutes after evaluation, before tip
        self.assertNotIn("CANDIDATE", statuses([dk], [others]))

    def test_stale_or_future_stamped_rows_are_never_pregame(self):
        rows, left = self.stamped(event({"draftkings": [spread_market(seen="2027-01-01T17:00:00Z")]}))
        self.assertTrue(all(r["timing"] != "PREGAME" for r in rows), rows)

    # --- differing event IDs (1) ---
    def test_differing_event_ids_with_same_labels_and_start_are_not_joined(self):
        _, dk, others = candidate_board(dk_id="e1", other_id="e2")
        self.assertNotIn("CANDIDATE", statuses([dk], [others]))

    def test_missing_event_id_is_never_joined(self):
        _, dk, others = candidate_board()
        d, _, _ = F.rows([dk], "dk.json")
        _, o, _ = F.rows([others], "o.json")
        for r in d + o:
            r.pop("event_id")
        self.assertNotIn("CANDIDATE", [r["status"] for r in K.check(d, o, NOW)[0]])

    # --- control: a sound board still yields its candidate ---
    def test_sound_board_still_yields_a_candidate(self):
        _, dk, others = candidate_board()
        self.assertIn("CANDIDATE", statuses([dk], [others]))
        rows, left = self.stamped(dk)
        self.assertEqual((len(rows), left), (2, []))
        self.assertEqual({r["timing"] for r in rows}, {"PREGAME"})


if __name__ == "__main__":
    unittest.main()
