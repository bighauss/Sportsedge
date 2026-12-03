"""Offline tests for the free-plan DK capture (no network, fake API)."""
import datetime as dt, json, os, tempfile, unittest
from research.proj_capture import dk_capture as C

NOW = dt.datetime(2026, 12, 6, 17, 50, tzinfo=dt.timezone.utc)


def fake(remaining=300, used=200, last=4, events=None, charge=None):
    calls = []
    events = events if events is not None else [
        {"id": "e1", "commence_time": "2026-12-06T18:00:00Z", "sport_key": "americanfootball_nfl", "home_team": "H", "away_team": "A"},
        {"id": "e2", "commence_time": "2026-12-06T21:05:00Z", "sport_key": "americanfootball_nfl", "home_team": "H2", "away_team": "A2"}]
    state = dict(remaining=remaining, used=used)

    def get(path, params, key):
        calls.append(path)
        assert key == "k"
        if path == "/sports/" or path.endswith("/events"):
            body = b"[]" if path == "/sports/" else json.dumps(events).encode()
            return body, dict(remaining=state["remaining"], used=state["used"], last=0)
        c = charge if charge is not None else last
        state["remaining"] -= c; state["used"] += c
        ev = {"id": "e1", "commence_time": "2026-12-06T18:00:00Z", "sport_key": "americanfootball_nfl", "home_team": "H", "away_team": "A",
              "bookmakers": [{"key": "draftkings", "markets": [{"key": "player_receptions", "last_update": "2026-12-06T17:49:00Z", "outcomes": [
                  {"name": "Over", "description": "P One", "point": 4.5, "price": -120},
                  {"name": "Under", "description": "P One", "point": 4.5, "price": -105},
                  {"name": "Over", "description": "P Two", "point": 2.5, "price": 110}]}]},
                  {"key": "fanduel", "markets": []}]}
        return json.dumps(ev).encode(), dict(remaining=state["remaining"], used=state["used"], last=c)
    return get, calls


class Capture(unittest.TestCase):
    def test_only_window_events_paid_and_rows_flagged(self):
        get, calls = fake()
        with tempfile.TemporaryDirectory() as d:
            log = C.run("nfl_props", d, "k", now=NOW, get=get)
            rows = [json.loads(l) for l in open(os.path.join(d, "rows.jsonl"))]
        self.assertEqual(log["paid_calls"], 1)                 # e2 is outside [now+2m, now+17m)
        self.assertEqual(log["credits_charged"], 4)
        self.assertEqual([r["pairing"] for r in rows], ["PAIRED", "PAIRED", "UNPAIRED"])
        self.assertTrue(all(r["timing"] == "PREGAME" and r["book"] == "draftkings" for r in rows))
        self.assertEqual(len({r["payload_sha256"] for r in rows}), 1)

    def test_reserve_stop_before_paid_call(self):
        get, calls = fake(remaining=103, used=397)
        with tempfile.TemporaryDirectory() as d, self.assertRaises(C.QuotaStop):
            C.run("nfl_props", d, "k", now=NOW, get=get)
        self.assertFalse(any("/odds" in c for c in calls))

    def test_target_stop(self):
        with self.assertRaises(C.QuotaStop):
            C.check_budget(dict(remaining=300, used=398, last=0), 4)
        C.check_budget(dict(remaining=300, used=396, last=0), 4)

    def test_missing_headers_stop(self):
        with self.assertRaises(C.QuotaStop):
            C.check_budget(dict(remaining=None, used=1, last=0), 2)

    def test_overcharge_aborts(self):
        get, _ = fake(charge=8)
        with tempfile.TemporaryDirectory() as d, self.assertRaises(C.QuotaStop):
            C.run("nfl_props", d, "k", now=NOW, get=get)

    def test_dry_run_spends_nothing(self):
        get, calls = fake()
        with tempfile.TemporaryDirectory() as d:
            log = C.run("cbb_lines", d, "k", now=NOW, dry_run=True, get=get)
        self.assertEqual((log["paid_calls"], log["credits_planned"]), (0, 2))
        self.assertEqual(calls, ["/sports/"])

    def test_not_pregame_flag(self):
        ev = {"id": "x", "commence_time": "2026-12-06T17:40:00Z", "bookmakers": [{"key": "draftkings", "markets": [
            {"key": "totals", "outcomes": [{"name": "Over", "point": 140.5, "price": -110}, {"name": "Under", "point": 140.5, "price": -110}]}]}]}
        rows = C.flatten(ev, NOW, "s")
        self.assertTrue(all(r["timing"] == "NOT_PREGAME" for r in rows) and len(rows) == 2)

    def test_spread_pairs_by_abs_point(self):
        ev = {"id": "x", "commence_time": "2026-12-06T23:00:00Z", "bookmakers": [{"key": "draftkings", "markets": [
            {"key": "spreads", "outcomes": [{"name": "H", "point": -3.5, "price": -110}, {"name": "A", "point": 3.5, "price": -110}]}]}]}
        self.assertEqual([r["pairing"] for r in C.flatten(ev, NOW, "s")], ["PAIRED", "PAIRED"])

    def test_digits_only_headers(self):
        self.assertIsNone(C._digits("4\u06632"))      # Arabic-Indic digit refused
        self.assertIsNone(C._digits("4a2")); self.assertIsNone(C._digits("")); self.assertIsNone(C._digits("1234567890"))
        self.assertEqual(C._digits(" 42 "), 42)


if __name__ == "__main__":
    unittest.main()
