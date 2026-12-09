"""Independent review of #673 (Grok Engineering, PAPER / 0u / NON_COUNTED).

Fixture rows are copied verbatim from the real ESPN summary for event 401906786
(UGA @ DUKE, 2026-12-08), fetched 2026-12-09 from site.api.espn.com
(summary sha256 d9935604913c8a937f0927fc42ad5aac52e8174ef93d8b465a45c505201d67e5).
Hash note (2026-12-09, not a data change): the whole ESPN summary body is volatile;
re-fetches hashed 6f5f8488... and fde4f151123b609c1b843f1280fa01e282ab141d733ec6baf66b22755f06de0c
with identical team objects. The original hash above is preserved. The stable pin is the
canonical team-object hash (id, abbreviation, displayName, shortDisplayName, location;
sorted by id, compact sorted JSON) = 662a48d7c16769b2d8a5a04c6890f19df9ca82da8c8df3c6af8123177a2ae3af.
Real ESPN key order differs from the #673 synthetic fixture (points is 2nd, not last)."""
import unittest

from sportsedge.grading.espn_cbb_box import espn_cbb_players
from sportsedge.grading.settlement import SettlementInputError, settle

REAL_KEYS = ["minutes", "points", "fieldGoalsMade-fieldGoalsAttempted",
             "threePointFieldGoalsMade-threePointFieldGoalsAttempted",
             "freeThrowsMade-freeThrowsAttempted", "rebounds", "assists", "turnovers",
             "steals", "blocks", "offensiveRebounds", "defensiveRebounds", "fouls"]

SUMMARY = {"boxscore": {"players": [
    {"team": {"id": "61", "abbreviation": "UGA"}, "statistics": [{"keys": REAL_KEYS, "athletes": [
        {"athlete": {"id": "5243212"}, "didNotPlay": False, "active": True,
         "stats": ["27", "15", "5-16", "2-8", "3-6", "5", "1", "4", "2", "0", "1", "4", "2"]},
        {"athlete": {"id": "5351304"}, "didNotPlay": True, "active": False, "stats": []}]}]},
    {"team": {"id": "150", "abbreviation": "DUKE"}, "statistics": [{"keys": REAL_KEYS, "athletes": [
        {"athlete": {"id": "5287474"}, "didNotPlay": False, "active": True,
         "stats": ["33", "10", "3-8", "0-5", "4-8", "10", "2", "2", "0", "1", "3", "7", "3"]}]}]}]}}

EVENT = {"sport": "CBB", "event_id": "401906786", "status": "final", "home_score": 74, "away_score": 63}


def sel(market, line, pid, side="over", **kw):
    s = {"sport": "CBB", "event_id": "401906786", "market": market, "player_id": pid,
         "side": side, "line": line, "price": -115}
    s.update(kw)
    return s


class RealShape(unittest.TestCase):
    def setUp(self):
        self.p = espn_cbb_players(SUMMARY)

    def test_real_key_order_parsed_by_name(self):
        self.assertEqual(self.p["5243212"], {"team": "61", "participated": True, "points": 15,
                                             "rebounds": 5, "assists": 1, "threes": 2})
        self.assertEqual(self.p["5287474"]["threes"], 0)  # real 0-5 is zero, not missing

    def test_real_dnp_row_voids(self):
        self.assertEqual(self.p["5351304"], {"team": "61", "participated": False})
        r = settle(sel("pts", 0.5, "5351304"), EVENT, self.p)
        self.assertEqual(r.result, "VOID")

    def test_real_zero_threes_loses_over(self):
        self.assertEqual(settle(sel("tpm", 0.5, "5287474"), EVENT, self.p).result, "L")
        self.assertEqual(settle(sel("pra", 21.5, "5287474"), EVENT, self.p).result, "W")

    def test_team_identity_contract_is_espn_team_id(self):
        # rec["team"] is the ESPN numeric team id; matching id grades normally.
        self.assertEqual(settle(sel("pts", 14.5, "5243212", team="61"), EVENT, self.p).result, "W")
        # An abbreviation-keyed selection fails closed (raises), it never grades.
        with self.assertRaises(SettlementInputError):
            settle(sel("pts", 14.5, "5243212", team="UGA"), EVENT, self.p)


if __name__ == "__main__":
    unittest.main()
