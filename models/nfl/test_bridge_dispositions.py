"""Synthetic bridge execute-path: model outputs and renderer holds stay distinct."""
import os
import sys
import unittest
from tempfile import TemporaryDirectory
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bridge_engine as E
from test_bridge_engine import GAMES, SCHED, _doc, _fake_engine_sims, _wh
import csv
import io
from datetime import datetime, timezone


class SyntheticUsage:
    meta = {str(i): {"name": name, "team": team} for i, (name, team) in enumerate(
        (("Opponent", "SEA"), ("Held QB Team", "PHI"), ("Elsewhere", "CHI")))}

    def project(self, pid, team):
        return {"rec": 5.0}, {}


HEADER = "player,team,game,market,line,book,over_price,under_price\n"
PROPS = HEADER + (
    "Opponent,SEA,SEA @ PHI,Receptions,4.5,DK,-110,-110\n"
    "Held QB Team,PHI,SEA @ PHI,Receptions,4.5,DK,-110,-110\n"
    "Elsewhere,CHI,CHI @ BUF,Receptions,4.5,DK,-110,-110\n"
    "Opponent,SEA,CHI @ BUF,Receptions,4.5,DK,-110,-110\n"
    "Opponent,SEA,SEA @ PHI,Receptions,4.5,DK,invalid,-110\n"
    "Missing,SEA,SEA @ PHI,Receptions,4.5,DK,-110,-110\n"
)


class StructuredDispositions(unittest.TestCase):
    def execute(self, wh, props, hold, **kw):
        u1 = E._load("u1_cli", "research/nfl_usage_props/cli.py")
        with mock.patch.object(E._load("d2_board", "research/nfl_drive_sim/d2_board.py"),
                               "engine_sims", _fake_engine_sims), \
             mock.patch.object(u1.U, "load_warehouse", return_value=[]), \
             mock.patch.object(u1, "engine_before", return_value=SyntheticUsage()):
            return E.execute(_doc(props_csv=props, hold_teams=hold, **kw), wh)

    def test_execute_keeps_probability_and_display_status_distinct(self):
        with TemporaryDirectory() as d:
            wh = _wh(d)
            baseline = self.execute(wh, PROPS, "")
            result = self.execute(wh, PROPS, "PHI")
        props = [p for p in result["probabilities"] if "player" in p]
        self.assertEqual(len(props), 5)
        self.assertEqual([p["source_row_index"] for p in props], [1, 2, 3, 5, 6])
        self.assertIn({"board": "props_csv", "source_row_index": 4, "reason": "PROP_TEAM_GAME_MISMATCH"}, result["excluded"])
        self.assertEqual(props[0]["game"], "SEA @ PHI")
        self.assertEqual(props[0]["status"], "PROJECTED")
        self.assertEqual([p["display_disposition"]["status"] for p in props],
                         ["WITHHELD_QB_CHANGE", "WITHHELD_QB_CHANGE", "EXPERIMENTAL_SINGLES_REVIEW_ONLY",
                          "SKIPPED", "SKIPPED"])
        self.assertEqual([p["display_disposition"].get("reason") for p in props[3:]],
                         ["PRICE_INVALID", "NO_PLAYER"])
        self.assertEqual([s["side"] for s in props[0]["display_disposition"]["sides"]], ["over", "under"])
        self.assertTrue(all(s["status"] == "WITHHELD_QB_CHANGE" for s in props[0]["display_disposition"]["sides"]))
        game_rows = [p for p in result["probabilities"] if "home" in p]
        self.assertTrue(all(p["display_disposition"]["status"] == "WITHHELD_QB_CHANGE"
                            for p in game_rows if p["home"] == "PHI"))
        self.assertTrue(all(p["display_disposition"]["status"] != "WITHHELD_QB_CHANGE"
                            for p in game_rows if p["home"] == "BUF"))
        self.assertTrue(all(p["display_disposition"]["official_eligible"] is False for p in result["probabilities"]))
        strip = lambda rows: [{k: v for k, v in p.items() if k != "display_disposition"} for p in rows]
        self.assertEqual(strip(result["probabilities"]), strip(baseline["probabilities"]))
        self.assertNotEqual(result["result_sha256"], baseline["result_sha256"])
        self.assertIn("QB change not modelled (PHI): 10 sides", result["card_markdown"])
        self.assertNotIn("Opponent Over", result["card_markdown"].split("### Withheld")[0])
        self.assertIn("Elsewhere Over", result["card_markdown"].split("### Withheld")[0])
        self.assertIsNone(result["card"])
        self.assertEqual(result["ranking"], [])

    def test_legacy_team_only_uses_existing_priced_d2_fixture_hold(self):
        props = "player,team,market,line,book,over_price,under_price\nOpponent,SEA,Receptions,4.5,DK,-110,-110\n"
        with TemporaryDirectory() as d:
            r = self.execute(_wh(d), props, "PHI")
        p = next(p for p in r["probabilities"] if "player" in p)
        self.assertIsNone(p["game"])
        self.assertEqual(p["display_disposition"]["status"], "WITHHELD_QB_CHANGE")
        self.assertEqual(p["status"], "PROJECTED")

    def test_mixed_board_holds_opponent_without_priced_fixture(self):
        props = "player,team,market,line,book,over_price,under_price\nOpponent,SEA,Receptions,4.5,DK,-110,-110\n"
        games = "\n".join([GAMES.splitlines()[0], GAMES.splitlines()[-1]]) + "\n"
        with TemporaryDirectory() as d:
            r = self.execute(_wh(d), props, "PHI", games_csv=games)
        self.assertEqual(list(r["projections"]), ["CHI@BUF"])
        p = next(p for p in r["probabilities"] if "player" in p)
        self.assertEqual(p["display_disposition"]["status"], "WITHHELD_QB_CHANGE")
        self.assertEqual(p["display_disposition"]["pinned_fixture"]["game_id"], "2026_15_SEA_PHI")
        self.assertNotIn("Opponent Over", r["card_markdown"])

    def test_started_prop_fixture_without_game_quote_is_not_displayed(self):
        props = "player,team,market,line,book,over_price,under_price\nOpponent,SEA,Receptions,4.5,DK,-110,-110\n"
        games = "\n".join([GAMES.splitlines()[0], GAMES.splitlines()[-1]]) + "\n"
        with TemporaryDirectory() as d:
            r = self.execute(_wh(d), props, "", games_csv=games, freeze_utc="2026-12-20T18:00:00Z")
        self.assertFalse(any("player" in p for p in r["probabilities"]))
        self.assertIn({"board": "props_csv", "source_row_index": 1, "reason": "PROP_FIXTURE_STARTED"}, r["excluded"])
        self.assertNotIn("Opponent Over", r["card_markdown"])

    def test_native_props_only_never_invokes_d2(self):
        props = "player,team,market,line,book,over_price,under_price\nOpponent,SEA,Receptions,4.5,DK,-110,-110\n"
        u1 = E._load("u1_cli", "research/nfl_usage_props/cli.py")
        d2 = E._load("d2_board", "research/nfl_drive_sim/d2_board.py")
        for games in (None, "", GAMES.splitlines()[0] + "\n"):
            with self.subTest(games=games), TemporaryDirectory() as td, \
                 mock.patch.object(d2, "engine_sims", side_effect=AssertionError("D2 must not run")), \
                 mock.patch.object(u1.U, "load_warehouse", return_value=[]), \
                 mock.patch.object(u1, "engine_before", return_value=SyntheticUsage()):
                doc = _doc(props_csv=props, hold_teams="PHI", games_csv=games)
                if games is None:
                    del doc["games_csv"]
                r = E.execute(doc, _wh(td))
                self.assertEqual(r["projections"], {})
                self.assertEqual(len(r["probabilities"]), 1)
                p = r["probabilities"][0]
                self.assertEqual(p["source_row_index"], 1)
                self.assertEqual(p["status"], "PROJECTED")
                self.assertEqual(p["display_disposition"]["status"], "WITHHELD_QB_CHANGE")
                self.assertIsNone(r["card"])
                self.assertEqual(r["ranking"], [])

    def test_pre_u1_gate_uses_pinned_fixture_and_keeps_original_row_indices(self):
        props = HEADER + (
            "Opponent,SEA,SEA @ PHI,Receptions,4.5,DK,-110,-110\n"
            "Elsewhere,CHI,CHI @ BUF,Receptions,4.5,DK,-110,-110\n"
            "Elsewhere,CHI,BUF @ CHI,Receptions,4.5,DK,-110,-110\n"
            "Elsewhere,CHI,CHI @ MIA,Receptions,4.5,DK,-110,-110\n"
            "Missing,NE,NE @ NYJ,Receptions,4.5,DK,-110,-110\n")
        u1 = E._load("u1_cli", "research/nfl_usage_props/cli.py")
        seen = []
        native_price = u1.price_rows
        def capture(e, rows, params):
            seen.extend(rows)
            return native_price(e, rows, params)
        with TemporaryDirectory() as td, mock.patch.object(u1, "price_rows", side_effect=capture):
            r = self.execute(_wh(td), props, "", games_csv=GAMES.splitlines()[0]+"\n",
                             freeze_utc="2026-12-20T18:00:00Z")
        self.assertEqual([row["team"] for row in seen], ["CHI"])
        self.assertEqual([row["source_row_index"] for row in r["probabilities"]], [2])
        self.assertEqual([(e["source_row_index"], e["reason"]) for e in r["excluded"]],
                         [(1, "PROP_FIXTURE_STARTED"), (3, "PROP_FIXTURE_MISMATCH"),
                          (4, "PROP_FIXTURE_MISMATCH"), (5, "PROP_FIXTURE_UNVERIFIED")])

    def test_props_only_all_started_or_wrong_week_refused_before_models(self):
        props = HEADER + "Opponent,SEA,SEA @ PHI,Receptions,4.5,DK,-110,-110\n"
        u1 = E._load("u1_cli", "research/nfl_usage_props/cli.py")
        d2 = E._load("d2_board", "research/nfl_drive_sim/d2_board.py")
        for kw in ({"freeze_utc":"2026-12-20T18:00:00Z"}, {"week":16}):
            with self.subTest(kw=kw), TemporaryDirectory() as td, \
                 mock.patch.object(d2, "engine_sims", side_effect=AssertionError("D2 must not run")), \
                 mock.patch.object(u1, "main", side_effect=AssertionError("U1 must not run")), \
                 self.assertRaises(E.EngineRefused) as cm:
                E.execute(_doc(props_csv=props, games_csv="", **kw), _wh(td))
            self.assertEqual(cm.exception.code, "NFL_NO_PREGAME_ROWS")

    def test_started_game_quotes_do_not_block_unrelated_pregame_props(self):
        props = HEADER + "Elsewhere,CHI,CHI @ BUF,Receptions,4.5,DK,-110,-110\n"
        games = "\n".join(GAMES.splitlines()[:4])+"\n"
        u1 = E._load("u1_cli", "research/nfl_usage_props/cli.py")
        d2 = E._load("d2_board", "research/nfl_drive_sim/d2_board.py")
        with TemporaryDirectory() as td, \
             mock.patch.object(d2, "engine_sims", side_effect=AssertionError("D2 must not run")), \
             mock.patch.object(u1.U, "load_warehouse", return_value=[]), \
             mock.patch.object(u1, "engine_before", return_value=SyntheticUsage()):
            r = E.execute(_doc(props_csv=props, games_csv=games, freeze_utc="2026-12-20T18:00:00Z"), _wh(td))
        self.assertEqual(len(r["excluded"]), 3)
        self.assertTrue(all(x == {"board":"games_csv", "reason":"GAME_STARTED"} for x in r["excluded"]))
        self.assertEqual([p["team"] for p in r["probabilities"]], ["CHI"])

    def test_u1_output_cannot_bind_reordered_row_to_original_ordinal(self):
        props = HEADER + ("Opponent,SEA,SEA @ PHI,Receptions,4.5,DK,-110,-110\n"
                          "Elsewhere,CHI,CHI @ BUF,Receptions,4.5,DK,-110,-110\n")
        u1 = E._load("u1_cli", "research/nfl_usage_props/cli.py")
        native_price = u1.price_rows
        with TemporaryDirectory() as td, mock.patch.object(u1, "price_rows",
                side_effect=lambda e, rows, params: list(reversed(native_price(e, rows, params)))), \
             self.assertRaises(E.EngineRefused) as cm:
            self.execute(_wh(td), props, "", games_csv="")
        self.assertEqual(cm.exception.code, "NFL_PROP_OUTPUT_IDENTITY_MISMATCH")

    def test_props_only_renderer_pinned_fixture_alias_orientation_and_ambiguity(self):
        R = E._load("render", "research/nfl_experimental_card/render.py")
        schedule = list(csv.DictReader(io.StringIO(SCHED)))
        schedule += [dict(game_id="provider-id", season="2026", week="15",
                          gameday="2026-12-20", gametime="16:25", home_team="LA", away_team="DAL")]
        freeze = datetime(2026, 12, 20, 17, tzinfo=timezone.utc)
        fixtures = R.pinned_prop_fixtures(schedule, 2026, 15, freeze)
        base = dict(player="Synthetic", team="LAR", status="PROJECTED", market="Receptions",
                    line="4.5", p_over="0.5", p_under="0.5", p_push="0",
                    price_over="-110", price_under="-110")
        dispositions = {}
        output = R.render([base, dict(base, game="DAL@LAR"), dict(base, game="LA@DAL"),
                           dict(base, game="CHI@LA"), dict(base, team="NE")],
                          {}, hold_teams=["DAL"], fixtures=fixtures, dispositions=dispositions)
        rows = dispositions["U1"]
        self.assertEqual([r["status"] for r in rows],
                         ["WITHHELD_QB_CHANGE", "WITHHELD_QB_CHANGE", "SKIPPED", "SKIPPED", "SKIPPED"])
        self.assertEqual([r.get("reason") for r in rows[2:]],
                         ["PROP_FIXTURE_MISMATCH", "PROP_FIXTURE_MISMATCH", "PROP_FIXTURE_UNVERIFIED"])
        self.assertEqual(rows[0]["pinned_fixture"]["game_id"], "provider-id")
        self.assertEqual(rows[0]["pinned_fixture"]["home"], "LA")
        self.assertEqual(rows[0]["pinned_fixture"]["kickoff_utc"], "2026-12-20T21:25:00Z")
        self.assertNotIn("Synthetic Over", output)
        # A duplicate, even if missing kickoff, cannot authenticate a fixture.
        duplicate = dict(schedule[-1], game_id="other-id", gametime="")
        for bad_schedule, week in [(schedule + [duplicate], 15), (schedule + [schedule[-1]], 15),
                                   (schedule, 16), (schedule + [dict(schedule[0], game_id="provider-id")], 15)]:
            with self.subTest(week=week, schedule=bad_schedule):
                R.render([base], {}, fixtures=R.pinned_prop_fixtures(bad_schedule, 2026, week, freeze),
                         dispositions=dispositions)
                self.assertEqual(dispositions["U1"][0]["reason"], "PROP_FIXTURE_UNVERIFIED")

    def test_all_unprojected_props_stay_in_structured_skips(self):
        props = HEADER + "Missing,SEA,SEA @ PHI,Receptions,4.5,DK,-110,-110\n"
        with TemporaryDirectory() as d:
            r = self.execute(_wh(d), props, "PHI")
        p = next(p for p in r["probabilities"] if "player" in p)
        self.assertEqual(p["status"], "NO_PLAYER")
        self.assertIsNone(p["p_over"])
        self.assertEqual(p["display_disposition"]["status"], "SKIPPED")
        self.assertEqual(p["display_disposition"]["reason"], "NO_PLAYER")


if __name__ == "__main__":
    unittest.main()
