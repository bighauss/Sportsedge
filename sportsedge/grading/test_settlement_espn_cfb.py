"""ESPN CFB box score -> settle(): player props from the player's own rows (#57 P0).

Synthetic fixtures in ESPN summary shape; not real game data."""
import unittest

from sportsedge.grading.espn_cfb_box import espn_cfb_players
from sportsedge.grading.settlement import SettlementInputError, settle

PASS_K = ["completions/passingAttempts", "passingYards", "yardsPerPassAttempt",
          "passingTouchdowns", "interceptions"]
RUSH_K = ["rushingAttempts", "rushingYards", "yardsPerRushAttempt", "rushingTouchdowns",
          "longRushing"]
REC_K = ["receptions", "receivingYards", "yardsPerReception", "receivingTouchdowns",
         "longReception"]


def ath(pid, stats=None, dnp=False):
    return {"athlete": {"id": pid}, "stats": stats or [], "didNotPlay": dnp}


def grp(name, keys, *athletes):
    return {"name": name, "keys": keys, "athletes": list(athletes)}


def summary(*groups, team="333"):
    return {"boxscore": {"players": [{"team": {"id": team}, "statistics": list(groups)}]}}


QB = ath("1", ["22/31", "287", "9.3", "2", "1"])
QB_RUSH = ath("1", ["6", "-4", "-0.7", "1", "9"])
WR = ath("2", ["7", "112", "16.0", "1", "44"])
EVENT = {"sport": "CFB", "event_id": "401", "status": "final", "home_score": 31, "away_score": 24}


def sel(market, line=None, side="over", pid="1"):
    s = {"sport": "CFB", "event_id": "401", "market": market, "player_id": pid,
         "side": side, "price": -115}
    if line is not None:
        s["line"] = line
    return s


class EspnCfbBox(unittest.TestCase):
    def setUp(self):
        self.p = espn_cfb_players(summary(grp("passing", PASS_K, QB),
                                          grp("rushing", RUSH_K, QB_RUSH),
                                          grp("receiving", REC_K, WR)))

    def test_categories_merged_per_player(self):
        self.assertEqual(self.p["1"], {"team": "333", "participated": True, "completions": 22,
                                       "attempts": 31, "passing_yards": 287, "passing_tds": 2,
                                       "carries": 6, "rushing_yards": -4, "rushing_tds": 1})

    def test_qb_props_graded_and_negative_rush_yards(self):
        self.assertEqual(settle(sel("pass_yds", 280.5), EVENT, self.p).result, "W")
        self.assertEqual(settle(sel("completions", 22), EVENT, self.p).result, "P")
        # main (#686) refuses negative O/U lines (NEGATIVE_OU_LINE); the negative yardage
        # VALUE still grades against a non-negative line.
        g = settle(sel("rush_yds", 0.5), EVENT, self.p)
        self.assertEqual((g.result, g.graded_value), ("L", -4))

    def test_missing_category_is_ungraded_not_zero(self):
        # WR never appears in rushing: rush+rec yards must not assume 0 rushing yards.
        g = settle(sel("rush_rec_yds", 99.5, pid="2"), EVENT, self.p)
        self.assertEqual((g.result, g.reason), ("UNGRADED", "PLAYER_STAT_MISSING"))
        self.assertEqual(settle(sel("rec_yds", 99.5, pid="2"), EVENT, self.p).result, "W")

    def test_td_scorer_without_return_fields_is_ungraded(self):
        g = settle(sel("anytime_td", side="yes", pid="2"), EVENT, self.p)
        self.assertEqual((g.result, g.reason), ("UNGRADED", "TD_FIELDS_INCOMPLETE"))

    def test_dnp_void_and_absent_ungraded(self):
        p = espn_cfb_players(summary(grp("rushing", RUSH_K, ath("9", dnp=True))))
        self.assertEqual(settle(sel("rush_yds", 50.5, pid="9"), EVENT, p).result, "VOID")
        self.assertEqual(settle(sel("rush_yds", 50.5, pid="77"), EVENT, p).reason,
                         "PLAYER_NOT_IN_BOX_SCORE")

    def test_dashes_only_is_participation_unknown(self):
        p = espn_cfb_players(summary(grp("rushing", RUSH_K, ath("5", ["--"] * 5))))
        self.assertEqual(settle(sel("rush_yds", 10.5, pid="5"), EVENT, p).reason,
                         "PARTICIPATION_UNKNOWN")

    def test_malformed_inputs_raise(self):
        bad = [
            summary(grp("passing", PASS_K, ath("1", ["32/31", "1", "1", "0", "0"]))),
            summary(grp("rushing", RUSH_K, ath("1", ["-3", "1", "1", "0", "1"]))),
            summary(grp("rushing", RUSH_K, ath("1", ["x", "1", "1", "0", "1"]))),
            summary(grp("rushing", RUSH_K, ath("1", ["3", "1"]))),
            summary(grp("rushing", RUSH_K, QB_RUSH, QB_RUSH)),
            summary(grp("rushing", RUSH_K, ath("", ["1"] * 5))),
            summary(grp("rushing", RUSH_K, ath("1", dnp=True)), grp("receiving", REC_K, ath("1", ["1"] * 5))),
            {"boxscore": {}},
            None,
        ]
        for s in bad:
            with self.assertRaises(SettlementInputError):
                espn_cfb_players(s)

    def test_team_conflict_raises(self):
        s = {"boxscore": {"players": [
            {"team": {"id": "A"}, "statistics": [grp("rushing", RUSH_K, QB_RUSH)]},
            {"team": {"id": "B"}, "statistics": [grp("receiving", REC_K, ath("1", ["1"] * 5))]}]}}
        with self.assertRaises(SettlementInputError):
            espn_cfb_players(s)


if __name__ == "__main__":
    unittest.main()
