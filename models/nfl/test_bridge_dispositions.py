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
        self.assertEqual(len(props), 6)
        self.assertEqual(props[0]["game"], "SEA @ PHI")
        self.assertEqual(props[0]["status"], "PROJECTED")
        self.assertEqual([p["display_disposition"]["status"] for p in props],
                         ["WITHHELD_QB_CHANGE", "WITHHELD_QB_CHANGE", "EXPERIMENTAL_SINGLES_REVIEW_ONLY",
                          "SKIPPED", "SKIPPED", "SKIPPED"])
        self.assertEqual([p["display_disposition"].get("reason") for p in props[3:]],
                         ["PROP_TEAM_GAME_MISMATCH", "PRICE_INVALID", "NO_PLAYER"])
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
        p = next(p for p in r["probabilities"] if "player" in p)
        self.assertEqual(p["display_disposition"]["reason"], "PROP_FIXTURE_STARTED")
        self.assertNotIn("Opponent Over", r["card_markdown"])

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
