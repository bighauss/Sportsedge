#!/usr/bin/env python3
"""Tests for Defect 1: versioned CBB TheOddsAPI -> CBBD name crosswalk and matcher integration."""
from __future__ import annotations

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

SAVED_CAP = Path("/workspace/sportsedge/sportsedge/captures_20261230_cbb_card")
SAVED_RUN_V2 = Path("/workspace/sportsedge/runit_cbb_20261230_card_v2")


def _slate_row(game_id: str, home: str, away: str, tip_utc: str = "2026-12-30T19:00:00Z") -> dict:
    return {
        "game_id": game_id,
        "season": "2027",
        "tipoff_utc": tip_utc,
        "home_team_id": f"H_{game_id}",
        "away_team_id": f"A_{game_id}",
        "neutral": False,
        "_home": home,
        "_away": away,
    }


class CrosswalkTableInvariants(unittest.TestCase):
    def test_versioned_csv_counts_and_integrity(self):
        rows = CW.load_crosswalk_rows()
        self.assertEqual(len(rows), 169)
        self.assertEqual(sum(1 for r in rows if r["method"] == "mascot_strip"), 135)
        self.assertEqual(sum(1 for r in rows if r["method"] == "exception"), 34)
        # 91 verified games * 2 teams = 182 (Florida Gators is 0 because its only game is Jan 2)
        self.assertEqual(sum(int(r["verified_game_count"]) for r in rows), 182)
        cw = CW.load_crosswalk()
        # Florida Gators has verified_game_count 0 (no game attestation): excluded from binding.
        self.assertEqual(CW.unattested_board_names(), frozenset({"Florida Gators"}))
        self.assertEqual(len(cw), 168)
        self.assertNotIn("Florida Gators", cw)
        self.assertEqual(len(set(cw.values())), 168)  # zero target collisions

    def test_loader_rejects_duplicate_keys_and_target_collisions(self):
        with tempfile.TemporaryDirectory() as td:
            p_dup = Path(td) / "dup.csv"
            p_dup.write_text(
                "oddsapi_name,cbbd_name,method,verified_game_count\n"
                "Duke Blue Devils,Duke,mascot_strip,1\n"
                "Duke Blue Devils,Duke,mascot_strip,1\n",
                encoding="utf-8",
            )
            with self.assertRaises(CW.CrosswalkError):
                CW.load_crosswalk_rows(p_dup)

            p_col = Path(td) / "col.csv"
            p_col.write_text(
                "oddsapi_name,cbbd_name,method,verified_game_count\n"
                "San Diego Toreros,San Diego,mascot_strip,1\n"
                "San Diego St Aztecs,San Diego,mascot_strip,1\n",
                encoding="utf-8",
            )
            with self.assertRaises(CW.CrosswalkError):
                CW.load_crosswalk_rows(p_col)


class NaiveStripTrapsPinned(unittest.TestCase):
    """Pin all 9 naive-strip traps: pure mascot-strip binds to a real but WRONG school."""

    TRAP_UNIVERSE = frozenset({
        "Arizona", "Arizona State",
        "Colorado", "Colorado State",
        "Illinois", "Illinois State",
        "Indiana", "Indiana State",
        "Kansas", "Kansas State",
        "Michigan", "Michigan State",
        "Northwestern", "Northwestern State",
        "San Diego", "San Diego State",
        "South Dakota", "South Dakota State",
        "UCLA",
    })

    def test_all_nine_traps_fail_naive_strip_and_pass_with_exceptions(self):
        self.assertEqual(len(CW.NAIVE_STRIP_TRAPS), 9)
        for board_name, (wrong_school, correct_school) in CW.NAIVE_STRIP_TRAPS.items():
            with self.subTest(board_name=board_name):
                # Naive mascot-strip without exception list binds to the WRONG school
                self.assertEqual(CW.mascot_strip(board_name, self.TRAP_UNIVERSE), wrong_school)
                # Exception-first resolution binds to the CORRECT school
                resolved, method = CW.resolve_board_name(board_name, self.TRAP_UNIVERSE)
                self.assertEqual(resolved, correct_school)
                self.assertEqual(method, "exception")
                # Runtime exact crosswalk lookup binds to the CORRECT school
                self.assertEqual(CW.lookup_board_name(board_name), correct_school)

    def test_audit_naive_strip_traps_detects_all_nine(self):
        audited = CW.audit_naive_strip_traps(CW.NAIVE_STRIP_TRAPS.keys(), self.TRAP_UNIVERSE)
        self.assertEqual(audited, CW.NAIVE_STRIP_TRAPS)

    def test_matcher_never_binds_trap_to_wrong_school(self):
        tip = "2026-12-30T03:15:00Z"
        for idx, (board_name, (wrong_school, correct_school)) in enumerate(CW.NAIVE_STRIP_TRAPS.items()):
            with self.subTest(board_name=board_name):
                wrong_only = [_slate_row(f"W{idx}", "UCLA", wrong_school, tip)]
                both = [
                    _slate_row(f"W{idx}", "UCLA", wrong_school, tip),
                    _slate_row(f"C{idx}", "UCLA", correct_school, tip),
                ]
                row = {"tip_utc": tip, "dk_event_id": f"ev{idx}"}
                # When only the wrong school is on the slate, matcher MUST fail closed
                g_wrong, why_wrong = R._match(wrong_only, "UCLA Bruins", board_name, row)
                self.assertIsNone(g_wrong)
                self.assertEqual(why_wrong, "no unique CBBD game for names")
                # When both are on the slate, matcher binds ONLY to the correct school
                g_ok, why_ok = R._match(both, "UCLA Bruins", board_name, row)
                self.assertIsNone(why_ok)
                self.assertIsNotNone(g_ok)
                self.assertEqual(g_ok["game_id"], f"C{idx}")


class AmbiguityAndFailClosed(unittest.TestCase):
    def test_high_risk_ambiguous_families(self):
        # Loyola x3
        self.assertEqual(CW.lookup_board_name("Loyola (Chi) Ramblers"), "Loyola Chicago")
        self.assertEqual(CW.lookup_board_name("Loyola (MD) Greyhounds"), "Loyola Maryland")
        self.assertEqual(CW.lookup_board_name("Loyola Marymount Lions"), "Loyola Marymount")
        # Purdue vs Purdue Fort Wayne
        self.assertEqual(CW.lookup_board_name("Purdue Boilermakers"), "Purdue")
        self.assertEqual(CW.lookup_board_name("Fort Wayne Mastodons"), "Purdue Fort Wayne")
        # Southern family
        self.assertEqual(CW.lookup_board_name("Southern Illinois Salukis"), "Southern Illinois")
        # Saint / St. cluster
        self.assertEqual(CW.lookup_board_name("Saint Joseph's Hawks"), "Saint Joseph's")
        self.assertEqual(CW.lookup_board_name("Saint Louis Billikens"), "Saint Louis")
        self.assertEqual(CW.lookup_board_name("Saint Mary's Gaels"), "Saint Mary's")
        self.assertEqual(CW.lookup_board_name("St. Bonaventure Bonnies"), "St. Bonaventure")
        self.assertEqual(CW.lookup_board_name("St. John's Red Storm"), "St. John's")
        self.assertEqual(CW.lookup_board_name("Mt. St. Mary's Mountaineers"), "Mount St. Mary's")
        # Renames / rebrands
        self.assertEqual(CW.lookup_board_name("IUPUI Jaguars"), "IU Indianapolis")
        self.assertEqual(CW.lookup_board_name("GW Revolutionaries"), "George Washington")
        self.assertEqual(CW.lookup_board_name("Arkansas-Little Rock Trojans"), "Little Rock")
        self.assertEqual(CW.lookup_board_name("Tenn-Martin Skyhawks"), "UT Martin")
        self.assertEqual(CW.lookup_board_name("SIU-Edwardsville Cougars"), "SIU Edwardsville")
        self.assertEqual(CW.lookup_board_name("Boston Univ. Terriers"), "Boston University")

    def test_unknown_and_fuzzy_names_fail_closed(self):
        for bad in (
            "Thomas (GA) Night Hawks",
            "Culver-Stockton Wildcats",
            "Michgan Wolverines",
            "Loyola Ramblers",
            "San Diego State Aztecs",  # not in crosswalk; must fail closed, not guess
            "",
            None,
        ):
            self.assertIsNone(CW.lookup_board_name(bad))

        slate = [_slate_row("1", "Michigan", "Toledo", "2026-12-30T17:00:00Z")]
        g, why = R._match(slate, "Michgan Wolverines", "Toledo Rockets",
                          {"tip_utc": "2026-12-30T17:00:00Z", "dk_event_id": "e1"})
        self.assertIsNone(g)
        self.assertEqual(why, "no unique CBBD game for names")

    def test_token_prefix_collision_pairs(self):
        universe = [
            "Kansas", "Kansas City", "Kansas State",
            "Texas", "Texas A&M", "Texas A&M-Corpus Christi",
            "Duke",
        ]
        pairs = CW.token_prefix_collision_pairs(universe)
        self.assertEqual(pairs, [
            ("Kansas", "Kansas City"),
            ("Kansas", "Kansas State"),
            ("Texas", "Texas A&M"),
            ("Texas", "Texas A&M-Corpus Christi"),
        ])

    def test_verify_game_pairing_enforces_orientation_and_tip_window(self):
        cbbd_games = [
            {"id": 1001, "homeTeam": "UCLA", "awayTeam": "San Diego State", "startDate": "2026-12-30T03:00:00.000Z"},
            {"id": 1002, "homeTeam": "Michigan", "awayTeam": "Toledo", "startDate": "2026-12-30T17:00:00.000Z"},
        ]
        # Exact match within 15 min (delta = 900s)
        res_ok = CW.verify_game_pairing(
            [{"home_team": "UCLA Bruins", "away_team": "San Diego St Aztecs", "commence_time": "2026-12-30T03:15:00Z"}],
            cbbd_games,
        )
        self.assertEqual(len(res_ok["verified"]), 1)
        self.assertEqual(res_ok["max_tip_delta_s"], 900.0)
        self.assertEqual(len(res_ok["flipped"]), 0)
        self.assertEqual(len(res_ok["failed"]), 0)

        # Orientation flip rejected
        res_flip = CW.verify_game_pairing(
            [{"home_team": "San Diego St Aztecs", "away_team": "UCLA Bruins", "commence_time": "2026-12-30T03:00:00Z"}],
            cbbd_games,
        )
        self.assertEqual(len(res_flip["verified"]), 0)
        self.assertEqual(len(res_flip["flipped"]), 1)

        # Tip > 15 min rejected (901s)
        res_late = CW.verify_game_pairing(
            [{"home_team": "UCLA Bruins", "away_team": "San Diego St Aztecs", "commence_time": "2026-12-30T03:15:01Z"}],
            cbbd_games,
        )
        self.assertEqual(len(res_late["verified"]), 0)
        self.assertEqual(len(res_late["failed"]), 1)


@unittest.skipUnless(
    (SAVED_CAP / "board_dk_engine.csv").exists() and (SAVED_RUN_V2 / "fixture" / "games.json").exists(),
    "Saved Dec 30 fixture captures not present on disk",
)
class Dec30SavedFixtureReplay(unittest.TestCase):
    def test_cbbd_universe_traps_and_collision_audit(self):
        ratings = json.loads((SAVED_CAP / "cbbd" / "ratings_body.json").read_text(encoding="utf-8"))
        cbbd_names = {r["team"] for r in ratings}
        self.assertEqual(len(cbbd_names), 365)

        cw = CW.load_crosswalk()
        for board_name, target in cw.items():
            self.assertIn(target, cbbd_names, f"{board_name} -> {target} missing from CBBD 365")

        self.assertEqual(len(CW.token_prefix_collision_pairs(cbbd_names)), 60)
        self.assertEqual(CW.audit_naive_strip_traps(cw.keys(), cbbd_names), CW.NAIVE_STRIP_TRAPS)

    def test_board_raw_game_level_pairing_100pct_in_window(self):
        board_raw = json.loads((SAVED_CAP / "board_raw.json").read_text(encoding="utf-8"))
        cbbd_games = json.loads((SAVED_CAP / "cbbd" / "games.json").read_text(encoding="utf-8"))
        res = CW.verify_game_pairing(board_raw, cbbd_games)
        self.assertEqual(len(res["verified"]), 65)
        self.assertEqual(len(res["flipped"]), 0)
        # Florida Gators is unattested and excluded, so its Jan 2 game is refused as UNMAPPED_TEAM
        # instead of being reported OUTSIDE_CBBD_CAPTURE_WINDOW.
        self.assertEqual(len(res["failed"]), 1)
        self.assertEqual(res["failed"][0]["reason"], "UNMAPPED_TEAM")
        self.assertEqual(res["failed"][0]["away"], "Florida Gators")
        self.assertEqual(len(res["outside_window"]), 0)
        self.assertEqual(res["failed"][0]["home"], "Texas Longhorns")
        self.assertLessEqual(res["max_tip_delta_s"], 900.0)

    def test_dec30_board_dk_engine_binds_every_projected_game_spread_and_total(self):
        fix = SAVED_RUN_V2 / "fixture"
        games = json.loads((fix / "games.json").read_text(encoding="utf-8"))
        boxes = json.loads((fix / "boxes.json").read_text(encoding="utf-8"))
        ratings_body = (fix / "ratings.json").read_bytes()
        espn = json.loads((fix / "espn.json").read_text(encoding="utf-8"))
        rec = json.loads((fix / "receipt.json").read_text(encoding="utf-8"))
        board_rows = list(csv.DictReader((SAVED_CAP / "board_dk_engine.csv").open(encoding="utf-8")))

        # 1. Every single board row (126/126) matches its unique CBBD game via _match
        now_utc = R.parse_z("2026-12-30T14:00:00Z")
        slate_rows = R.slate(games, now_utc.astimezone(R.CT).date(), now_utc, 2027, [])
        self.assertEqual(len(slate_rows), 51)
        bound_games_by_market = {"SPREAD": set(), "TOTAL": set(), "ML": set()}
        for b in board_rows:
            g, why = R._match(slate_rows, b["home"], b["away"], b)
            self.assertIsNone(why, f"Row failed _match: {b['away']} @ {b['home']} {b['market']}: {why}")
            self.assertIsNotNone(g)
            bound_games_by_market[b["market"]].add(g["game_id"])

        self.assertEqual(len(bound_games_by_market["SPREAD"]), 43)
        self.assertEqual(len(bound_games_by_market["TOTAL"]), 43)
        self.assertEqual(len(bound_games_by_market["ML"]), 40)

        # 2. Full engine build() replay (offline fixture mode): 0 name-matching failures,
        #    every non-excluded projected game has BOTH spread and total priced.
        with tempfile.TemporaryDirectory() as td:
            card, _names, extra = R.build(
                work=Path(td) / "work",
                season=2027,
                now_utc=now_utc,
                games=games,
                boxes=boxes,
                observed_utc=R.utcz(now_utc - R.timedelta(minutes=30)),
                ratings_body=ratings_body,
                ratings_receipt=rec,
                espn=espn,
                espn_sha=R.sha((fix / "espn.json").read_bytes()),
                espn_captured=R.utcz(now_utc - R.timedelta(minutes=30)),
                board_rows=board_rows,
                board_captured_utc="2026-12-30T03:10:26Z",
                ledger_path=Path(td) / "ledger.jsonl",
                totals_order_verified=False,
                config={"blend_weight_model": 0.25},
            )

        self.assertEqual(card["projected_rows"], 43)
        self.assertEqual(card["priced_market_rows"], 94)
        # Zero unmatched rows due to team-name binding; all 32 are owner-scope refusals
        for _g, _mk, why in extra["quotes_unmatched"]:
            self.assertTrue(
                why.startswith("OWNER_ML_BAND:") or why.startswith("OWNER_EXCLUSION:"),
                f"Unexpected non-owner unmatched reason: {why}",
            )
        self.assertEqual(len(extra["quotes_unmatched"]), 32)

        # Every projected game either has spread+total bound or was excluded by OWNER_EXCLUSION
        proj_rows = [r for r in card["rows"] if r.get("status") == "PROJECTED"]
        self.assertEqual(len(proj_rows), 43)
        priced_sp_tot = [
            r for r in proj_rows
            if {"spread", "total"} <= {m["market"] for m in (r.get("markets") or []) if m.get("quote") is not None}
        ]
        # 43 projected - 4 Illinois college games (OWNER_EXCLUSION) = 39 priced games
        self.assertEqual(len(priced_sp_tot), 39)


if __name__ == "__main__":
    unittest.main()
