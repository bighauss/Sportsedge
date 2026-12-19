"""ESPN CBB box score -> settle(): player props graded from the player's own row (#57 P0).

Synthetic fixtures in ESPN summary shape; not real game data."""
import unittest

from sportsedge.grading.espn_cbb_box import espn_cbb_players
from sportsedge.grading.settlement import SettlementInputError, settle

KEYS = ["minutes", "fieldGoalsMade-fieldGoalsAttempted",
        "threePointFieldGoalsMade-threePointFieldGoalsAttempted", "freeThrowsMade-freeThrowsAttempted",
        "offensiveRebounds", "defensiveRebounds", "rebounds", "assists", "steals", "blocks",
        "turnovers", "fouls", "points"]


def ath(pid, stats=None, dnp=False):
    a = {"athlete": {"id": pid}, "stats": stats or [], "didNotPlay": dnp}
    if dnp:
        a["reason"] = "COACH'S DECISION"
    return a


def summary(*athletes, team="2250"):
    return {"boxscore": {"players": [{"team": {"id": team},
                                      "statistics": [{"keys": KEYS, "athletes": list(athletes)}]}]}}


STAR = ["32", "8-15", "3-7", "4-4", "2", "6", "8", "5", "1", "0", "2", "3", "23"]
EVENT = {"sport": "CBB", "event_id": "401", "status": "final", "home_score": 80, "away_score": 75}


def sel(market, line, side="over", pid="1"):
    return {"sport": "CBB", "event_id": "401", "market": market, "player_id": pid,
            "side": side, "line": line, "price": -115}


class EspnCbbBox(unittest.TestCase):
    def test_stats_parsed_and_graded(self):
        p = espn_cbb_players(summary(ath("1", STAR)))
        self.assertEqual(p["1"], {"team": "2250", "participated": True, "points": 23,
                                  "rebounds": 8, "assists": 5, "threes": 3})
        self.assertEqual(settle(sel("pts", 22.5), EVENT, p).result, "W")
        self.assertEqual(settle(sel("tpm", 3.5), EVENT, p).result, "L")
        self.assertEqual(settle(sel("pra", 36), EVENT, p).result, "P")   # 23+8+5 integer push
        self.assertEqual(settle(sel("reb", 8.5, "under"), EVENT, p).result, "W")

    def test_explicit_dnp_is_void_not_loss(self):
        p = espn_cbb_players(summary(ath("1", dnp=True)))
        g = settle(sel("pts", 10.5), EVENT, p)
        self.assertEqual((g.result, g.reason, g.profit_units), ("VOID", "PLAYER_DID_NOT_PARTICIPATE", 0.0))

    def test_listed_without_stats_is_ungraded(self):
        p = espn_cbb_players(summary(ath("1", ["--"] * len(KEYS))))
        self.assertIsNone(p["1"]["participated"])
        self.assertEqual(settle(sel("pts", 0.5), EVENT, p).result, "UNGRADED")

    def test_absent_player_is_ungraded(self):
        p = espn_cbb_players(summary(ath("1", STAR)))
        self.assertEqual(settle(sel("pts", 0.5, pid="9"), EVENT, p).reason, "PLAYER_NOT_IN_BOX_SCORE")

    def test_zero_points_is_real_zero(self):
        z = ["4", "0-1", "0-0", "0-0", "0", "0", "0", "0", "0", "0", "0", "1", "0"]
        p = espn_cbb_players(summary(ath("1", z)))
        self.assertEqual(settle(sel("pts", 0.5), EVENT, p).result, "L")

    def test_adversarial_inputs_raise(self):
        for bad in (summary(ath("1", STAR), ath("1", STAR)),          # duplicate athlete
                    summary(ath("1", STAR[:-1])),                     # stats/keys misaligned
                    summary(ath("1", STAR[:2] + ["5-3"] + STAR[3:])),  # made > attempted
                    summary(ath("1", STAR[:-1] + ["2x"])),            # non-numeric
                    summary(ath("", STAR)),                           # no athlete id
                    {"boxscore": {}}, None):
            with self.assertRaises(SettlementInputError):
                espn_cbb_players(bad)


if __name__ == "__main__":
    unittest.main()
