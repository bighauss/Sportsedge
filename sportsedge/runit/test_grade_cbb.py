"""Grade it CBB: adversarial settlement checks. PAPER / 0u.

Every price here is a synthetic test value, not a captured DraftKings price.
"""
import hashlib
import json
import unittest

from sportsedge.runit import test_dispatch as TD
from sportsedge.runit.dispatch import dispatch

GAME = "401700001"
TIP = "2026-12-15T01:00:00Z"


def _card(markets, status="PRICED_PAPER"):
    return {"rows": [{"game_id": GAME, "season": "2027", "tipoff_utc": TIP, "status": "PROJECTED",
                      "home_team_id": "HOME1", "away_team_id": "AWAY1",
                      "markets": [{"market": m, "status": st or status,
                                   "quote": {"price_a": -110, "price_b": -110, "line": line}}
                                  for m, line, st in markets]}]}


def _event(**over):
    event = {"sport": "CBB", "status": "final", "event_id": GAME, "season": 2027,
             "start_utc": "2026-12-15T01:05:00Z", "home_team": "Home U", "away_team": "Away U",
             "home_team_id": "HOME1", "away_team_id": "AWAY1",
             "home_score": 75, "away_score": 70,
             # Home leads the first half 35-33; the game goes to overtime 67-67, home wins OT 8-3.
             "home_periods": [35, 32, 8], "away_periods": [33, 34, 3]}
    event.update(over)
    return event


def _doc(source, events, **over):
    hosts = {"espn": "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/summary",
             "cbbd": "https://api.collegebasketballdata.com/games"}
    doc = {"sport": "CBB", "source": source, "events": events,
           "retrieved_url": hosts.get(source, "https://example.invalid/x"),
           "payload_sha256": hashlib.sha256(source.encode()).hexdigest()}
    doc.update(over)
    return json.dumps(doc).encode()


class GradeItCBB(unittest.TestCase):
    setUp = TD.Dispatch.setUp
    tearDown = TD.Dispatch.tearDown

    def _receipt(self, markets, extra=None):
        import sportsedge.runit.dispatch as D
        card = _card(markets)
        real = D._execute_cbb

        def fake(_doc):
            paper, offers = D._cbb_paper(card, extra)
            return {"runner": "cbb_run_it.build", "hold": "PAPER_NOT_CERTIFIED", "projections": None,
                    "probabilities": None, "ranking": [], "card": None, "paper_rows": paper,
                    "offer_rows": offers}
        D._execute_cbb = fake
        try:
            inputs = json.dumps({"capture": "fixture", "n": len(markets),
                                 "m": [m for m, _, _ in markets]}).encode()
            got = dispatch(**TD._pins("CBB", TD.SECRET, inputs))
        finally:
            D._execute_cbb = real
        from pathlib import Path
        return got, (Path(self.reg) / got["request_key"]).read_bytes()

    def _grade(self, raw, primary, second, **extra):
        from sportsedge.runit.grade import grade
        return grade("CBB", agent_id="grok-build", agent_token=TD.TOKENS["grok-build"],
                     card_sha256=hashlib.sha256(raw).hexdigest(), card_bytes=raw,
                     primary_sha256=hashlib.sha256(primary).hexdigest(), primary_bytes=primary,
                     second_sha256=hashlib.sha256(second).hexdigest(), second_bytes=second, **extra)

    def _private(self, got):
        return json.loads((self.home.root / "grades" / got["request_key"]).read_text())

    def test_full_game_and_first_half_settle_with_overtime_rules(self):
        first, raw = self._receipt([("spread", -3.5, None), ("total", 140.5, "PASS"),
                                    ("moneyline", None, None), ("1h_spread", -1.5, None),
                                    ("1h_total", 68.5, None), ("1h_ml", None, None),
                                    ("team_total_home", 72.5, None), ("alt_spread", -5.0, None)])
        got = self._grade(raw, _doc("espn", [_event()]), _doc("cbbd", [_event()]))
        self.assertEqual(got["status"], "PAPER", got)
        res = {(r["market"], r["side"]): r["result"] for r in got["rows"]}
        self.assertEqual(res[("spread", "home")], "W")      # 75-70 covers -3.5 (OT counts)
        self.assertEqual(res[("spread", "away")], "L")
        self.assertEqual(res[("total", "over")], "W")       # 145 > 140.5, OT counts
        self.assertEqual(res[("moneyline", "home")], "W")
        self.assertEqual(res[("1h_spread", "home")], "W")   # 35-33, OT excluded
        self.assertEqual(res[("1h_total", "under")], "W")   # 35+33=68 < 68.5, OT excluded
        self.assertEqual(res[("1h_ml", "home")], "W")
        self.assertEqual(res[("team_total_home", "over")], "W")
        self.assertEqual(res[("alt_spread", "home")], "P")  # 5-point margin at -5 pushes
        # Nothing on a CBB receipt is on_card, so every row is shadow and nothing counts.
        self.assertEqual(got["graded"], 0)
        self.assertEqual(got["shadow"], got["attempted"])
        self.assertTrue(all(r["counted"] is False and r["status"] for r in got["rows"]))
        blob = json.dumps(got)
        self.assertNotIn("profit_units", blob)
        self.assertNotIn("-110", blob)
        self.assertNotIn("units", blob)

    def test_first_half_total_under_and_overtime_excluded(self):
        _first, raw = self._receipt([("1h_total", 68.5, None)])
        got = self._grade(raw, _doc("espn", [_event()]), _doc("cbbd", [_event()]))
        res = {r["side"]: r["result"] for r in got["rows"]}
        self.assertEqual(res, {"over": "L", "under": "W"})

    def test_rematch_with_the_same_id_but_another_date_holds(self):
        _first, raw = self._receipt([("spread", -3.5, None)])
        later = _event(start_utc="2027-02-20T01:00:00Z")
        got = self._grade(raw, _doc("espn", [later]), _doc("cbbd", [later]))
        self.assertIn("EVENT_IDENTITY_MISMATCH", got["hold_reasons"])
        other_season = _event(season=2026)
        got = self._grade(raw, _doc("espn", [other_season]), _doc("cbbd", [other_season]))
        self.assertIn("EVENT_IDENTITY_MISMATCH", got["hold_reasons"])
        bare = {k: v for k, v in _event().items() if k != "start_utc"}
        got = self._grade(raw, _doc("espn", [bare]), _doc("cbbd", [bare]))
        self.assertIn("EVENT_IDENTITY_UNVERIFIED", got["hold_reasons"])
        self.assertFalse((self.home.root / "grades").exists() and any((self.home.root / "grades").iterdir()))

    def test_reversed_team_ids_are_not_stored(self):
        _first, raw = self._receipt([("spread", -3.5, None)])
        flipped = _event(home_team_id="AWAY1", away_team_id="HOME1")
        got = self._grade(raw, _doc("espn", [flipped]), _doc("cbbd", [flipped]))
        self.assertIn("EVENT_IDENTITY_MISMATCH", got["hold_reasons"])
        one = _event()
        got = self._grade(raw, _doc("espn", [one]), _doc("cbbd", [flipped]))
        self.assertIn("EVENT_IDENTITY_MISMATCH", got["hold_reasons"])
        missing = {k: v for k, v in _event().items() if k != "home_team_id"}
        got = self._grade(raw, _doc("espn", [missing]), _doc("cbbd", [missing]))
        self.assertIn("EVENT_IDENTITY_UNVERIFIED", got["hold_reasons"])
        self.assertFalse((self.home.root / "grades").exists() and any((self.home.root / "grades").iterdir()))

    def test_a_held_period_stays_ungraded_beside_a_priced_spread(self):
        extra = {"quotes_unmatched": [("Away U @ Home U", "SPREAD",
                                       "UNSUPPORTED_PERIOD: full-game model cannot price period quote")]}
        _first, raw = self._receipt([("spread", -3.5, None)], extra)
        got = self._grade(raw, _doc("espn", [_event()]), _doc("cbbd", [_event()]))
        self.assertEqual(got["status"], "PAPER", got)
        held = [row for row in got["rows"] if row["result"] == "UNGRADED"]
        priced = [row for row in got["rows"] if row["market"] == "spread"]
        self.assertEqual(len(held), 1)
        self.assertEqual(held[0]["reason"], "UNSUPPORTED_PERIOD: full-game model cannot price period quote")
        self.assertFalse(held[0]["counted"])
        self.assertEqual({row["side"]: row["result"] for row in priced}, {"home": "W", "away": "L"})
        self.assertNotIn("-110", json.dumps(got))

    def test_source_lineage(self):
        _first, raw = self._receipt([("spread", -3.5, None)])
        espn = _doc("espn", [_event()])
        relabeled = _doc("cbbd", [_event()], retrieved_url="https://site.api.espn.com/x",
                         payload_sha256=hashlib.sha256(b"espn").hexdigest())
        self.assertIn("SOURCE_LINEAGE_UNVERIFIED", self._grade(raw, espn, relabeled)["hold_reasons"])
        same_payload = _doc("cbbd", [_event()], payload_sha256=hashlib.sha256(b"espn").hexdigest())
        self.assertIn("SECOND_SOURCE_NOT_INDEPENDENT", self._grade(raw, espn, same_payload)["hold_reasons"])
        no_url = json.dumps({"sport": "CBB", "source": "cbbd", "events": [_event()]}).encode()
        self.assertIn("SOURCE_LINEAGE_UNVERIFIED", self._grade(raw, espn, no_url)["hold_reasons"])
        paid = _doc("paid_feed", [_event()])
        self.assertIn("SOURCE_NOT_ALLOWLISTED", self._grade(raw, espn, paid)["hold_reasons"])
        nba = json.dumps({"sport": "NBA", "source": "cbbd", "events": [_event()]}).encode()
        self.assertIn("SOURCE_NOT_ALLOWLISTED", self._grade(raw, espn, nba)["hold_reasons"])
        spaced = espn + b" "
        self.assertIn("SECOND_SOURCE_NOT_INDEPENDENT", self._grade(raw, espn, spaced)["hold_reasons"])
        self.assertFalse((self.home.root / "grades").exists() and any((self.home.root / "grades").iterdir()))

    def test_not_final_tied_postponed_are_not_stored_and_later_grade(self):
        _first, raw = self._receipt([("spread", -3.5, None)])
        live = _event(status="in_progress")
        held = self._grade(raw, _doc("espn", [live]), _doc("cbbd", [live]))
        self.assertIn("GRADE_NOT_FINAL", held["hold_reasons"])
        self.assertIn("EVENT_NOT_FINAL", held["hold_reasons"])
        tied = _event(home_score=70, away_score=70, home_periods=[35, 35], away_periods=[33, 37])
        held = self._grade(raw, _doc("espn", [tied]), _doc("cbbd", [tied]))
        self.assertIn("TIED_FINAL_IMPOSSIBLE_CBB", held["hold_reasons"])
        post = _event(status="postponed")
        held = self._grade(raw, _doc("espn", [post]), _doc("cbbd", [post]))
        self.assertIn("EVENT_POSTPONED_BOOK_RULE_REVIEW_REQUIRED", held["hold_reasons"])
        final = self._grade(raw, _doc("espn", [_event()]), _doc("cbbd", [_event()]))
        self.assertEqual(final["status"], "PAPER")
        self.assertEqual({r["result"] for r in final["rows"]}, {"W", "L"})

    def test_two_alternate_lines_of_one_market_do_not_collide(self):
        _first, raw = self._receipt([("alt_spread", -2.5, None), ("alt_spread", -7.5, None)])
        got = self._grade(raw, _doc("espn", [_event()]), _doc("cbbd", [_event()]))
        self.assertEqual(got["status"], "PAPER", got)
        res = {(r["side"], r["result"]) for r in got["rows"]}
        # Home by 5: -2.5 covers, -7.5 does not.
        self.assertEqual(len(got["rows"]), 4)
        self.assertEqual(res, {("home", "W"), ("away", "L"), ("home", "L"), ("away", "W")})

    def test_cancelled_is_void(self):
        _first, raw = self._receipt([("spread", -3.5, None)])
        gone = _event(status="cancelled")
        got = self._grade(raw, _doc("espn", [gone]), _doc("cbbd", [gone]))
        self.assertEqual({r["result"] for r in got["rows"]}, {"VOID"})

    def test_unsupported_market_holds_the_row(self):
        _first, raw = self._receipt([("spread", -3.5, None), ("2h_spread", -1.5, None)])
        got = self._grade(raw, _doc("espn", [_event()]), _doc("cbbd", [_event()]))
        bad = [r for r in got["rows"] if r["market"] == "2h_spread"]
        self.assertEqual([(r["result"], r["reason"]) for r in bad], [("UNGRADED", "MARKET_UNSUPPORTED")])

    def test_source_order_duplicate_and_correction_history(self):
        from sportsedge.runit.grade import correction_history
        first, raw = self._receipt([("spread", -3.5, None)])
        espn, cbbd = _doc("espn", [_event()]), _doc("cbbd", [_event()])
        got = self._grade(raw, espn, cbbd)
        again = self._grade(raw, cbbd, espn)
        self.assertTrue(again["duplicate"])
        self.assertEqual(again["rows"], got["rows"])
        fixed = _event(home_score=72, home_periods=[35, 29, 8])   # stat correction: margin 2
        espn2 = _doc("espn", [fixed], payload_sha256=hashlib.sha256(b"espn2").hexdigest())
        cbbd2 = _doc("cbbd", [fixed], payload_sha256=hashlib.sha256(b"cbbd2").hexdigest())
        self.assertIn("GRADE_ALREADY_RECORDED", self._grade(raw, espn2, cbbd2)["hold_reasons"])
        self.assertIn("CORRECTION_REASON_INVALID",
                      self._grade(raw, espn2, cbbd2, correction_reason="because")["hold_reasons"])
        corrected = self._grade(raw, espn2, cbbd2, correction_reason="STAT_CORRECTION")
        self.assertEqual(corrected["version"], 2)
        self.assertEqual({(r["side"], r["result"]) for r in corrected["rows"]},
                         {("home", "L"), ("away", "W")})
        original = (self.home.root / "grades" / first["request_key"]).read_bytes()
        self.assertEqual(corrected["supersedes_sha256"], hashlib.sha256(original).hexdigest())
        self.assertTrue(self._grade(raw, cbbd2, espn2)["duplicate"])
        self.assertIn("SOURCES_SUPERSEDED", self._grade(raw, espn, cbbd)["hold_reasons"])
        self.assertIn("CORRECTION_NO_CHANGE",
                      self._grade(raw, _doc("espn", [fixed], payload_sha256=hashlib.sha256(b"e3").hexdigest()),
                                  _doc("cbbd", [fixed], payload_sha256=hashlib.sha256(b"c3").hexdigest()),
                                  correction_reason="DATA_ERROR")["hold_reasons"])
        hist = correction_history(first["request_key"], agent_id="grok-bot", agent_token=TD.TOKENS["grok-bot"])
        self.assertEqual([e["version"] for e in hist["corrections"]], [2])
        log = self.home.root / "grades" / (first["request_key"] + ".history")
        log.write_bytes(log.read_bytes().replace(b"STAT_CORRECTION", b"DATA_ERROR"))
        broken = correction_history(first["request_key"], agent_id="grok-bot", agent_token=TD.TOKENS["grok-bot"])
        self.assertIn("HISTORY_CHAIN_BROKEN", broken["hold_reasons"])

    def test_private_ledger_counts_only_on_card_rows(self):
        from sportsedge.runit.grade import performance
        _a, raw = self._receipt([("spread", -3.5, "on_card"), ("total", 140.5, "PASS"),
                                 ("moneyline", None, "negative_ev")])
        self._grade(raw, _doc("espn", [_event()]), _doc("cbbd", [_event()]))
        led = performance(agent_id="grok-bot", agent_token=TD.TOKENS["grok-bot"], sport="CBB")
        self.assertEqual(led["status"], "PRIVATE_LEDGER")
        self.assertEqual(list(led["markets"]), ["CBB:spread"])
        spread = led["markets"]["CBB:spread"]
        # Both sides of the one on_card market are counted: one W, one L, at 1u each.
        self.assertEqual((spread["W"], spread["L"], spread["risked_u"]), (1, 1, 2))
        self.assertEqual(led["shadow_rows_excluded"], 4)
        self.assertEqual(led["official_counted"], 0)
        self.assertEqual(performance(agent_id="grok-bot", agent_token="nope")["status"], "HOLD")


if __name__ == "__main__":
    unittest.main()
