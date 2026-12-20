"""Synthetic bridge execute-path: model outputs and renderer holds stay distinct."""
import os
import sys
import unittest
from tempfile import TemporaryDirectory
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bridge_engine as E
from test_bridge_engine import _doc, _fake_engine_sims, _wh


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
    def execute(self, wh, props, hold):
        u1 = E._load("u1_cli", "research/nfl_usage_props/cli.py")
        with mock.patch.object(E._load("d2_board", "research/nfl_drive_sim/d2_board.py"),
                               "engine_sims", _fake_engine_sims), \
             mock.patch.object(u1.U, "load_warehouse", return_value=[]), \
             mock.patch.object(u1, "engine_before", return_value=SyntheticUsage()):
            return E.execute(_doc(props_csv=props, hold_teams=hold), wh)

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
