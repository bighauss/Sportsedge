"""Regression tests for the independent NOT PASS on PR #881 (ffae6812), #687 comment 8222229467.

SYNTHETIC fixtures plus the saved Dec 30 captures when present. PAPER / 0u.
Each hostile case must fail closed; each control must still bind.
"""
import copy
import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))

import cbb_name_crosswalk as CW  # noqa: E402
import cbb_run_it as R  # noqa: E402
import cbbd_paper_synthetic as S  # noqa: E402
import test_cbb_run_it as T  # noqa: E402
from test_cbb_screenshot_bindings import game  # noqa: E402

TIP = "2026-12-30T17:00:00Z"
SAVED_CAP = Path("/workspace/sportsedge/sportsedge/captures_20261230_cbb_card")
SAVED_RUN_V2 = Path("/workspace/sportsedge/runit_cbb_20261230_card_v2")


def slate(*games):
    return [{"game_id": gid, "season": "2027", "tipoff_utc": tip, "home_team_id": "h", "away_team_id": "a",
             "neutral": "0", "_home": h, "_away": a} for gid, h, a, tip in games]


MICH = slate(("1", "Michigan", "Toledo", TIP))
DATED = {"tip_utc": TIP, "dk_event_id": "e1"}


class MissingTipOrId(unittest.TestCase):
    def test_crosswalk_row_missing_tip_and_id_is_refused(self):
        for row in ({}, None):
            with self.subTest(row=row):
                if row is None:
                    continue
                g, why = R._match(MICH, "Michigan Wolverines", "Toledo Rockets", row)
                self.assertIsNone(g)
                self.assertTrue(why.startswith("MISSING_TIP_OR_ID"), why)

    def test_crosswalk_row_missing_tip_or_missing_id_is_refused(self):
        for row in ({"tip_utc": TIP}, {"dk_event_id": "e1"}):
            with self.subTest(row=row):
                g, why = R._match(MICH, "Michigan Wolverines", "Toledo Rockets", row)
                self.assertIsNone(g)
                self.assertTrue(why.startswith("MISSING_TIP_OR_ID"), why)

    def test_control_crosswalk_row_with_tip_and_id_binds(self):
        g, why = R._match(MICH, "Michigan Wolverines", "Toledo Rockets", dict(DATED))
        self.assertEqual((g["game_id"], why), ("1", None))

    def test_refused_row_is_reported_unmatched_not_priced(self):
        board = [{"sport": "CBB", "home": "Michigan Wolverines", "away": "Toledo Rockets", "period": "FG",
                  "market": "SPREAD", "line": "-3.5", "price_a": "-110", "price_b": "-110"}]
        q, un = R.board_quotes(board, MICH, "2026-12-30T14:00:00Z")
        self.assertEqual(q, [])
        self.assertTrue(un[0][2].startswith("MISSING_TIP_OR_ID"), un)


class ConflictingAliases(unittest.TestCase):
    def test_conflicting_tip_aliases_are_refused(self):
        row = dict(DATED, start_utc="2026-12-30T21:00:00Z")
        g, why = R._match(MICH, "Michigan Wolverines", "Toledo Rockets", row)
        self.assertIsNone(g)
        self.assertTrue(why.startswith("TIP_ALIAS_CONFLICT"), why)
        with self.assertRaises(R.BoardAliasConflict):
            R.board_tip(row)

    def test_conflicting_event_id_aliases_are_refused(self):
        row = dict(DATED, event_id="e2")
        g, why = R._match(MICH, "Michigan Wolverines", "Toledo Rockets", row)
        self.assertIsNone(g)
        self.assertTrue(why.startswith("EVENT_ID_ALIAS_CONFLICT"), why)

    def test_conflicting_event_ids_never_get_a_screenshot_key_and_do_not_crash(self):
        board = [dict(b, dk_event_id="A", event_id="B") for b in game()]
        out, audit = R.bind_screenshot_events(board)
        self.assertEqual(out, board)
        self.assertEqual(audit, [])
        with tempfile.TemporaryDirectory() as d:
            _, _, extra = T.run(d, board_rows=board)
        self.assertFalse(any(str(R.board_event_id(b) or "").startswith("SCREENSHOT-") for b in board))
        self.assertTrue(all(not a["status"] == "BOUND" for a in extra["screenshot_bindings"]))

    def test_agreeing_aliases_still_bind(self):
        row = dict(DATED, start_utc="2026-12-30T11:00:00-06:00", event_id="e1")
        g, why = R._match(MICH, "Michigan Wolverines", "Toledo Rockets", row)
        self.assertEqual((g["game_id"], why), ("1", None))

    def test_conflicting_aliases_do_not_bind_screenshot_identity(self):
        board = [dict(b, start_utc="2026-11-21T20:00:00Z") for b in game()]
        out, _ = R.bind_screenshot_events(board)
        self.assertTrue(all(R.board_event_id(b) is None for b in out))


class PairingRequiresCbbdId(unittest.TestCase):
    BG = [{"home_team": "Michigan Wolverines", "away_team": "Toledo Rockets", "commence_time": TIP}]

    def test_absent_or_blank_cbbd_id_is_not_verified(self):
        for gid in ({}, {"id": None}, {"id": ""}, {"id": "  "}):
            with self.subTest(gid=gid):
                cbbd = [dict({"homeTeam": "Michigan", "awayTeam": "Toledo", "startDate": TIP}, **gid)]
                res = CW.verify_game_pairing(self.BG, cbbd)
                self.assertEqual(res["verified"], [])
                self.assertEqual([f["reason"] for f in res["failed"]], ["CBBD_GAME_ID_MISSING"])

    def test_control_present_cbbd_id_is_verified(self):
        res = CW.verify_game_pairing(self.BG, [{"id": 55, "homeTeam": "Michigan", "awayTeam": "Toledo",
                                               "startDate": TIP}])
        self.assertEqual([v["cbbd_game_id"] for v in res["verified"]], ["55"])

    def test_missing_board_tip_is_failed_not_raised(self):
        res = CW.verify_game_pairing([{"home_team": "Michigan Wolverines", "away_team": "Toledo Rockets"}],
                                     [{"id": 55, "homeTeam": "Michigan", "awayTeam": "Toledo", "startDate": TIP}])
        self.assertEqual(res["verified"], [])
        self.assertEqual(len(res["failed"]), 1)


class UnattestedMapping(unittest.TestCase):
    def test_florida_gators_is_excluded_until_game_attested(self):
        rows = {r["oddsapi_name"]: r for r in CW.load_crosswalk_rows()}
        self.assertEqual(rows["Florida Gators"]["verified_game_count"], "0")
        self.assertEqual(CW.unattested_board_names(), frozenset({"Florida Gators"}))
        self.assertIsNone(CW.lookup_board_name("Florida Gators"))
        fl = slate(("9", "Florida", "Texas", "2027-01-02T23:00:00Z"))
        g, _ = R._match(fl, "Florida Gators", "Texas Longhorns",
                        {"tip_utc": "2027-01-02T23:00:00Z", "dk_event_id": "e9"})
        self.assertIsNone(g)

    def test_every_bindable_mapping_has_game_attestation(self):
        counts = {r["oddsapi_name"]: int(r["verified_game_count"]) for r in CW.load_crosswalk_rows()}
        self.assertTrue(all(counts[k] >= 1 for k in CW.load_crosswalk()))


class UnknownFallbackNames(unittest.TestCase):
    def test_unknown_names_refused_on_match_quotes_and_pairing_name(self):
        for bad in ("Michgan Wolverines", "Michigan Wolverines JV", "Toledo Rockets II", "Loyola Ramblers"):
            for row in ({}, {"tip_utc": TIP}, dict(DATED)):
                with self.subTest(bad=bad, row=row):
                    self.assertIsNone(R._match(MICH, bad, "Toledo Rockets", row)[0])
                    self.assertIsNone(R._match(MICH, "Toledo Rockets", bad, row)[0])
            self.assertIsNone(R._pairing_name(bad, MICH, True))

    def test_school_only_exact_and_listed_alias_still_resolve(self):
        self.assertEqual(R._pairing_name("Michigan", MICH, False), "Michigan")
        sp = slate(("3", "St. Peter's", "Toledo", TIP))
        self.assertEqual(R._pairing_name("Saint Peters", sp, False), "St. Peter's")
        self.assertIsNone(R._pairing_name("Saint Peters College", sp, False))


class TypedAdmission(unittest.TestCase):
    def test_non_text_team_or_source_is_refused(self):
        self.assertIsNone(R._match(MICH, None, "Toledo Rockets", dict(DATED))[0])
        g, why = R._match(MICH, "Michigan Wolverines", "Toledo Rockets", dict(DATED, source=["x"]))
        self.assertIsNone(g)
        self.assertTrue(why.startswith("SOURCE_NOT_TEXT"), why)


class PairingGateAndCanonicalScope(unittest.TestCase):
    def synth_slate(self):
        return R.slate(T.provider()[0], T.NOW.date(), T.NOW, S.SEASON)

    def test_gate_refuses_bound_row_whose_pairing_is_not_verified(self):
        s = self.synth_slate()
        row = {"sport": "CBB", "home": "Synthetic 1", "away": "Synthetic 2", "market": "SPREAD",
               "tip_utc": S.TIP, "dk_event_id": "E1"}
        ok, audit = R.gate_game_pairing([row], s, T.provider()[0])
        self.assertNotIn("_bind_refused", ok[0])
        self.assertEqual(audit[0]["status"], "PAIRING_VERIFIED")
        # CBBD games carry no id: pairing cannot attest, so the bound row is refused.
        noid = [{k: v for k, v in g.items() if k != "id"} for g in T.provider()[0]]
        bad, audit = R.gate_game_pairing([row], s, noid)
        self.assertTrue(bad[0]["_bind_refused"].startswith("GAME_PAIRING_REFUSED"), bad[0])
        self.assertIsNone(R._match(s, row["home"], row["away"], bad[0])[0])

    def test_gate_refuses_when_paired_game_id_differs_from_matched_game(self):
        s = self.synth_slate()
        row = {"sport": "CBB", "home": "Synthetic 1", "away": "Synthetic 2", "market": "SPREAD",
               "tip_utc": S.TIP, "dk_event_id": "E1"}
        shifted = [dict(g, id=int(g["id"]) + 50000) for g in T.provider()[0]]
        bad, audit = R.gate_game_pairing([row], s, shifted)
        self.assertIn("PAIRING_GAME_ID_MISMATCH", bad[0]["_bind_refused"])

    def test_canonical_scope_refuses_excluded_cbbd_school_after_bind(self):
        s = slate(("4", "Illinois", "Toledo", TIP))
        row = {"sport": "CBB", "home": "Illinois", "away": "Toledo", "market": "SPREAD",
               "tip_utc": TIP, "dk_event_id": "E1"}
        out, refused = R.canonical_scope_refusals([row], s)
        self.assertEqual(out[0]["_bind_refused"], R.OS.EXCLUSION_REASON)
        self.assertEqual(len(refused), 1)
        ok = {"sport": "CBB", "home": "Michigan", "away": "Toledo", "market": "SPREAD", **DATED}
        self.assertNotIn("_bind_refused", R.canonical_scope_refusals([ok], MICH)[0][0])

    def test_native_runner_calls_pairing_gate(self):
        with tempfile.TemporaryDirectory() as d:
            _, _, extra = T.run(d)
        self.assertIn("game_pairing_gate", extra)
        self.assertIn("canonical_scope_refused", extra)


@unittest.skipUnless((SAVED_CAP / "board_dk_engine.csv").exists() and (SAVED_RUN_V2 / "fixture" / "games.json").exists(),
                     "Saved Dec 30 fixture captures not present on disk")
class Dec30ReplayUnchanged(unittest.TestCase):
    def test_replay_acceptance_holds_with_pairing_gate(self):
        fix = SAVED_RUN_V2 / "fixture"
        games = json.loads((fix / "games.json").read_text(encoding="utf-8"))
        board = list(csv.DictReader((SAVED_CAP / "board_dk_engine.csv").open(encoding="utf-8")))
        now = R.parse_z("2026-12-30T14:00:00Z")
        with tempfile.TemporaryDirectory() as td:
            card, _, extra = R.build(
                work=Path(td) / "work", season=2027, now_utc=now, games=games,
                boxes=json.loads((fix / "boxes.json").read_text(encoding="utf-8")),
                observed_utc=R.utcz(now - R.timedelta(minutes=30)),
                ratings_body=(fix / "ratings.json").read_bytes(),
                ratings_receipt=json.loads((fix / "receipt.json").read_text(encoding="utf-8")),
                espn=json.loads((fix / "espn.json").read_text(encoding="utf-8")),
                espn_sha=R.sha((fix / "espn.json").read_bytes()),
                espn_captured=R.utcz(now - R.timedelta(minutes=30)),
                board_rows=board, board_captured_utc="2026-12-30T03:10:26Z",
                ledger_path=Path(td) / "ledger.jsonl", totals_order_verified=False,
                config={"blend_weight_model": 0.25})
        self.assertEqual(len(board), 126)
        self.assertEqual(card["projected_rows"], 43)
        self.assertEqual(card["priced_market_rows"], 94)
        gate = extra["game_pairing_gate"]
        self.assertEqual(len(gate), 126)
        self.assertEqual({a["status"] for a in gate}, {"PAIRING_VERIFIED"})


if __name__ == "__main__":
    unittest.main()
