"""The phrase an agent hears is the same dispatcher, or a hold. PAPER / 0u."""
import json
import os
import shutil
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from sportsedge.runit.command import execute, parse
from sportsedge.runit.dispatch import ROOT, WIRED, _code_pin, _head_commit


def _sha(raw: bytes) -> str:
    import hashlib
    return hashlib.sha256(raw).hexdigest()


class Command(unittest.TestCase):
    def test_known_phrases_and_unknowns(self):
        self.assertEqual(parse("Run it NFL")["sport"], "NFL")
        self.assertEqual(parse("  run   it   cbb ")["sport"], "CBB")
        self.assertIsNone(parse("Run it")["sport"])
        self.assertEqual(parse("Run it ALL")["sport"], "ALL")
        self.assertEqual(parse("Grade it")["command"], "grade")
        self.assertIsNone(parse("Grade it")["sport"])
        self.assertEqual(parse("Grade it NFL")["sport"], "NFL")
        self.assertEqual(parse("Grade it ALL")["sport"], "ALL")
        self.assertEqual(parse("Repair it")["command"], "repair")
        self.assertEqual(parse("Show me the final card")["command"], "card")
        self.assertEqual(parse("Show me system status")["command"], "status")
        self.assertEqual(parse("bet the farm")["command"], "unknown")

    def test_repair_grade_and_card_do_not_invent_a_result(self):
        for phrase, reason in (
            ("Repair it", "REPAIR_NOT_AUTHORIZED"),
            ("Grade it", "AGENT_AUTH_UNAVAILABLE"),
            ("Show me the final card", "NO_CERTIFIED_CARD"),
            ("Run it", "SPORT_REQUIRED"),
            ("Run it ALL", "ALL_NOT_ONE_EXECUTION"),
            ("Run it cricket", "UNKNOWN_COMMAND"),
        ):
            got = execute(phrase)
            self.assertEqual(got["official_counted"], 0)
            self.assertIsNone(got["card"])
            self.assertIn(reason, got["hold_reasons"])
            self.assertFalse(got["persisted"])

    def test_audit_without_a_caller_holds(self):
        from sportsedge.runit.test_dispatch import IsolatedHome
        home = IsolatedHome()
        try:
            got = execute("Audit it")
            self.assertIn("UNAUTHORIZED_AUDIT_AGENT", got["hold_reasons"])
            self.assertEqual(got["official_counted"], 0)
            self.assertIsNone(got["card"])
            self.assertFalse(got["certified"])
            self.assertFalse(got["persisted"])
            self.assertNotIn("stored_receipts", got)
        finally:
            home.close()

    def test_audit_of_an_empty_store_is_not_a_grade(self):
        from sportsedge.runit.test_dispatch import IsolatedHome, TOKENS, AUDIT_TOKENS
        home = IsolatedHome()
        os.environ["SPORTSEDGE_RECEIPT_KEY"] = "test-only-receipt-key"
        os.environ["SPORTSEDGE_AGENT_TOKENS"] = json.dumps(TOKENS)
        os.environ["SPORTSEDGE_AUDIT_TOKENS"] = json.dumps(AUDIT_TOKENS)
        try:
            got = execute("Audit it", agent_id="grok-build", agent_token=AUDIT_TOKENS["grok-build"])
            self.assertEqual(got["status"], "REPORT")
            self.assertEqual(got["evidence"], "CLEAN")
            self.assertEqual(got["stored_receipts"], 0)
            self.assertEqual(got["verified_receipts"], 0)
            self.assertEqual(got["official_counted"], 0)
            self.assertIsNone(got["card"])
            self.assertFalse(got["certified"])
            self.assertFalse(got["persisted"])
        finally:
            home.close()
            os.environ.pop("SPORTSEDGE_RECEIPT_KEY", None)
            os.environ.pop("SPORTSEDGE_AGENT_TOKENS", None)
            os.environ.pop("SPORTSEDGE_AUDIT_TOKENS", None)

    def test_grade_it_holds_until_two_independent_sources_verify(self):
        from sportsedge.runit.test_dispatch import TOKENS
        self.assertIn("AGENT_AUTH_UNAVAILABLE", execute("Grade it NFL")["hold_reasons"])
        os.environ["SPORTSEDGE_AGENT_TOKENS"] = json.dumps(TOKENS)
        who = {"agent_id": "grok-build", "agent_token": TOKENS["grok-build"]}
        card, primary, second = b"card-v1", b"primary-final", b"second-final"
        pins = {
            "card_sha256": _sha(card), "card_bytes": card,
            "primary_sha256": _sha(primary), "primary_bytes": primary,
            "second_sha256": _sha(second), "second_bytes": second,
            **who,
        }
        try:
            self.assertIn("UNAUTHORIZED_AGENT", execute("Grade it NFL")["hold_reasons"])
            self.assertIn("SPORT_REQUIRED", execute("Grade it", **who)["hold_reasons"])
            bare = execute("Grade it NFL", **who)
            self.assertIn("MISSING_GRADE_PINS", bare["hold_reasons"])
            self.assertEqual(bare["graded"], 0)
            self.assertFalse(bare["persisted"])
            mismatched = dict(pins, card_bytes=b"other")
            self.assertIn("GRADE_HASH_MISMATCH", execute("Grade it CBB", **mismatched)["hold_reasons"])
            copied = dict(pins, second_bytes=primary, second_sha256=_sha(primary))
            self.assertIn("SECOND_SOURCE_NOT_INDEPENDENT", execute("Grade it CFB", **copied)["hold_reasons"])
            self.assertIn("SPORT_OUT_OF_SCOPE", execute("Grade it NBA", **who)["hold_reasons"])
            self.assertIn("SPORT_OUT_OF_SCOPE", execute("Grade it NHL", **who)["hold_reasons"])
            bundled = execute("Grade it ALL", **pins)
            self.assertIn("ALL_REQUIRES_PER_SPORT_BUNDLES", bundled["hold_reasons"])
            self.assertNotIn("hashes_verified", bundled)
            self.assertNotIn("inputs_verified", bundled)
            held = execute("Grade it CBB", **pins)
            self.assertIn("SOURCE_NOT_ALLOWLISTED", held["hold_reasons"])
            self.assertEqual(held["sports"], ["CBB"])
            self.assertIs(held["hashes_verified"], False)
            self.assertIs(held["sources_independent"], False)
            self.assertNotIn("inputs_verified", held)
            espn = json.dumps({"sport": "NFL", "source": "espn"}).encode()
            other = json.dumps({"sport": "NFL", "source": "nflverse"}).encode()
            paid = json.dumps({"sport": "NFL", "source": "paid_feed"}).encode()
            named = dict(pins, primary_bytes=espn, primary_sha256=_sha(espn),
                         second_bytes=other, second_sha256=_sha(other))
            spaced = espn + b" "
            self.assertIn("SOURCE_NOT_ALLOWLISTED", execute(
                "Grade it NFL", **dict(named, second_bytes=paid, second_sha256=_sha(paid)))["hold_reasons"])
            self.assertIn("SECOND_SOURCE_NOT_INDEPENDENT", execute(
                "Grade it NFL", **dict(named, second_bytes=spaced, second_sha256=_sha(spaced)))["hold_reasons"])
            same = json.dumps({"sport": "NFL", "source": "espn", "n": 2}).encode()
            self.assertIn("SECOND_SOURCE_NOT_INDEPENDENT", execute(
                "Grade it NFL", **dict(named, second_bytes=same, second_sha256=_sha(same)))["hold_reasons"])
            empty = b'{"card": null}'
            empty_pins = dict(named, card_bytes=empty, card_sha256=_sha(empty))
            empty_got = execute("Grade it NFL", **empty_pins)
            self.assertIn("CARD_NOT_IN_RECEIPT", empty_got["hold_reasons"])
            self.assertIs(empty_got["sources_independent"], False)
            event = {"sport": "CBB", "status": "final", "event_id": "C1", "home_score": 80,
                     "away_score": 70, "home_periods": [40, 40], "away_periods": [35, 35]}
            card = json.dumps({"selections": [{
                "sport": "CBB", "market": "spread", "side": "home", "line": -3.5,
                "price": -110, "period": "FG", "event_id": "C1"}]}).encode()
            espn = json.dumps({"sport": "CBB", "source": "espn", "events": [event]}).encode()
            cbbd = json.dumps({"sport": "CBB", "source": "cbbd", "events": [event]}).encode()
            graded = execute("Grade it CBB", **dict(
                who, card_bytes=card, card_sha256=_sha(card),
                primary_bytes=espn, primary_sha256=_sha(espn),
                second_bytes=cbbd, second_sha256=_sha(cbbd)))
            self.assertEqual(graded["status"], "PAPER")
            self.assertEqual(graded["graded"], 1)
            self.assertEqual(graded["held"], 0)
            self.assertEqual(graded["attempted"], 1)
            self.assertEqual(graded["rows"][0]["result"], "W")
            self.assertEqual(graded["official_counted"], 0)
            self.assertEqual(graded["approved_stake_u"], 0)
            self.assertFalse(graded["persisted"])
            self.assertFalse(graded["certified"])
            self.assertIs(graded["sources_independent"], False)
            self.assertIsNone(graded["card"])
            other_score = dict(event, home_score=60)
            conflict = json.dumps({"sport": "CBB", "source": "cbbd", "events": [other_score]}).encode()
            self.assertIn("SOURCE_CONFLICT", execute("Grade it CBB", **dict(
                who, card_bytes=card, card_sha256=_sha(card),
                primary_bytes=espn, primary_sha256=_sha(espn),
                second_bytes=conflict, second_sha256=_sha(conflict)))["hold_reasons"])
            tied = dict(event, home_score=70, away_score=70, home_periods=[35, 35], away_periods=[30, 40])
            tie_a = json.dumps({"sport": "CBB", "source": "espn", "events": [tied]}).encode()
            tie_b = json.dumps({"sport": "CBB", "source": "cbbd", "events": [tied]}).encode()
            tie = execute("Grade it CBB", **dict(
                who, card_bytes=card, card_sha256=_sha(card),
                primary_bytes=tie_a, primary_sha256=_sha(tie_a),
                second_bytes=tie_b, second_sha256=_sha(tie_b)))
            self.assertEqual(tie["rows"][0]["result"], "UNGRADED")
            self.assertEqual(tie["rows"][0]["reason"], "TIED_FINAL_IMPOSSIBLE_CBB")
            self.assertEqual(tie["graded"], 0)
            self.assertEqual(tie["held"], 1)
            self.assertEqual(tie["attempted"], 1)
            self.assertEqual(tie["official_counted"], 0)
            self.assertEqual(held["official_counted"], 0)
            self.assertEqual(held["approved_stake_u"], 0)
            self.assertEqual(held["graded"], 0)
            self.assertIsNone(held["card"])
            self.assertFalse(held["persisted"])
        finally:
            os.environ.pop("SPORTSEDGE_AGENT_TOKENS", None)

    def test_grade_it_voids_a_cancellation_and_holds_an_unsupported_market(self):
        from sportsedge.runit.test_dispatch import TOKENS
        os.environ["SPORTSEDGE_AGENT_TOKENS"] = json.dumps(TOKENS)
        who = {"agent_id": "grok-build", "agent_token": TOKENS["grok-build"]}

        def pair(sport, publishers, event, selection):
            card = json.dumps({"selections": [selection]}).encode()
            docs = [json.dumps({"sport": sport, "source": name, "events": [event]}).encode()
                    for name in publishers]
            return execute("Grade it " + sport, **dict(
                who, card_bytes=card, card_sha256=_sha(card),
                primary_bytes=docs[0], primary_sha256=_sha(docs[0]),
                second_bytes=docs[1], second_sha256=_sha(docs[1])))

        try:
            cancelled = {"sport": "CFB", "status": "cancelled", "event_id": "F1",
                         "home_score": None, "away_score": None, "home_periods": None, "away_periods": None}
            voided = pair("CFB", ("espn", "cfbd"), cancelled, {
                "sport": "CFB", "market": "moneyline", "side": "home", "price": -110,
                "period": "FG", "event_id": "F1"})
            self.assertEqual(voided["rows"][0]["result"], "VOID")
            self.assertEqual(voided["graded"], 1)
            self.assertEqual(voided["held"], 0)
            self.assertEqual(voided["official_counted"], 0)
            self.assertFalse(voided["persisted"])
            postponed = dict(cancelled, sport="NFL", status="postponed", event_id="N1")
            held = pair("NFL", ("espn", "nflverse"), postponed, {
                "sport": "NFL", "market": "moneyline", "side": "home", "price": -110,
                "period": "FG", "event_id": "N1"})
            self.assertEqual(held["rows"][0]["result"], "UNGRADED")
            self.assertEqual(held["graded"], 0)
            self.assertEqual(held["held"], 1)
            self.assertIn("POSTPONED", held["rows"][0]["reason"])
            tied = {"sport": "NFL", "status": "final", "event_id": "N2", "home_score": 20, "away_score": 20,
                    "home_periods": [7, 3, 7, 3], "away_periods": [3, 7, 3, 7]}
            push = pair("NFL", ("espn", "nflverse"), tied, {
                "sport": "NFL", "market": "moneyline", "side": "home", "price": -110,
                "period": "FG", "event_id": "N2"})
            self.assertEqual((push["rows"][0]["result"], push["rows"][0]["reason"]), ("P", "TIED"))
            self.assertEqual(push["official_counted"], 0)
            refused = pair("NFL", ("espn", "nflverse"), {
                "sport": "NFL", "status": "final", "event_id": "N3", "home_score": 24, "away_score": 17,
                "home_periods": [7, 7, 3, 7], "away_periods": [0, 7, 3, 7]}, {
                "sport": "NFL", "market": "parlay", "side": "home", "price": -110,
                "period": "FG", "event_id": "N3"})
            self.assertIn("UNSUPPORTED_MARKET", refused["hold_reasons"])
            self.assertEqual(refused["graded"], 0)
            mlb = pair("MLB", ("espn", "mlb_statsapi"), {
                "sport": "MLB", "status": "final", "event_id": "M1", "home_score": 4, "away_score": 2,
                "home_periods": None, "away_periods": None}, {
                "sport": "MLB", "market": "moneyline", "side": "home", "price": -110,
                "period": "FG", "event_id": "M1"})
            self.assertIn("UNSUPPORTED_SPORT", mlb["hold_reasons"])
            self.assertEqual(mlb["graded"], 0)
            self.assertEqual(mlb["official_counted"], 0)
            self.assertFalse(mlb["persisted"])
        finally:
            os.environ.pop("SPORTSEDGE_AGENT_TOKENS", None)

    def test_status_is_not_a_certification(self):
        got = execute("Show me system status")
        self.assertFalse(got["certified"])
        self.assertFalse(got["live_execution"])
        self.assertEqual(got["official_counted"], 0)
        self.assertIn("run it nfl", got["commands"])

    def test_run_it_nfl_without_pins_does_not_execute(self):
        got = execute("Run it NFL")
        self.assertIn("MISSING_PINS", got["hold_reasons"])
        self.assertIn("odds_bytes", got["missing"])
        self.assertNotIn("registry_dir", got["missing"])
        self.assertNotIn("now_utc", got["missing"])
        self.assertNotIn("max_age_seconds", got["missing"])
        self.assertFalse(got["persisted"])

    def test_run_it_nfl_uses_the_dispatcher(self):
        import sportsedge.runit.dispatch as D
        os.environ["SPORTSEDGE_RECEIPT_KEY"] = "test-only-receipt-key"
        os.environ["SPORTSEDGE_AGENT_TOKENS"] = json.dumps({"grok-build": "grok-build-test-token"})
        os.environ.pop("SPORTSEDGE_REPLAY", None)
        real_now = D._service_now
        D._service_now = lambda: datetime(2026, 12, 15, 18, 10, tzinfo=timezone.utc)
        from sportsedge.runit.test_dispatch import IsolatedHome
        home = IsolatedHome()
        caller = Path(tempfile.mkdtemp())
        try:
            os.environ.pop("SPORTSEDGE_ANCHOR_DIR", None)
            inputs = json.dumps({
                "base": {"ARI@SEA": {"away_pts": 20, "home_pts": 17, "source": "PINNED"}},
                "captured_utc": "2026-12-15T18:00:00Z",
            }).encode()
            odds = b"DK-PRIVATE-LINE-DO-NOT-STORE-+110"
            got = execute(
                "Run it NFL",
                model_sha256=_sha((ROOT / WIRED["NFL"]).read_bytes()),
                odds_snapshot_sha256=_sha(odds),
                inputs_sha256=_sha(inputs),
                seed=0,
                odds_bytes=odds,
                inputs_bytes=inputs,
                registry_dir=str(caller),
                agent_id="grok-build",
                agent_token="grok-build-test-token",
                code_sha256=_code_pin("NFL"),
                commit_sha=_head_commit(),
                now_utc=datetime(2026, 12, 1, tzinfo=timezone.utc),
                max_age_seconds=10 ** 9,
                replay_authorized=True,
            )
            registry = home.root / "registry"
            self.assertEqual(got["runner"], "runit_nfl.build_forecasts")
            self.assertEqual(got["projections"], {"ARI@SEA": [20.0, 17.0]})
            self.assertIsNone(got["card"])
            self.assertEqual(got["official_counted"], 0)
            self.assertNotIn("replay_authorized", got)
            self.assertNotIn("DK-PRIVATE-LINE", json.dumps(got))
            self.assertTrue(any(registry.iterdir()))
            self.assertEqual(list(caller.iterdir()), [])
            source = Path(execute.__code__.co_filename).read_text()
            self.assertNotIn("os.environ", source)
            self.assertNotIn("registry_dir", source)
            self.assertNotIn("service.json", source)
        finally:
            D._service_now = real_now
            home.close()
            shutil.rmtree(caller)
            os.environ.pop("SPORTSEDGE_RECEIPT_KEY", None)
            os.environ.pop("SPORTSEDGE_AGENT_TOKENS", None)
            os.environ.pop("SPORTSEDGE_REPLAY", None)
            os.environ.pop("SPORTSEDGE_ANCHOR_DIR", None)


if __name__ == "__main__":
    unittest.main()
